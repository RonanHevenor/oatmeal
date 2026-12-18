import Foundation
import SwiftUI
#if os(iOS)
import UIKit
#else
import AppKit
#endif

/// The note being recorded right now, plus the upload queue and server reachability.
@MainActor
final class AppModel: ObservableObject {
    @Published private(set) var isRecording = false
    @Published private(set) var isPaused = false
    @Published private(set) var startedAt: Date?
    @Published private(set) var reachable = false
    @Published private(set) var hasPending = false
    @Published private(set) var currentID: String?
    @Published var draftTitle = "" {
        didSet {
            #if os(iOS)
            if isRecording { LiveActivityController.shared.titleChanged(draftTitle, elapsed: elapsed(), paused: isPaused) }
            #endif
        }
    }
    @Published var draftNotes = ""
    @Published private(set) var draftAttendees: [String] = []
    @Published var draftTemplate = "auto"
    @Published var draftFolder: String?
    @Published private(set) var health: ServerHealth?
    @Published private(set) var lastPing: Date?
    @Published private(set) var latency: TimeInterval?
    @Published private(set) var checking = false

    let queue: UploadQueue
    private let mic = MicRecorder()
    #if os(macOS)
    private let system = SystemAudioRecorder()
    #endif
    private var micAllowed = false
    private var live: LiveUploader?
    private var pausedTotal: TimeInterval = 0
    private var pausedAt: Date?

    init(queue: UploadQueue? = nil) {
        self.queue = queue ?? UploadQueue()
        ServerSettings.register()
        #if os(iOS)
        RecordingControl.handler = { [weak self] action in
            guard let self else { return }
            switch action {
            case .togglePause: self.togglePause()
            case .end: self.endNote()
            }
        }
        LiveActivityController.shared.endStale()
        #endif
        self.queue.onChange = { [weak self] in self?.refreshPending() }
        refreshPending()
    }

    func launch() async {
        micAllowed = await MicRecorder.requestPermission()
        Task { await pollHealth() }
    }

    var level: Double {
        guard isRecording, !isPaused else { return 0 }
        #if os(macOS)
        return max(mic.level(), system.level())
        #else
        return mic.level()
        #endif
    }

    /// Recorded time so far, not counting pauses.
    func elapsed(at now: Date = Date()) -> TimeInterval {
        guard let startedAt else { return 0 }
        let pausedNow = pausedAt.map { now.timeIntervalSince($0) } ?? 0
        return max(0, now.timeIntervalSince(startedAt) - pausedTotal - pausedNow)
    }

    /// Starts recording a new note. Returns false if the mic isn't available.
    @discardableResult
    func startNote(title: String = "", attendees: [String] = [], folder: String? = nil) -> Bool {
        if isRecording { return true }
        guard micAllowed else { haptic(); return false }
        let id = UUID().uuidString.lowercased()
        do {
            let dir = try queue.makeFolder(id: id)
            try mic.start(url: dir.appendingPathComponent("mic.m4a"))
            #if os(macOS)
            try? system.start(url: dir.appendingPathComponent("system.m4a"))
            #endif
            let uploader = LiveUploader(id: id, language: ServerSettings.language)
            live = uploader
            let segDir = dir.appendingPathComponent("live", isDirectory: true)
            mic.voice.segmenter = LiveSegmenter(dir: segDir, track: "mic") { seg in Task { await uploader.send(seg, track: "mic") } }
            #if os(macOS)
            system.segmenter = LiveSegmenter(dir: segDir, track: "system") { seg in Task { await uploader.send(seg, track: "system") } }
            #endif
        } catch {
            queue.discard(id: id)
            haptic()
            return false
        }
        currentID = id
        startedAt = Date()
        pausedTotal = 0
        pausedAt = nil
        isPaused = false
        draftTitle = title
        draftAttendees = attendees
        draftNotes = ""
        draftTemplate = "auto"
        draftFolder = folder
        isRecording = true
        #if os(iOS)
        LiveActivityController.shared.start(title: title)
        #endif
        haptic()
        return true
    }

    func togglePause() {
        guard isRecording else { return }
        if let p = pausedAt {
            pausedTotal += Date().timeIntervalSince(p)
            pausedAt = nil
            mic.resume()
            #if os(macOS)
            system.resume()
            #endif
            isPaused = false
        } else {
            pausedAt = Date()
            mic.pause()
            #if os(macOS)
            system.pause()
            #endif
            isPaused = true
        }
        #if os(iOS)
        LiveActivityController.shared.update(title: draftTitle, elapsed: elapsed(), paused: isPaused)
        #endif
        haptic()
    }

    /// Stops recording and queues the note for the server. Returns its id, or nil if it was too short to keep.
    @discardableResult
    func endNote() -> String? {
        guard isRecording, let id = currentID, let started = startedAt else { return nil }
        let duration = elapsed()
        mic.voice.segmenter?.finish()
        mic.voice.segmenter = nil
        #if os(macOS)
        system.segmenter?.finish()
        system.segmenter = nil
        #endif
        live = nil
        #if os(iOS)
        LiveActivityController.shared.end()
        #endif
        mic.stop()
        #if os(macOS)
        system.stop()
        #endif
        isRecording = false
        isPaused = false
        startedAt = nil
        currentID = nil
        pausedAt = nil
        haptic()

        let notes = draftNotes.trimmingCharacters(in: .whitespacesAndNewlines)
        guard duration >= 1 || !notes.isEmpty else { queue.discard(id: id); return nil }
        let title = draftTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        try? queue.save(RecordingMeta(id: id, startedAt: started, duration: max(duration, 1), device: Self.deviceName,
                                      title: title.isEmpty ? nil : title,
                                      attendees: draftAttendees.isEmpty ? nil : draftAttendees,
                                      userNotes: notes.isEmpty ? nil : notes,
                                      template: draftTemplate, folder: draftFolder, language: ServerSettings.language))
        flushInBackground()
        return id
    }

    func flushInBackground() {
        #if os(iOS)
        var task = UIBackgroundTaskIdentifier.invalid
        task = UIApplication.shared.beginBackgroundTask(withName: "upload") {
            UIApplication.shared.endBackgroundTask(task)
        }
        Task {
            await queue.flush()
            UIApplication.shared.endBackgroundTask(task)
        }
        #else
        Task { await queue.flush() }
        #endif
    }

    /// Notes still on this device (not yet on the server), shown with the rest.
    var pendingNotes: [NoteSummary] {
        queue.pending.map {
            NoteSummary(id: $0.id, title: $0.title, status: "pending", started_at: UploadQueue.isoString($0.startedAt),
                        duration: $0.duration, device: $0.device, attendees: $0.attendees, user_notes: $0.userNotes,
                        folder: $0.folder, template: $0.template)
        }
    }

    private func refreshPending() { hasPending = !queue.pending.isEmpty; objectWillChange.send() }

    static let pingInterval: TimeInterval = 10

    private func pollHealth() async {
        while !Task.isCancelled {
            await ping()
            try? await Task.sleep(for: .seconds(Self.pingInterval))
        }
    }

    /// Pings the server's /health and records reachability, latency and what it runs.
    private var misses = 0

    func ping() async {
        checking = true
        defer { checking = false }
        let start = Date()
        var h = await Self.fetchHealth()
        misses = h == nil ? misses + 1 : 0
        // no custom address: go looking after two misses (or right away if nothing was ever found)
        if h == nil, ServerSettings.custom == nil, misses >= 2 || ServerSettings.discovered == nil {
            if await ServerDiscovery.shared.discover() != nil { h = await Self.fetchHealth(); misses = 0 }
        }
        lastPing = Date()
        latency = h == nil ? nil : Date().timeIntervalSince(start)
        if h != nil { health = h }
        if (h != nil) != reachable { reachable = h != nil }
        if h != nil && hasPending && !queue.uploading { await queue.flush() }
    }

    static func fetchHealth() async -> ServerHealth? {
        guard let server = ServerSettings.server else { return nil }
        var req = URLRequest(url: server.appendingPathComponent("health"))
        req.timeoutInterval = 5
        req.cachePolicy = .reloadIgnoringLocalCacheData
        if !ServerSettings.token.isEmpty { req.setValue("Bearer \(ServerSettings.token)", forHTTPHeaderField: "Authorization") }
        guard let (data, resp) = try? await URLSession.shared.data(for: req), (resp as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return (try? JSONDecoder().decode(ServerHealth.self, from: data)) ?? ServerHealth(status: "ok")
    }

    static var deviceName: String {
        #if os(iOS)
        return UIDevice.current.model
        #else
        return Host.current().localizedName ?? "Mac"
        #endif
    }

    private func haptic() {
        #if os(iOS)
        UIImpactFeedbackGenerator(style: .rigid).impactOccurred()
        #else
        NSHapticFeedbackManager.defaultPerformer.perform(.levelChange, performanceTime: .now)
        #endif
    }
}
