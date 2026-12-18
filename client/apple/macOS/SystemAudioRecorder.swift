import AVFoundation
import CoreAudio
import os

/// Records everything the Mac plays (the other side of a call) through a Core Audio process tap.
/// Needs macOS 14.4+ and the "System Audio Recording" permission, which macOS asks for on first use.
final class SystemAudioRecorder {
    enum Failure: Error { case status(OSStatus), format }

    private var tapID = AudioObjectID(kAudioObjectUnknown)
    private var aggregateID = AudioObjectID(kAudioObjectUnknown)
    private var procID: AudioDeviceIOProcID?
    private var file: AVAudioFile?
    private let queue = DispatchQueue(label: "oatmeal.system-audio", qos: .userInitiated)
    private let levelLock = OSAllocatedUnfairLock(initialState: 0.0)

    private let pausedLock = OSAllocatedUnfairLock(initialState: false)
    private let sink = OSAllocatedUnfairLock<LiveSegmenter?>(initialState: nil)
    var segmenter: LiveSegmenter? {
        get { sink.withLock { $0 } }
        set { sink.withLock { $0 = newValue } }
    }

    func level() -> Double { levelLock.withLock { $0 } }
    func pause() { pausedLock.withLock { $0 = true } }
    func resume() { pausedLock.withLock { $0 = false } }

    func start(url: URL) throws {
        stop()
        let description = CATapDescription(stereoGlobalTapButExcludeProcesses: [])
        description.uuid = UUID()
        description.muteBehavior = .unmuted
        description.isPrivate = true

        try check(AudioHardwareCreateProcessTap(description, &tapID))

        var format = AudioStreamBasicDescription()
        var size = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        var address = AudioObjectPropertyAddress(mSelector: kAudioTapPropertyFormat,
                                                 mScope: kAudioObjectPropertyScopeGlobal,
                                                 mElement: kAudioObjectPropertyElementMain)
        try check(AudioObjectGetPropertyData(tapID, &address, 0, nil, &size, &format))
        guard let avFormat = AVAudioFormat(streamDescription: &format) else { throw Failure.format }

        let outputUID = try Self.defaultOutputUID()
        let aggregate: [String: Any] = [
            kAudioAggregateDeviceNameKey: "Oatmeal",
            kAudioAggregateDeviceUIDKey: UUID().uuidString,
            kAudioAggregateDeviceMainSubDeviceKey: outputUID,
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceIsStackedKey: false,
            kAudioAggregateDeviceTapAutoStartKey: true,
            kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: outputUID]],
            kAudioAggregateDeviceTapListKey: [[kAudioSubTapDriftCompensationKey: true,
                                               kAudioSubTapUIDKey: description.uuid.uuidString]],
        ]
        try check(AudioHardwareCreateAggregateDevice(aggregate as CFDictionary, &aggregateID))

        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatMPEG4AAC,
            AVSampleRateKey: avFormat.sampleRate,
            AVNumberOfChannelsKey: avFormat.channelCount,
            AVEncoderBitRateKey: 128_000,
        ]
        let out = try AVAudioFile(forWriting: url, settings: settings,
                                  commonFormat: avFormat.commonFormat, interleaved: avFormat.isInterleaved)
        file = out

        let lock = levelLock
        let paused = pausedLock
        let liveSink = sink
        paused.withLock { $0 = false }
        try check(AudioDeviceCreateIOProcIDWithBlock(&procID, aggregateID, queue) { _, input, _, _, _ in
            guard let buffer = AVAudioPCMBuffer(pcmFormat: avFormat, bufferListNoCopy: input, deallocator: nil) else { return }
            if !paused.withLock({ $0 }) {
                try? out.write(from: buffer)
                liveSink.withLock { $0 }?.append(buffer)
            }
            let rms = Self.rms(buffer)
            let db = rms > 0 ? 20 * log10(rms) : -160
            lock.withLock { $0 = Double(normalizedLevel(db: db)) }
        })
        try check(AudioDeviceStart(aggregateID, procID))
    }

    func stop() {
        if aggregateID != kAudioObjectUnknown {
            if let procID {
                AudioDeviceStop(aggregateID, procID)
                AudioDeviceDestroyIOProcID(aggregateID, procID)
            }
            AudioHardwareDestroyAggregateDevice(aggregateID)
        }
        if tapID != kAudioObjectUnknown { AudioHardwareDestroyProcessTap(tapID) }
        queue.sync {}  // let the last buffer land before the file closes
        procID = nil
        aggregateID = AudioObjectID(kAudioObjectUnknown)
        tapID = AudioObjectID(kAudioObjectUnknown)
        file = nil
        levelLock.withLock { $0 = 0 }
    }

    private static func rms(_ b: AVAudioPCMBuffer) -> Float {
        guard let data = b.floatChannelData, b.frameLength > 0 else { return 0 }
        let n = Int(b.frameLength) * (b.format.isInterleaved ? Int(b.format.channelCount) : 1)
        var sum: Float = 0
        for i in 0..<n { sum += data[0][i] * data[0][i] }
        return sqrt(sum / Float(n))
    }

    private static func defaultOutputUID() throws -> String {
        var device = AudioDeviceID(0)
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        var address = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultSystemOutputDevice,
                                                 mScope: kAudioObjectPropertyScopeGlobal,
                                                 mElement: kAudioObjectPropertyElementMain)
        try check(AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &device))
        var uid: Unmanaged<CFString>?
        size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        address.mSelector = kAudioDevicePropertyDeviceUID
        try check(AudioObjectGetPropertyData(device, &address, 0, nil, &size, &uid))
        guard let uid else { throw Failure.format }
        return uid.takeRetainedValue() as String
    }
}

private func check(_ status: OSStatus) throws {
    guard status == noErr else { throw SystemAudioRecorder.Failure.status(status) }
}
