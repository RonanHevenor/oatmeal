import AVFoundation
import os

/// Live voice analysis from the microphone, independent of the file being recorded:
/// loudness (normalised 0…1) and pitch (Hz, 0 when unvoiced), updated every ~21 ms.
final class VoiceAnalyzer {
    private let engine = AVAudioEngine()
    private let lock = OSAllocatedUnfairLock(initialState: (level: 0.0, pitch: 0.0))
    private(set) var running = false
    private let sink = OSAllocatedUnfairLock<LiveSegmenter?>(initialState: nil)
    private let pausedFlag = OSAllocatedUnfairLock(initialState: false)

    /// Live segments of the mic go here while set.
    var segmenter: LiveSegmenter? {
        get { sink.withLock { $0 } }
        set { sink.withLock { $0 = newValue } }
    }
    var paused: Bool {
        get { pausedFlag.withLock { $0 } }
        set { pausedFlag.withLock { $0 = newValue } }
    }

    var level: Double { lock.withLock { $0.level } }
    var pitch: Double { lock.withLock { $0.pitch } }

    func start() {
        guard !running else { return }
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0 else { return }
        let rate = format.sampleRate
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            guard let self, let data = buffer.floatChannelData?[0] else { return }
            let n = Int(buffer.frameLength)
            if !self.paused { self.segmenter?.append(buffer) }
            let (level, pitch) = Self.analyze(data, count: n, rate: rate)
            self.lock.withLock { $0 = (level, pitch) }
        }
        do { try engine.start(); running = true } catch { input.removeTap(onBus: 0) }
    }

    func stop() {
        guard running else { return }
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        running = false
        lock.withLock { $0 = (0, 0) }
    }

    /// RMS loudness plus autocorrelation pitch (70–500 Hz) on a 2× decimated signal.
    static func analyze(_ x: UnsafePointer<Float>, count n: Int, rate: Double) -> (Double, Double) {
        guard n > 64 else { return (0, 0) }
        var sum: Float = 0
        for i in 0..<n { sum += x[i] * x[i] }
        let rms = sqrt(sum / Float(n))
        let db = 20 * log10(max(rms, 1e-7))
        let level = Double(normalizedLevel(db: db))
        guard level > 0.12 else { return (level, 0) }

        let m = n / 2
        var y = [Float](repeating: 0, count: m)
        for i in 0..<m { y[i] = 0.5 * (x[2 * i] + x[2 * i + 1]) }
        let r = rate / 2
        let minLag = Int(r / 500), maxLag = min(Int(r / 70), m - 16)
        guard maxLag > minLag else { return (level, 0) }
        var energy: Float = 0
        for i in 0..<m { energy += y[i] * y[i] }
        guard energy > 0 else { return (level, 0) }
        var best: Float = 0, bestLag = 0
        for lag in minLag...maxLag {
            var c: Float = 0
            for i in 0..<(m - lag) { c += y[i] * y[i + lag] }
            c /= energy
            if c > best { best = c; bestLag = lag }
        }
        guard best > 0.45, bestLag > 0 else { return (level, 0) }
        return (level, r / Double(bestLag))
    }
}
