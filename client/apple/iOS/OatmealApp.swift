import SwiftUI

@main
struct OatmealApp: App {
    @StateObject private var model = AppModel()
    @StateObject private var notes = NotesStore()
    @StateObject private var calendar = CalendarStore()
    @State private var path: [Route] = []
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            NavigationStack(path: $path) {
                HomeView(model: model, store: notes, calendar: calendar) { path.append($0) }
                    .toolbar(.hidden, for: .navigationBar)
                    .navigationDestination(for: Route.self) { route in
                        switch route {
                        case .live:
                            LiveNoteView(model: model, store: notes, onBack: { path.removeLast() }) { id in
                                if let id { path = [.note(id)]; Task { await notes.refresh() } } else { path = [] }
                            }
                            .toolbar(.hidden, for: .navigationBar)
                        case .note(let id):
                            NoteView(store: notes, id: id, fallback: model.pendingNotes.first { $0.id == id },
                                     onBack: { path.removeLast() }, onDeleted: { path.removeAll { $0 == .note(id) } })
                                .toolbar(.hidden, for: .navigationBar)
                        }
                    }
            }
            .tint(NotesTheme.ink)
            .preferredColorScheme(.light)
            .task {
                let nudges = MeetingNudges.shared
                nudges.isRecording = { [weak model] in model?.isRecording ?? false }
                nudges.onStart = { title, people in
                    if model.isRecording || model.startNote(title: title, attendees: people) { path = [.live] }
                }
                nudges.setUp()
                nudges.schedule(calendar.events)
                await model.launch()
            }
            .onChange(of: calendar.events) { _, e in MeetingNudges.shared.schedule(e) }
            .onChange(of: phase) { _, p in
                if p == .active { model.flushInBackground(); calendar.reload(); Task { await model.ping() } }
            }
        }
    }
}
