import Foundation
#if os(iOS)
import ActivityKit

/// Starts, updates and ends the recording Live Activity.
@MainActor
final class LiveActivityController {
    static let shared = LiveActivityController()
    private var activity: Activity<RecordingAttributes>?
    private var lastTitle = ""

    func start(title: String) {
        end()
        guard ActivityAuthorizationInfo().areActivitiesEnabled else { return }
        let state = RecordingAttributes.ContentState(title: Self.label(title), timerStart: Date(), paused: false, elapsedAtPause: 0)
        lastTitle = title
        do {
            activity = try Activity.request(attributes: RecordingAttributes(), content: .init(state: state, staleDate: nil))
        } catch {
            NSLog("Oatmeal live activity failed: %@", String(describing: error))
        }
    }

    func update(title: String, elapsed: Double, paused: Bool) {
        guard let activity else { return }
        lastTitle = title
        let state = RecordingAttributes.ContentState(title: Self.label(title), timerStart: Date().addingTimeInterval(-elapsed),
                                                     paused: paused, elapsedAtPause: elapsed)
        Task { await activity.update(.init(state: state, staleDate: nil)) }
    }

    /// Title edits arrive per keystroke; only push when it actually changed.
    func titleChanged(_ title: String, elapsed: Double, paused: Bool) {
        guard activity != nil, title != lastTitle else { return }
        update(title: title, elapsed: elapsed, paused: paused)
    }

    func end() {
        guard let activity else { return }
        self.activity = nil
        Task { await activity.end(nil, dismissalPolicy: .immediate) }
    }

    /// Ends any activity left over from a previous run (e.g. the app was killed while recording).
    func endStale() {
        for a in Activity<RecordingAttributes>.activities { Task { await a.end(nil, dismissalPolicy: .immediate) } }
    }

    private static func label(_ t: String) -> String {
        let s = t.trimmingCharacters(in: .whitespacesAndNewlines)
        return s.isEmpty ? "New note" : s
    }
}
#endif
