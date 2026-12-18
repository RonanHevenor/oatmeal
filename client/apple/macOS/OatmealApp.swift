import AppKit
import SwiftUI

@main
struct OatmealApp: App {
    @StateObject private var model = AppModel()
    @StateObject private var notes = NotesStore()
    @StateObject private var calendar = CalendarStore()
    @State private var path: [Route] = []

    var body: some Scene {
        Window("Oatmeal", id: "main") {
            MacRoot(model: model, notes: notes, calendar: calendar, path: $path)
                .task {
                    let nudges = MeetingNudges.shared
                    nudges.isRecording = { [weak model] in model?.isRecording ?? false }
                    nudges.onStart = { title, people in
                        if model.isRecording || model.startNote(title: title, attendees: people) { path = [.live] }
                        NSApp.activate()
                    }
                    nudges.setUp()
                    nudges.schedule(calendar.events)
                    await model.launch()
                }
                .onChange(of: calendar.events) { _, e in MeetingNudges.shared.schedule(e) }
        }
        .windowStyle(.hiddenTitleBar)
        .defaultSize(width: 900, height: 820)
        .defaultLaunchBehavior(.presented)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("New Note") { if model.isRecording || model.startNote() { path = [.live] } }
                    .keyboardShortcut("n")
            }
            CommandGroup(after: .sidebar) {
                Button("Back") { if !path.isEmpty { path.removeLast() } }
                    .keyboardShortcut("[")
                    .disabled(path.isEmpty)
                Button("Home") { path = [] }
                    .keyboardShortcut("h", modifiers: [.command, .shift])
            }
            CommandMenu("Recording") {
                Button(model.isPaused ? "Resume" : "Pause") { model.togglePause() }
                    .keyboardShortcut("p", modifiers: [.command, .shift])
                    .disabled(!model.isRecording)
                Button("End Note") { end() }
                    .keyboardShortcut("e")
                    .disabled(!model.isRecording)
            }
        }

        Settings {
            SettingsSheet(model: model).frame(width: 440, height: 680).preferredColorScheme(.light)
        }
    }

    private func end() {
        if let id = model.endNote() { path = [.note(id)]; Task { await notes.refresh() } }
    }
}

/// Same shape as the iPhone app: a home screen, and a note opens full-window with Back to return.
struct MacRoot: View {
    @ObservedObject var model: AppModel
    @ObservedObject var notes: NotesStore
    @ObservedObject var calendar: CalendarStore
    @Binding var path: [Route]

    var body: some View {
        NavigationStack(path: $path) {
            HomeView(model: model, store: notes, calendar: calendar) { path.append($0) }
                .navigationDestination(for: Route.self) { route in
                    Group {
                        switch route {
                        case .live:
                            LiveNoteView(model: model, store: notes, onBack: { path.removeLast() }) { id in
                                if let id { path = [.note(id)]; Task { await notes.refresh() } } else { path = [] }
                            }
                        case .note(let id):
                            NoteView(store: notes, id: id, fallback: model.pendingNotes.first { $0.id == id },
                                     onBack: { path.removeLast() }, onDeleted: { path.removeAll { $0 == .note(id) } })
                                .id(id)
                        }
                    }
                    .navigationBarBackButtonHidden(true)
                }
        }
        .padding(.top, 22)   // clear the window buttons
        .background(NotesTheme.surface)
        .frame(minWidth: 620, minHeight: 640)
        .tint(NotesTheme.ink)
        .preferredColorScheme(.light)
    }
}
