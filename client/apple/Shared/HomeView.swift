import SwiftUI
#if os(iOS)
import UIKit
#endif

enum Route: Hashable { case note(String), live }

/// My notes: search, today's meetings, every note by day, and New note.
struct HomeView: View {
    @ObservedObject var model: AppModel
    @ObservedObject var store: NotesStore
    @ObservedObject var calendar: CalendarStore
    var selected: Route? = nil
    var sidebar = false
    let open: (Route) -> Void

    @State private var query = ""
    @State private var searching = false
    @State private var showAllEvents = false
    @State private var chatsOpen = false
    @State private var settingsOpen = false
    @State private var connectionOpen = false
    @State private var folder: String?
    @State private var hits: [SearchHit]?
    @State private var folderPrompt: FolderPrompt?
    @State private var folderName = ""
    @FocusState private var searchFocused: Bool

    struct FolderPrompt: Identifiable { let id = UUID(); let editing: Folder? }

    private var notes: [NoteSummary] {
        let serverIDs = Set(store.items.map(\.id))
        var all = model.pendingNotes.filter { !serverIDs.contains($0.id) } + store.items
        if let folder { all = all.filter { $0.folder == folder } }
        let q = query.trimmingCharacters(in: .whitespaces).lowercased()
        guard !q.isEmpty else { return all }
        return all.filter { ($0.title ?? "").lowercased().contains(q) || ($0.attendees ?? []).joined(separator: " ").lowercased().contains(q) }
    }

    private var searchingServer: Bool { !query.trimmingCharacters(in: .whitespaces).isEmpty && hits != nil }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                header
                if searching { searchField.padding(.top, 14) }
                if !store.folders.isEmpty || !sidebar { folderChips.padding(.top, 14) }
                if query.isEmpty && folder == nil { comingUp }
                if searchingServer, let hits {
                    sectionLabel(hits.isEmpty ? "No results" : "Results")
                    VStack(spacing: sidebar ? 2 : 8) {
                        ForEach(hits) { h in
                            Button { open(.note(h.id)) } label: { SearchRow(hit: h, query: query) }
                                .buttonStyle(CardStyle(sidebar: sidebar, selected: selected == .note(h.id)))
                        }
                    }
                } else {
                ForEach(NotesStore.group(notes)) { day in
                    sectionLabel(day.label)
                    VStack(spacing: sidebar ? 2 : 8) {
                        ForEach(day.items) { n in
                            Button { open(.note(n.id)) } label: { NoteRow(note: n) }
                                .buttonStyle(CardStyle(sidebar: sidebar, selected: selected == .note(n.id)))
                        }
                    }
                }
                }
            }
            .padding(.horizontal, sidebar ? 14 : 20)
            .padding(.bottom, 120)
            .frame(maxWidth: 720)
            .frame(maxWidth: .infinity)
        }
        .scrollIndicators(.hidden)
        .background(sidebar ? NotesTheme.sidebar : NotesTheme.surface)
        .refreshable { await store.refresh(); calendar.reload() }
        .safeAreaInset(edge: .bottom) { bottomButton }
        .onAppear { store.startPolling(); calendar.reload() }
        .task(id: query) {
            let q = query.trimmingCharacters(in: .whitespaces)
            guard !q.isEmpty else { hits = nil; return }
            try? await Task.sleep(for: .milliseconds(300))
            guard !Task.isCancelled else { return }
            let r = await store.search(q)
            if !Task.isCancelled { hits = r }
        }
        .sheet(isPresented: $chatsOpen) { ChatsView(store: store) }
        .sheet(isPresented: $settingsOpen) { SettingsSheet(model: model) }
        .sheet(isPresented: $connectionOpen) {
            VStack(alignment: .leading, spacing: 12) {
                SheetHeader(title: "Connection") { connectionOpen = false }
                ConnectionView(model: model)
                Spacer()
            }
            .padding(20).background(NotesTheme.surface)
            .presentationDetents([.medium])
            #if os(macOS)
            .frame(width: 420, height: 420)
            #endif
        }
        .alert(folderPrompt?.editing == nil ? "New folder" : "Rename folder", isPresented: Binding(get: { folderPrompt != nil }, set: { if !$0 { folderPrompt = nil } })) {
            TextField("Name", text: $folderName)
            Button("Cancel", role: .cancel) {}
            Button("Save") {
                let name = folderName.trimmingCharacters(in: .whitespaces)
                let editing = folderPrompt?.editing
                guard !name.isEmpty else { return }
                Task {
                    if let editing { await store.renameFolder(editing.id, to: name) }
                    else if let f = await store.createFolder(name) { folder = f.id }
                }
            }
        }
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline) {
            Text("My notes").font(NotesTheme.display(sidebar ? 26 : 34)).foregroundStyle(NotesTheme.ink)
                .lineLimit(1).layoutPriority(1)
            Spacer(minLength: 8)
            HStack(spacing: 8) {
                Button { connectionOpen = true } label: { ConnectionChip(model: model) }
                Button { withAnimation(.easeOut(duration: 0.2)) { searching.toggle(); if !searching { query = "" } else { searchFocused = true } } } label: {
                    RoundIcon(systemName: searching ? "xmark" : "magnifyingglass")
                }
                Button { chatsOpen = true } label: { RoundIcon(systemName: "sparkle") }
                #if os(iOS)
                Button { settingsOpen = true } label: { RoundIcon(systemName: "gearshape") }
                #endif
            }
            .buttonStyle(.plain)
        }
        .padding(.top, sidebar ? 16 : 12)
    }

    private var searchField: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass").foregroundStyle(NotesTheme.ink3)
            TextField("Search notes", text: $query).textFieldStyle(.plain).focused($searchFocused)
        }
        .font(.system(size: 15))
        .padding(.horizontal, 14).frame(height: 40)
        .background(Capsule().fill(NotesTheme.raised))
        .overlay(Capsule().strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
    }

    private var folderChips: some View {
        ScrollView(.horizontal) {
            HStack(spacing: 6) {
                folderChip("All", selected: folder == nil) { folder = nil }
                ForEach(store.folders) { f in
                    folderChip(f.name, selected: folder == f.id) { folder = folder == f.id ? nil : f.id }
                        .contextMenu {
                            Button { folderName = f.name; folderPrompt = FolderPrompt(editing: f) } label: { Label("Rename", systemImage: "pencil") }
                            Button(role: .destructive) { if folder == f.id { folder = nil }; Task { await store.deleteFolder(f.id) } } label: {
                                Label("Delete folder", systemImage: "trash")
                            }
                        }
                }
                Button { folderName = ""; folderPrompt = FolderPrompt(editing: nil) } label: {
                    Image(systemName: "plus").font(.system(size: 12, weight: .semibold)).foregroundStyle(NotesTheme.ink2)
                        .frame(width: 30, height: 30)
                        .background(Circle().strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
                }
                .buttonStyle(.plain)
            }
        }
        .scrollIndicators(.hidden)
    }

    private func folderChip(_ name: String, selected: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 5) {
                if name != "All" { Image(systemName: "folder").font(.system(size: 11, weight: .medium)) }
                Text(name)
            }
            .font(.system(size: 13, weight: .medium))
            .foregroundStyle(selected ? Color.white : NotesTheme.ink2)
            .padding(.horizontal, 12).frame(height: 30)
            .background(Capsule().fill(selected ? NotesTheme.black : NotesTheme.raised))
            .overlay(Capsule().strokeBorder(selected ? .clear : NotesTheme.hairline, lineWidth: 0.5))
        }
        .buttonStyle(.plain)
    }

    private func sectionLabel(_ s: String) -> some View {
        Text(s).font(.system(size: 13, weight: .medium)).foregroundStyle(NotesTheme.ink3)
            .padding(.top, 24).padding(.bottom, 8)
    }

    @ViewBuilder private var comingUp: some View {
        if !calendar.events.isEmpty {
            HStack {
                sectionLabel("Coming up")
                Spacer()
                if calendar.events.count > 3 {
                    Button(showAllEvents ? "Show less" : "Show more") { withAnimation { showAllEvents.toggle() } }
                        .font(.system(size: 13)).foregroundStyle(NotesTheme.ink3).buttonStyle(.plain)
                        .padding(.top, 24).padding(.bottom, 8)
                }
            }
            let shown = showAllEvents ? calendar.events : Array(calendar.events.prefix(3))
            VStack(spacing: 8) {
                ForEach(Array(shown.enumerated()), id: \.element.id) { i, e in
                    EventCard(event: e, prominent: i == 0) { startNote(for: e) }
                }
            }
        } else if calendar.canAsk {
            sectionLabel("Coming up")
            Button { Task { await calendar.requestAccess() } } label: {
                HStack(spacing: 10) {
                    Image(systemName: "calendar").foregroundStyle(NotesTheme.accent)
                    Text("Connect calendar").foregroundStyle(NotesTheme.ink)
                    Spacer()
                    Image(systemName: "chevron.right").font(.system(size: 12, weight: .semibold)).foregroundStyle(NotesTheme.ink4)
                }
                .font(.system(size: 15, weight: .medium))
            }
            .buttonStyle(CardStyle(sidebar: false, selected: false))
        }
    }

    @ViewBuilder private var bottomButton: some View {
        HStack {
            if model.isRecording {
                Button { open(.live) } label: { RecordingPill(model: model) }.buttonStyle(.plain)
            } else {
                Button { if model.startNote(folder: folder) { open(.live) } } label: {
                    Label("New note", systemImage: "square.and.pencil")
                }
                .buttonStyle(PrimaryButtonStyle())
                .shadow(color: .black.opacity(0.18), radius: 12, y: 4)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.bottom, 10)
    }

    private func startNote(for e: UpcomingEvent) {
        if model.isRecording { open(.live); return }
        if model.startNote(title: e.title, attendees: e.attendees, folder: folder) { open(.live) }
    }
}

struct NoteRow: View {
    let note: NoteSummary

    var body: some View {
        let title = note.title?.isEmpty == false ? note.title! : nil
        HStack(spacing: 12) {
            Image(systemName: icon)
                .font(.system(size: 14, weight: .medium)).foregroundStyle(NotesTheme.ink2)
                .frame(width: 36, height: 36)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(NotesTheme.soft))
            VStack(alignment: .leading, spacing: 2) {
                Text(title ?? "Untitled").font(.system(size: 15, weight: .semibold))
                    .foregroundStyle(title == nil ? NotesTheme.ink3 : NotesTheme.ink).lineLimit(1)
                HStack(spacing: 6) {
                    if let status = NotesTheme.statusLabel(note.status) {
                        if note.status != "error" { PulsingDot(color: NotesTheme.accent) }
                        Text(status)
                    } else {
                        Text(subtitle)
                    }
                }
                .font(.system(size: 13)).foregroundStyle(NotesTheme.ink3).lineLimit(1)
            }
            Spacer(minLength: 8)
        }
        .contentShape(Rectangle())
    }

    private var icon: String {
        if !(note.attendees ?? []).isEmpty { return "calendar" }
        return note.isFinished ? "doc.text" : "waveform"
    }

    private var subtitle: String {
        var parts = [NoteDates.time(note.startedAt)]
        let people = note.attendees ?? []
        if !people.isEmpty { parts.append(attendeeText(people)) } else { parts.append(NoteDates.length(note.duration)) }
        return parts.joined(separator: " · ")
    }
}

struct EventCard: View {
    let event: UpcomingEvent
    let prominent: Bool
    let start: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Button(action: start) {
                HStack(spacing: 12) {
                    VStack(spacing: 0) {
                        Text(event.start.formatted(.dateTime.month(.abbreviated)).uppercased())
                            .font(.system(size: 10, weight: .bold)).foregroundStyle(NotesTheme.accent)
                        Text(event.start.formatted(.dateTime.day()))
                            .font(NotesTheme.display(20)).foregroundStyle(NotesTheme.ink)
                    }
                    .frame(width: 44, height: 46)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(NotesTheme.soft))
                    VStack(alignment: .leading, spacing: 2) {
                        Text(event.title).font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink).lineLimit(1)
                        Text(subtitle).font(.system(size: 13)).foregroundStyle(NotesTheme.ink3).lineLimit(1)
                    }
                    Spacer()
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            if prominent {
                Button(action: start) { Text("Start notes").frame(maxWidth: .infinity) }
                    .buttonStyle(PrimaryButtonStyle())
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(NotesTheme.raised))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
    }

    private var subtitle: String {
        var s = "\(NoteDates.dayLabel(event.start)), \(NoteDates.time(event.start))"
        if !event.attendees.isEmpty { s += " · \(event.attendees.count) attendee\(event.attendees.count == 1 ? "" : "s")" }
        return s
    }
}

struct CardStyle: ButtonStyle {
    let sidebar: Bool
    let selected: Bool
    @State private var hover = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .padding(sidebar ? 8 : 12)
            .background(
                RoundedRectangle(cornerRadius: sidebar ? 10 : 16, style: .continuous)
                    .fill(sidebar ? (selected || hover ? NotesTheme.soft : .clear) : NotesTheme.raised)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .strokeBorder(sidebar ? .clear : NotesTheme.hairline, lineWidth: 0.5)
            )
            .opacity(configuration.isPressed ? 0.6 : 1)
            .onHover { hover = $0 }
    }
}

/// Floating pill shown while a note is recording and you're elsewhere in the app.
struct RecordingPill: View {
    @ObservedObject var model: AppModel

    var body: some View {
        TimelineView(.periodic(from: .now, by: 0.5)) { tl in
            HStack(spacing: 10) {
                LevelBars(model: model, tint: .white).frame(width: 22, height: 16)
                Text(model.draftTitle.isEmpty ? "New note" : model.draftTitle).lineLimit(1)
                Text(formatElapsed(model.elapsed(at: tl.date))).monospacedDigit().foregroundStyle(.white.opacity(0.7))
            }
            .font(.system(size: 15, weight: .semibold)).foregroundStyle(.white)
            .padding(.horizontal, 18).frame(height: 46)
            .background(Capsule().fill(NotesTheme.black))
            .shadow(color: .black.opacity(0.18), radius: 12, y: 4)
        }
    }
}

/// Five bars that dance with the live mic level.
struct LevelBars: View {
    @ObservedObject var model: AppModel
    var tint: Color = NotesTheme.accent

    var body: some View {
        TimelineView(.animation) { tl in
            Canvas { ctx, size in
                let t = tl.date.timeIntervalSinceReferenceDate
                let level = model.level
                let w = size.width / 9
                for i in 0..<5 {
                    let wobble = 0.55 + 0.45 * sin(t * (9 + Double(i) * 2.3) + Double(i) * 1.7)
                    let shape = [0.55, 0.85, 1.0, 0.75, 0.5][i]
                    let h = max(w, size.height * (0.15 + 0.85 * level * wobble * shape))
                    let r = CGRect(x: CGFloat(i) * 2 * w, y: (size.height - h) / 2, width: w, height: h)
                    ctx.fill(Path(roundedRect: r, cornerRadius: w / 2), with: .color(tint.opacity(model.isPaused ? 0.35 : 1)))
                }
            }
        }
    }
}

struct SearchRow: View {
    let hit: SearchHit
    let query: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(hit.title?.isEmpty == false ? hit.title! : "Untitled").font(.system(size: 15, weight: .semibold))
                    .foregroundStyle(NotesTheme.ink).lineLimit(1)
                Spacer()
                if let d = NoteDates.parse(hit.started_at) {
                    Text(NoteDates.dayLabel(d)).font(.system(size: 12)).foregroundStyle(NotesTheme.ink4)
                }
            }
            if hit.match != "title", !hit.snippet.isEmpty {
                Text(highlighted).font(.system(size: 13)).foregroundStyle(NotesTheme.ink3).lineLimit(2)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
    }

    private var highlighted: AttributedString {
        var a = AttributedString(hit.snippet)
        for w in query.lowercased().split(separator: " ") where w.count > 1 {
            var start = a.startIndex
            while let r = a[start...].range(of: String(w), options: .caseInsensitive) {
                a[r].foregroundColor = NotesTheme.ink
                a[r].font = .system(size: 13, weight: .semibold)
                start = r.upperBound
            }
        }
        return a
    }
}
