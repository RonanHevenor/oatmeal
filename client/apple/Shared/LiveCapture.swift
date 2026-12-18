import AVFoundation
import os

/// Cuts a live PCM stream into 10-second AAC files for live transcription. Thread-safe; fed from audio threads.
final class LiveSegmenter {
    struct Segment { let url: URL; let seq: Int; let offset: Double }

    static let seconds = 10.0
    private let dir: URL
    private let track: String
    private let onSegment: (Segment) -> Void
    private let lock = OSAllocatedUnfairLock(initialState: State())

    private struct State {
        var file: AVAudioFile?
        var url: URL?
        var frames: AVAudioFramePosition = 0     // in current segment
        var total: AVAudioFramePosition = 0      // written so far (pauses excluded)
        var seq = 0
        var segmentStart: Double = 0
        var rate: Double = 48_000
    }

    init(dir: URL, track: String, onSegment: @escaping (Segment) -> Void) {
        self.dir = dir
        self.track = track
        self.onSegment = onSegment
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }

    func append(_ buffer: AVAudioPCMBuffer) {
        var done: Segment?
        lock.withLock { s in
            let fmt = buffer.format
            if s.file == nil {
                s.rate = fmt.sampleRate
                let url = dir.appendingPathComponent("\(track)-\(s.seq).m4a")
                let settings: [String: Any] = [AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: fmt.sampleRate,
                                               AVNumberOfChannelsKey: min(fmt.channelCount, 2), AVEncoderBitRateKey: 64_000]
                s.file = try? AVAudioFile(forWriting: url, settings: settings, commonFormat: fmt.commonFormat, interleaved: fmt.isInterleaved)
                s.url = url
                s.frames = 0
                s.segmentStart = Double(s.total) / s.rate
            }
            guard let file = s.file else { return }
            try? file.write(from: buffer)
            s.frames += AVAudioFramePosition(buffer.frameLength)
            s.total += AVAudioFramePosition(buffer.frameLength)
            if Double(s.frames) >= Self.seconds * s.rate { done = Self.close(&s, track: track) }
        }
        if let done { onSegment(done) }
    }

    /// Emits whatever is left (if at least a second).
    func finish() {
        var done: Segment?
        lock.withLock { s in
            if s.file != nil, Double(s.frames) >= s.rate { done = Self.close(&s, track: track) }
            else { s.file = nil; if let u = s.url { try? FileManager.default.removeItem(at: u) } }
        }
        if let done { onSegment(done) }
    }

    private static func close(_ s: inout State, track: String) -> Segment? {
        s.file?.close()
        s.file = nil
        defer { s.seq += 1 }
        guard let url = s.url else { return nil }
        return Segment(url: url, seq: s.seq, offset: s.segmentStart)
    }
}

/// Sends live segments to the server in order, with a few retries. Losing one is fine: the full recording follows.
actor LiveUploader {
    private let id: String
    private let language: String

    init(id: String, language: String) { self.id = id; self.language = language }

    func send(_ seg: LiveSegmenter.Segment, track: String) async {
        defer { try? FileManager.default.removeItem(at: seg.url) }
        guard let server = ServerSettings.server else { return }
        var mp = Multipart()
        mp.fields = [("seq", String(seg.seq)), ("offset", String(format: "%.2f", seg.offset)), ("track", track), ("language", language)]
        mp.files = [("audio", seg.url)]
        let body = FileManager.default.temporaryDirectory.appendingPathComponent("live-\(id)-\(track)-\(seg.seq).multipart")
        defer { try? FileManager.default.removeItem(at: body) }
        guard (try? mp.write(to: body)) != nil else { return }
        let base = server.absoluteString.hasSuffix("/") ? String(server.absoluteString.dropLast()) : server.absoluteString
        guard let url = URL(string: "\(base)/live/\(id)/chunks") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 20
        req.setValue(mp.contentType, forHTTPHeaderField: "Content-Type")
        if !ServerSettings.token.isEmpty { req.setValue("Bearer \(ServerSettings.token)", forHTTPHeaderField: "Authorization") }
        for attempt in 0..<3 {
            if let (_, resp) = try? await URLSession.shared.upload(for: req, fromFile: body),
               let code = (resp as? HTTPURLResponse)?.statusCode, (200..<300).contains(code) { return }
            try? await Task.sleep(for: .seconds(2 << attempt))
        }
    }
}
