import EventKit
import Foundation

struct UpcomingEvent: Identifiable, Hashable {
    let id: String
    let title: String
    let start: Date
    let end: Date
    let attendees: [String]
}

/// Today's and tomorrow's meetings from the device calendar, for "Coming up".
@MainActor
final class CalendarStore: ObservableObject {
    @Published private(set) var events: [UpcomingEvent] = []
    @Published private(set) var access: EKAuthorizationStatus = EKEventStore.authorizationStatus(for: .event)
    private let store = EKEventStore()
    private var observer: NSObjectProtocol?

    var canAsk: Bool { access == .notDetermined }

    init() {
        observer = NotificationCenter.default.addObserver(forName: .EKEventStoreChanged, object: store, queue: .main) { [weak self] _ in
            Task { @MainActor in self?.reload() }
        }
        reload()
    }

    func requestAccess() async {
        _ = try? await store.requestFullAccessToEvents()
        access = EKEventStore.authorizationStatus(for: .event)
        reload()
    }

    func reload() {
        access = EKEventStore.authorizationStatus(for: .event)
        guard access == .fullAccess else { events = []; return }
        let now = Date()
        let until = Calendar.current.date(byAdding: .day, value: 2, to: Calendar.current.startOfDay(for: now))!
        let predicate = store.predicateForEvents(withStart: now.addingTimeInterval(-3600), end: until, calendars: nil)
        events = store.events(matching: predicate)
            .filter { !$0.isAllDay && $0.endDate > now }
            .sorted { $0.startDate < $1.startDate }
            .prefix(8)
            .map { e in
                let people = (e.attendees ?? []).filter { !$0.isCurrentUser }.compactMap { p -> String? in
                    if let n = p.name, !n.isEmpty, !n.contains("@") { return n }
                    return p.url.absoluteString.replacingOccurrences(of: "mailto:", with: "").components(separatedBy: "@").first
                }
                return UpcomingEvent(id: e.eventIdentifier ?? UUID().uuidString, title: e.title ?? "Meeting",
                                     start: e.startDate, end: e.endDate, attendees: people)
            }
    }
}
