import SwiftUI
#if os(macOS)
import AppKit
#else
import UIKit
#endif

// MARK: - Tokens (SPEC.md › Notes)

enum NotesTheme {
    static let surface = Color(hex: 0xF7F7F2)
    static let raised = Color.white
    static let soft = Color(hex: 0xEFEFE8)
    static let sidebar = Color(hex: 0xEFEEE7)
    static let hairline = Color(hex: 0x47432A).opacity(0.2)
    static let ink = Color(hex: 0x292929)
    static let ink2 = Color(hex: 0x4E4D4B)
    static let ink3 = Color(hex: 0x72726E)
    static let ink4 = Color(hex: 0x818179)
    static let accent = Color(hex: 0xE24FD4)          // Oatmeal orchid (the icon)
    static let accentFill = Color(hex: 0xE24FD4).opacity(0.16)
    static let accentInk = Color(hex: 0x7A2B6E)
    static let black = Color(hex: 0x1C1A18)
    static let processing = Color(hex: 0xFF5A36)
    static let pastels: [Color] = [0xDCEBFA, 0xFFE0D6, 0xE6EAD0, 0xEFE3F7, 0xF8EDC9].map { Color(hex: $0) }

    static func display(_ size: CGFloat) -> Font { .system(size: size, weight: .regular, design: .serif) }

    static func pastel(for id: String) -> Color {
        var h: UInt32 = 2166136261
        for b in id.utf8 { h = (h ^ UInt32(b)) &* 16777619 }
        return pastels[Int(h % UInt32(pastels.count))]
    }

    static func statusLabel(_ status: String) -> String? {
        switch status {
        case "queued": return "Transcribing"
        case "transcribing": return "Transcribing"
        case "summarizing": return "Writing notes"
        case "pending": return "Waiting to upload"
        case "error": return "Failed"
        default: return nil
        }
    }
}

extension Color {
    init(hex: UInt32) {
        self.init(red: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255, blue: Double(hex & 0xFF) / 255)
    }
}

// MARK: - Small pieces

struct PulsingDot: View {
    var color: Color = NotesTheme.processing
    var body: some View {
        TimelineView(.animation) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            Circle().fill(color).frame(width: 7, height: 7)
                .opacity(0.35 + 0.65 * pow(sin(t * .pi / 1.2), 2))
        }
        .frame(width: 7, height: 7)
    }
}

struct Chip: View {
    let text: String
    var icon: String? = nil
    var body: some View {
        HStack(spacing: 5) {
            if let icon { Image(systemName: icon).font(.system(size: 11, weight: .medium)) }
            Text(text).lineLimit(1)
        }
        .font(.system(size: 13)).foregroundStyle(NotesTheme.ink2)
        .padding(.vertical, 6).padding(.horizontal, 10)
        .background(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
    }
}

/// Black capsule, the app's primary button.
struct PrimaryButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 15, weight: .semibold)).foregroundStyle(.white)
            .padding(.horizontal, 20).frame(height: 46)
            .background(Capsule().fill(NotesTheme.black))
            .opacity(configuration.isPressed ? 0.75 : 1)
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
    }
}

func attendeeText(_ people: [String]) -> String {
    switch people.count {
    case 0: return ""
    case 1: return people[0]
    case 2: return "\(people[0]), \(people[1])"
    default: return "\(people[0]) +\(people.count - 1)"
    }
}

struct RoundIcon: View {
    let systemName: String
    var body: some View {
        Image(systemName: systemName).font(.system(size: 13, weight: .semibold)).foregroundStyle(NotesTheme.ink)
            .frame(width: 32, height: 32).background(Circle().fill(NotesTheme.soft))
    }
}

/// A 7×5 patch of the clock's dots with a ripple running through it, while the server works.
struct ProcessingDots: View {
    var body: some View {
        TimelineView(.animation) { tl in
            Canvas { ctx, _ in
                let t = tl.date.timeIntervalSinceReferenceDate
                for r in 0..<5 {
                    for c in 0..<7 {
                        let d = hypot(Double(c) - 3, Double(r) - 2)
                        let a = 0.25 + 0.75 * pow(max(0, sin(t * 3 - d * 0.9)), 3)
                        let s = 5.0 * (0.7 + 0.3 * a)
                        ctx.fill(Path(ellipseIn: CGRect(x: Double(c) * 9 + 4.5 - s / 2, y: Double(r) * 9 + 4.5 - s / 2, width: s, height: s)),
                                 with: .color(NotesTheme.ink4.opacity(a)))
                    }
                }
            }
        }
        .frame(width: 63, height: 45)
    }
}

// MARK: - Note

struct NoteView: View {
    @ObservedObject var store: NotesStore
    let id: String
    var fallback: NoteSummary?
    var onBack: (() -> Void)?
    var onDeleted: (() -> Void)?

    enum Tab { case notes, transcript }
    @State private var tab: Tab = .notes
    @State private var editingTitle = false
    @State private var titleDraft = ""
    @State private var confirmDelete = false
    @State private var ask: AskRequest?
    @State private var lastChat: ChatSummary?
    @State private var editingNotes = false
    @FocusState private var titleFocused: Bool

    private var detail: NoteDetail? { store.details[id] }
    private var summary: NoteSummary? { store.items.first { $0.id == id } ?? fallback }
    private var onServer: Bool { detail != nil || store.items.contains { $0.id == id } }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                topBar
                titleView.padding(.top, 20)
                chips.padding(.top, 12)
                if transcriptOnly {
                    TranscriptView(transcript: detail?.transcript ?? "").padding(.top, 24)
                } else {
                    segmented.padding(.top, 18)
                    Group {
                        switch tab {
                        case .notes: notesBody
                        case .transcript: TranscriptView(transcript: detail?.transcript ?? "")
                        }
                    }
                    .padding(.top, 22)
                }
            }
            .frame(maxWidth: 680, alignment: .leading)
            .padding(.horizontal, 20)
            .padding(.bottom, 140)
            .frame(maxWidth: .infinity)
        }
        .scrollIndicators(.hidden)
        .background(NotesTheme.surface)
        .scrollDismissesKeyboard(.interactively)
        .safeAreaInset(edge: .bottom) { if status == "done" && !editingNotes && !editingTitle { askBar } }
        #if os(iOS)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button("Done") {
                    UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
                }
                .font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink)
            }
        }
        #endif
        .task(id: id) {
            await store.load(id)
            lastChat = await store.chats(noteID: id)?.first
        }
        .sheet(item: $ask, onDismiss: { Task { lastChat = await store.chats(noteID: id)?.first } }) { req in
            AskView(store: store, scope: .note(id), title: title, seed: req.seed, chatID: req.chatID)
        }
        .confirmationDialog("Delete this note?", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("Delete", role: .destructive) {
                Task { if await store.delete(id) { onDeleted?() } }
            }
        }
    }

    private var title: String {
        let t = detail?.title ?? summary?.title
        return (t?.isEmpty == false ? t : nil) ?? "Untitled"
    }

    private var status: String { detail?.status ?? summary?.status ?? "queued" }
    private var userNotes: String? { (detail?.user_notes ?? summary?.user_notes).flatMap { $0.isEmpty ? nil : $0 } }
    private var attendees: [String] { detail?.attendees ?? summary?.attendees ?? [] }
    private var folder: String? { detail?.folder ?? summary?.folder }

    /// Finished with too little said for notes: just the transcript, no tabs.
    private var transcriptOnly: Bool { status == "done" && (detail?.notes ?? "").isEmpty && userNotes == nil }

    @ViewBuilder private var titleView: some View {
        if editingTitle {
            TextField("Title", text: $titleDraft, axis: .vertical)
                .font(NotesTheme.display(30)).foregroundStyle(NotesTheme.ink)
                .focused($titleFocused)
                .onSubmit(commitTitle)
                .onChange(of: titleFocused) { _, f in if !f { commitTitle() } }
        } else {
            Text(title).font(NotesTheme.display(30)).foregroundStyle(NotesTheme.ink)
                .lineSpacing(4)
                .onTapGesture {
                    guard onServer else { return }
                    titleDraft = title == "Untitled" ? "" : title
                    editingTitle = true
                    titleFocused = true
                }
        }
    }

    private func commitTitle() {
        guard editingTitle else { return }
        editingTitle = false
        let t = titleDraft.trimmingCharacters(in: .whitespacesAndNewlines)
        if !t.isEmpty, t != title { Task { await store.rename(id, to: t) } }
    }

    private var topBar: some View {
        HStack(spacing: 8) {
            if let onBack {
                Button(action: onBack) { RoundIcon(systemName: "chevron.left") }.buttonStyle(.plain)
            }
            Spacer()
            if let md = detail?.notes, !md.isEmpty {
                ShareLink(item: md) { RoundIcon(systemName: "square.and.arrow.up") }.buttonStyle(.plain)
            }
            if onServer {
                Menu {
                    Button { titleDraft = title; editingTitle = true; titleFocused = true } label: { Label("Rename", systemImage: "pencil") }
                    Menu {
                        Button { Task { await store.move(id, to: nil) } } label: {
                            if folder == nil { Label("None", systemImage: "checkmark") } else { Text("None") }
                        }
                        ForEach(store.folders) { f in
                            Button { Task { await store.move(id, to: f.id) } } label: {
                                if folder == f.id { Label(f.name, systemImage: "checkmark") } else { Text(f.name) }
                            }
                        }
                    } label: { Label("Move to folder", systemImage: "folder") }
                    if detail?.transcript != nil {
                        Button { Task { await store.regenerate(id) } } label: { Label("Regenerate notes", systemImage: "arrow.clockwise") }
                    }
                    Divider()
                    Button(role: .destructive) { confirmDelete = true } label: { Label("Delete", systemImage: "trash") }
                } label: { RoundIcon(systemName: "ellipsis") }
                .menuStyle(.button).buttonStyle(.plain).menuIndicator(.hidden)
            }
        }
        .frame(height: 32)
        .padding(.top, 8)
    }

    private var chips: some View {
        let started = NoteDates.parse(detail?.started_at ?? summary?.started_at ?? "")
        return HStack(spacing: 6) {
            if let started {
                Chip(text: "\(NoteDates.dayLabel(started)), \(NoteDates.time(started))", icon: "calendar")
            }
            if !attendees.isEmpty { Chip(text: attendeeText(attendees), icon: "person.2") }
            Chip(text: NoteDates.length(detail?.duration ?? summary?.duration ?? 0), icon: "waveform")
            if onServer, status == "done" || status == "error" {
                TemplateChip(store: store, current: detail?.template ?? "auto", resolved: detail?.template_used) { t in
                    Task { await store.setTemplate(id, to: t) }
                }
            }
        }
    }

    private var segmented: some View {
        HStack(spacing: 2) {
            segment("Notes", .notes)
            segment("Transcript", .transcript)
        }
        .padding(3)
        .background(Capsule().fill(NotesTheme.soft))
    }

    private func segment(_ label: String, _ t: Tab) -> some View {
        Button { withAnimation(.easeInOut(duration: 0.18)) { tab = t } } label: {
            Text(label).font(.system(size: 13, weight: .medium))
                .foregroundStyle(tab == t ? NotesTheme.ink : NotesTheme.ink3)
                .padding(.vertical, 6).padding(.horizontal, 14)
                .background(Capsule().fill(tab == t ? NotesTheme.raised : .clear)
                    .shadow(color: .black.opacity(tab == t ? 0.08 : 0), radius: 2, y: 1))
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder private var notesBody: some View {
        if let md = detail?.notes, !md.isEmpty, status == "done" {
            EditableNoteBody(markdown: md, authorship: Authorship(userNotes: userNotes, aiNotes: detail?.ai_notes),
                             onSave: { new in Task { await store.saveNotes(id, markdown: new) } },
                             onEditing: { editingNotes = $0 })
        } else if status == "error" {
            Text(detail?.error ?? "Failed").font(.system(size: 15)).foregroundStyle(NotesTheme.ink3)
        } else {
            VStack(alignment: .leading, spacing: 22) {
                if let userNotes { NoteBody(blocks: NoteMarkdown.parse(userNotes)) }
                if status != "done" {
                    HStack(spacing: 12) {
                        ProcessingDots().scaleEffect(0.6).frame(width: 38, height: 27)
                        Text(NotesTheme.statusLabel(status) ?? "").font(.system(size: 15)).foregroundStyle(NotesTheme.ink3)
                    }
                }
            }
            .padding(.top, 4)
        }
    }

    private var askBar: some View {
        VStack(spacing: 10) {
            ScrollView(.horizontal) {
                HStack(spacing: 6) {
                    if let lastChat {
                        Button { ask = AskRequest(seed: nil, chatID: lastChat.id) } label: {
                            HStack(spacing: 5) {
                                Image(systemName: "bubble.left.and.bubble.right").font(.system(size: 11, weight: .semibold))
                                Text("Continue chat")
                            }
                            .font(.system(size: 13, weight: .medium)).foregroundStyle(NotesTheme.accentInk)
                            .padding(.horizontal, 12).frame(height: 30)
                            .background(Capsule().fill(NotesTheme.accentFill))
                        }
                        .buttonStyle(.plain)
                    }
                    ForEach(store.recipes) { r in
                        Button { ask = AskRequest(seed: r.prompt) } label: { RecipeChip(label: r.label) }
                            .buttonStyle(.plain)
                    }
                }
                .padding(.horizontal, 20)
            }
            .scrollIndicators(.hidden)
            Button { ask = AskRequest(seed: nil) } label: { AskPill(placeholder: "Ask anything") }
                .buttonStyle(.plain)
                .padding(.horizontal, 20)
        }
        .frame(maxWidth: 720)
        .padding(.top, 10).padding(.bottom, 8)
        .frame(maxWidth: .infinity)
        .background(NotesTheme.surface.opacity(0.96))
    }
}

struct AskRequest: Identifiable { let id = UUID(); let seed: String?; var chatID: String? = nil }

struct AskPill: View {
    let placeholder: String
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "sparkle").foregroundStyle(NotesTheme.accent)
            Text(placeholder).foregroundStyle(NotesTheme.ink3)
            Spacer()
            Image(systemName: "arrow.up").font(.system(size: 13, weight: .bold)).foregroundStyle(.white)
                .frame(width: 28, height: 28).background(Circle().fill(NotesTheme.black))
        }
        .font(.system(size: 15))
        .padding(.leading, 16).padding(.trailing, 7).frame(height: 44)
        .background(Capsule().fill(NotesTheme.raised))
        .overlay(Capsule().strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
        .shadow(color: .black.opacity(0.06), radius: 10, y: 3)
        .contentShape(Capsule())
    }
}

struct NoteBody: View {
    let blocks: [NoteBlock]

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { i, block in
                switch block {
                case .title:
                    EmptyView()
                case .paragraph(let s):
                    Text(NoteMarkdown.inline(s)).font(.system(size: 16)).foregroundStyle(NotesTheme.ink2)
                        .lineSpacing(6).padding(.bottom, 4)
                case .heading(let s):
                    Text(NoteMarkdown.inline(s)).font(.system(size: 17, weight: .semibold)).foregroundStyle(NotesTheme.ink)
                        .padding(.top, i <= 1 ? 4 : 26).padding(.bottom, 2)
                case .bullet(let level, let s, let task):
                    HStack(alignment: .top, spacing: 10) {
                        marker(level: level, task: task).frame(width: 14, height: 24)
                        Text(NoteMarkdown.inline(s)).font(.system(size: 16))
                            .foregroundStyle(level == 0 ? NotesTheme.ink : NotesTheme.ink2)
                            .strikethrough(task == true, color: NotesTheme.ink3)
                            .lineSpacing(6)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.leading, CGFloat(level) * 20)
                }
            }
        }
        .textSelection(.enabled)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private func marker(level: Int, task: Bool?) -> some View {
        if let task {
            RoundedRectangle(cornerRadius: 4, style: .continuous)
                .strokeBorder(NotesTheme.ink3, lineWidth: 1.2)
                .background(RoundedRectangle(cornerRadius: 4).fill(task ? NotesTheme.accentFill : .clear))
                .frame(width: 14, height: 14)
        } else if level == 0 {
            Circle().fill(NotesTheme.ink).frame(width: 5, height: 5)
        } else {
            Circle().strokeBorder(NotesTheme.ink2, lineWidth: 1).frame(width: 5.5, height: 5.5)
        }
    }
}

struct TranscriptView: View {
    let transcript: String

    var body: some View {
        let bubbles = TranscriptLine.bubbles(TranscriptLine.parse(transcript))
        LazyVStack(alignment: .leading, spacing: 8) {
            ForEach(bubbles) { b in
                HStack(alignment: .top, spacing: 0) {
                    Text(b.time).font(.system(size: 12, design: .monospaced)).foregroundStyle(NotesTheme.ink4)
                        .frame(width: 48, alignment: .leading).padding(.top, 10)
                    VStack(alignment: .leading, spacing: 4) {
                        if let who = b.speaker {
                            Text(who.uppercased()).font(.system(size: 11, weight: .semibold)).tracking(0.66)
                                .foregroundStyle(who == "Me" ? NotesTheme.accentInk : NotesTheme.ink3)
                        }
                        Text(b.text).font(.system(size: 15)).foregroundStyle(NotesTheme.ink).lineSpacing(7)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.horizontal, 12).padding(.vertical, 9)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(b.speaker == "Me" ? NotesTheme.accentFill : NotesTheme.soft))
                }
            }
        }
        .textSelection(.enabled)
    }
}

// MARK: - Containers

#if os(iOS)
/// Keeps the edge swipe-back working with the navigation bar hidden.
extension UINavigationController: @retroactive UIGestureRecognizerDelegate {
    override open func viewDidLoad() {
        super.viewDidLoad()
        interactivePopGestureRecognizer?.delegate = self
    }

    public func gestureRecognizerShouldBegin(_ g: UIGestureRecognizer) -> Bool { viewControllers.count > 1 }
}
#endif
