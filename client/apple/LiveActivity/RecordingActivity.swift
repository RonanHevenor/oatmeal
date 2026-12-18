import AppIntents
import Foundation
#if canImport(ActivityKit)
import ActivityKit

/// The Live Activity shown while a note records: title, a running timer, Pause and End.
struct RecordingAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var title: String
        /// When the timer would have started had there been no pauses, so the system can count up by itself.
        var timerStart: Date
        var paused: Bool
        var elapsedAtPause: Double
    }
}
#endif

/// What the Live Activity's buttons ask the app to do. The app sets `handler`; the widget only shows the buttons.
enum RecordingControl {
    enum Action { case togglePause, end }
    @MainActor static var handler: ((Action) -> Void)?
}

struct TogglePauseRecordingIntent: LiveActivityIntent {
    static let title: LocalizedStringResource = "Pause or resume"
    init() {}
    func perform() async throws -> some IntentResult {
        await MainActor.run { RecordingControl.handler?(.togglePause) }
        return .result()
    }
}

struct EndRecordingIntent: LiveActivityIntent {
    static let title: LocalizedStringResource = "End note"
    init() {}
    func perform() async throws -> some IntentResult {
        await MainActor.run { RecordingControl.handler?(.end) }
        return .result()
    }
}
