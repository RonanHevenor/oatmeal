import AVFoundation

enum RecorderError: Error { case couldNotStart }

/// Microphone → AAC mono 48 kHz 96 kbps .m4a, with live metering.
final class MicRecorder {
    private var recorder: AVAudioRecorder?
    let voice = VoiceAnalyzer()

    static func requestPermission() async -> Bool {
        #if os(iOS)
        return await AVAudioApplication.requestRecordPermission()
        #else
        return await AVCaptureDevice.requestAccess(for: .audio)
        #endif
    }

    func start(url: URL) throws {
        #if os(iOS)
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.record, mode: .default)
        try session.setActive(true)
        #endif
        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatMPEG4AAC,
            AVSampleRateKey: 48_000,
            AVNumberOfChannelsKey: 1,
            AVEncoderBitRateKey: 96_000,
        ]
        let r = try AVAudioRecorder(url: url, settings: settings)
        r.isMeteringEnabled = true
        guard r.record() else { throw RecorderError.couldNotStart }
        recorder = r
        voice.start()
    }

    func stop() {
        voice.stop()
        voice.paused = false
        recorder?.stop()
        recorder = nil
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        #endif
    }

    func pause() { recorder?.pause(); voice.paused = true }
    func resume() { recorder?.record(); voice.paused = false }

    func level() -> Double {
        guard let r = recorder else { return 0 }
        if voice.running { return voice.level }
        r.updateMeters()
        // peak power reacts within a buffer; average alone lags behind speech
        return max(Double(normalizedLevel(db: r.averagePower(forChannel: 0))), 0.9 * Double(normalizedLevel(db: r.peakPower(forChannel: 0))))
    }
}

extension MicRecorder {
    /// Live voice pitch in Hz, 0 when unvoiced or not recording.
    func pitch() -> Double { voice.pitch }
}
