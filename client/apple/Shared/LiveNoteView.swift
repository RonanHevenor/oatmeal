import SwiftUI

/// The note while it's being recorded: title, chips, your own notes, and the recording bar.
struct LiveNoteView: View {
    @ObservedObject var model: AppModel
    @ObservedObject var store: NotesStore
    var onBack: (() -> Void)?
    let onEnded: (String?) -> Void
    @FocusState private var notesFocused: Bool
    @FocusState private var titleFocused: Bool
    private var typing: Bool { notesFocused || titleFocused }
    @State private var transcriptOpen = false
    @State private var ask: AskRequest?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                if let onBack {
                    Button(action: onBack) { RoundIcon(systemName: "chevron.left") }.buttonStyle(.plain)
                }
                Spacer()
            }
            .frame(height: 32).padding(.top, 8)

            TextField("New note", text: $model.draftTitle, axis: .vertical)
                .font(NotesTheme.display(30)).foregroundStyle(NotesTheme.ink)
                .textFieldStyle(.plain)
                .focused($titleFocused)
                .padding(.top, 20)
                .submitLabel(.next)
                .onSubmit { notesFocused = true }

            HStack(spacing: 6) {
                Chip(text: "Today, \(NoteDates.time(model.startedAt ?? Date()))", icon: "calendar")
                if !model.draftAttendees.isEmpty { Chip(text: attendeeText(model.draftAttendees), icon: "person.2") }
                TemplateChip(store: store, current: model.draftTemplate) { model.draftTemplate = $0 }
            }
            .padding(.top, 12)

            ZStack(alignment: .topLeading) {
                if model.draftNotes.isEmpty {
                    Text("Write notes…").font(.system(size: 16)).foregroundStyle(NotesTheme.ink4)
                        .padding(.top, 8).padding(.leading, 5).allowsHitTesting(false)
                }
                TextEditor(text: $model.draftNotes)
                    .font(.system(size: 16)).foregroundStyle(NotesTheme.ink)
                    .scrollContentBackground(.hidden)
                    .scrollDismissesKeyboard(.interactively)
                    .focused($notesFocused)
            }
            .padding(.top, 18)
            .frame(maxHeight: .infinity)
        }
        .frame(maxWidth: 680, alignment: .leading)
        .padding(.horizontal, 20)
        .frame(maxWidth: .infinity)
        .background(NotesTheme.surface)
        .safeAreaInset(edge: .bottom) {
            // while you type, the keyboard gets the room; the bars come back when you're done
            if !typing {
                VStack(spacing: 8) {
                    askRow
                    recordingBar
                }
                .background(NotesTheme.surface)
                .transition(.opacity)
            }
        }
        .animation(.easeOut(duration: 0.15), value: typing)
        #if os(iOS)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                LevelBars(model: model).frame(width: 20, height: 14)
                TimelineView(.periodic(from: .now, by: 0.5)) { tl in
                    Text(formatElapsed(model.elapsed(at: tl.date))).font(.system(size: 15, weight: .medium)).monospacedDigit()
                        .foregroundStyle(NotesTheme.ink2)
                }
                Spacer()
                Button("Done") { notesFocused = false; titleFocused = false }
                    .font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink)
            }
        }
        #endif
        .sheet(isPresented: $transcriptOpen) {
            if let id = model.currentID { LiveTranscriptView(store: store, id: id) }
        }
        .sheet(item: $ask) { req in
            if let id = model.currentID {
                AskView(store: store, scope: .live(id), title: model.draftTitle.isEmpty ? "This meeting" : model.draftTitle,
                        seed: req.seed, chatID: req.chatID) { (model.draftNotes, model.draftTitle) }
            }
        }
    }

    private var askRow: some View {
        HStack(spacing: 8) {
            Button { ask = AskRequest(seed: nil) } label: { AskPill(placeholder: "Ask anything") }.buttonStyle(.plain)
            Button { ask = AskRequest(seed: Recipe.whatDidIMiss) } label: {
                Text("What did I miss?").font(.system(size: 13, weight: .semibold)).foregroundStyle(NotesTheme.accentInk)
                    .padding(.horizontal, 12).frame(height: 44)
                    .background(Capsule().fill(NotesTheme.accentFill))
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: 680)
        .padding(.horizontal, 20).padding(.top, 8)
        .frame(maxWidth: .infinity)
    }

    private var recordingBar: some View {
        HStack(spacing: 12) {
            Button { model.togglePause() } label: {
                Image(systemName: model.isPaused ? "play.fill" : "pause.fill")
                    .font(.system(size: 17, weight: .semibold)).foregroundStyle(NotesTheme.ink)
                    .frame(width: 56, height: 46)
                    .background(Capsule().fill(NotesTheme.raised))
                    .overlay(Capsule().strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
            }
            .buttonStyle(.plain)
            Spacer()
            Button { transcriptOpen = true } label: {
                HStack(spacing: 10) {
                    TimelineView(.periodic(from: .now, by: 0.25)) { tl in
                        Text(formatElapsed(model.elapsed(at: tl.date)))
                            .font(.system(size: 16, weight: .medium)).monospacedDigit()
                            .foregroundStyle(model.isPaused ? NotesTheme.ink3 : NotesTheme.ink)
                    }
                    LevelBars(model: model).frame(width: 24, height: 18)
                    Image(systemName: "chevron.up").font(.system(size: 11, weight: .bold)).foregroundStyle(NotesTheme.ink3)
                }
                .padding(.horizontal, 14).frame(height: 46)
                .background(Capsule().fill(NotesTheme.raised))
                .overlay(Capsule().strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
            }
            .buttonStyle(.plain)
            Spacer()
            Button { onEnded(model.endNote()) } label: { Text("End") }
                .buttonStyle(PrimaryButtonStyle())
        }
        .frame(maxWidth: 680)
        .padding(.horizontal, 20).padding(.bottom, 10)
        .frame(maxWidth: .infinity)
    }
}

/// The transcript so far, while the meeting is still going.
struct LiveTranscriptView: View {
    @ObservedObject var store: NotesStore
    let id: String
    @Environment(\.dismiss) private var dismiss
    @State private var lines: [LiveLine] = []
    @State private var pending = 0
    @State private var reached = true

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            SheetHeader(title: "Transcript") { dismiss() }.padding(20)
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        if lines.isEmpty {
                            HStack(spacing: 12) {
                                ProcessingDots().scaleEffect(0.6).frame(width: 38, height: 27)
                                Text(reached ? "Listening" : "Can't reach your Mac").font(.system(size: 15)).foregroundStyle(NotesTheme.ink3)
                            }
                        }
                        TranscriptView(transcript: lines.map { l in
                            "[\(formatElapsed(l.t))] " + (l.speaker.map { "\($0): " } ?? "") + l.text
                        }.joined(separator: "\n"))
                        if pending > 0 && !lines.isEmpty {
                            ProcessingDots().scaleEffect(0.5).frame(width: 32, height: 23)
                        }
                        Color.clear.frame(height: 1).id("end")
                    }
                    .padding(.horizontal, 20).padding(.bottom, 30)
                    .frame(maxWidth: 680, alignment: .leading).frame(maxWidth: .infinity)
                }
                .onChange(of: lines.count) { _, _ in withAnimation { proxy.scrollTo("end", anchor: .bottom) } }
            }
        }
        .background(NotesTheme.surface)
        #if os(macOS)
        .frame(minWidth: 520, minHeight: 560)
        #endif
        .task {
            var next = 0
            while !Task.isCancelled {
                if let s = await store.live(id, since: next) {
                    reached = true
                    lines += s.lines
                    next = s.next
                    pending = s.pending
                } else { reached = false }
                try? await Task.sleep(for: .seconds(3))
            }
        }
    }
}
