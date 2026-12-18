import Foundation
import UserNotifications
#if os(macOS)
import CoreAudio
#endif

/// "Starting now" notifications for calendar meetings, and on the Mac, a nudge when another app starts using the mic.
@MainActor
final class MeetingNudges: NSObject, UNUserNotificationCenterDelegate {
    static let shared = MeetingNudges()
    static let category = "MEETING"
    static let startAction = "START_NOTES"

    /// Called with (title, attendees) when you choose Start notes from a nudge.
    var onStart: ((String, [String]) -> Void)?
    var isRecording: () -> Bool = { false }
    private var scheduled: [String] = []
    #if os(macOS)
    private var micListener: AudioObjectPropertyListenerBlock?
    private var micDevice = AudioObjectID(kAudioObjectUnknown)
    private var lastMicNudge = Date.distantPast
    #endif

    func setUp() {
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        let start = UNNotificationAction(identifier: Self.startAction, title: "Start notes", options: [.foreground])
        center.setNotificationCategories([UNNotificationCategory(identifier: Self.category, actions: [start], intentIdentifiers: [])])
        Task { _ = try? await center.requestAuthorization(options: [.alert, .sound]) }
        #if os(macOS)
        watchMic()
        #endif
    }

    /// Replaces scheduled meeting nudges with one at the start of each upcoming event.
    func schedule(_ events: [UpcomingEvent]) {
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: scheduled)
        scheduled = []
        let now = Date()
        for e in events where e.start > now {
            let content = UNMutableNotificationContent()
            content.title = e.title
            content.body = "Starting now"
            content.sound = .default
            content.categoryIdentifier = Self.category
            content.userInfo = ["title": e.title, "attendees": e.attendees]
            let comps = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: e.start)
            let id = "meeting-\(e.id.hashValue)-\(Int(e.start.timeIntervalSince1970))"
            center.add(UNNotificationRequest(identifier: id, content: content,
                                             trigger: UNCalendarNotificationTrigger(dateMatching: comps, repeats: false)))
            scheduled.append(id)
        }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async
        -> UNNotificationPresentationOptions { [.banner, .sound] }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse) async {
        let info = response.notification.request.content.userInfo
        guard response.notification.request.content.categoryIdentifier == Self.category,
              response.actionIdentifier == Self.startAction || response.actionIdentifier == UNNotificationDefaultActionIdentifier else { return }
        let title = info["title"] as? String ?? ""
        let attendees = info["attendees"] as? [String] ?? []
        await MainActor.run { self.onStart?(title, attendees) }
    }

    #if os(macOS)
    /// Watches the default mic; when something else starts using it (a call), offers to take notes.
    private func watchMic() {
        var addr = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultInputDevice,
                                              mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        var dev = AudioObjectID(kAudioObjectUnknown)
        var size = UInt32(MemoryLayout<AudioObjectID>.size)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &dev) == noErr else { return }
        micDevice = dev
        var running = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyDeviceIsRunningSomewhere,
                                                 mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        let block: AudioObjectPropertyListenerBlock = { [weak self] _, _ in
            Task { @MainActor in self?.micChanged() }
        }
        micListener = block
        AudioObjectAddPropertyListenerBlock(dev, &running, .main, block)
    }

    private func micChanged() {
        var running = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyDeviceIsRunningSomewhere,
                                                 mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        var value: UInt32 = 0
        var size = UInt32(MemoryLayout<UInt32>.size)
        guard AudioObjectGetPropertyData(micDevice, &running, 0, nil, &size, &value) == noErr, value != 0 else { return }
        guard !isRecording(), Date().timeIntervalSince(lastMicNudge) > 600 else { return }
        lastMicNudge = Date()
        let content = UNMutableNotificationContent()
        content.title = "Meeting detected"
        content.body = "Take notes with Oatmeal"
        content.categoryIdentifier = Self.category
        content.userInfo = ["title": "", "attendees": [String]()]
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "mic-\(UUID())", content: content, trigger: nil))
    }
    #endif
}
