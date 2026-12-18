import SwiftUI

/// Who wrote a line: you (typed during the meeting, or edited afterwards) or the AI.
struct Authorship {
    private let userLines: [Set<String>]
    private let aiLines: Set<String>?

    init(userNotes: String?, aiNotes: String?) {
        userLines = (userNotes ?? "").components(separatedBy: .newlines).map { Set(Self.words($0)) }.filter { !$0.isEmpty }
        aiLines = aiNotes.map { Set(NoteMarkdown.parse($0).compactMap(Self.text).map(Self.key)) }
    }

    static func words(_ s: String) -> [String] {
        s.lowercased().split { !$0.isLetter && !$0.isNumber }.map(String.init)
    }
    static func key(_ s: String) -> String { words(s).joined(separator: " ") }
    static func text(_ b: NoteBlock) -> String? {
        switch b {
        case .heading(let s), .paragraph(let s), .title(let s): return s
        case .bullet(_, let s, _): return s
        }
    }

    func isUser(_ text: String) -> Bool {
        let w = Set(Self.words(text))
        guard !w.isEmpty else { return false }
        for u in userLines {
            let shared = w.intersection(u).count
            if shared >= min(2, u.count), Double(shared) / Double(min(w.count, u.count)) >= 0.7 { return true }
        }
        if let aiLines { return !aiLines.contains(Self.key(text)) }
        return false
    }
}

/// Finished notes you can edit in place, Granola-style: tap a line to edit it, Return adds a line below.
struct EditableNoteBody: View {
    let markdown: String
    let authorship: Authorship
    let onSave: (String) -> Void
    var onEditing: (Bool) -> Void = { _ in }

    struct Line: Identifiable, Equatable {
        enum Kind: Equatable { case heading, paragraph, bullet(level: Int, task: Bool?) }
        let id = UUID()
        var kind: Kind
        var text: String
    }

    @State private var title: String?
    @State private var lines: [Line] = []
    @State private var editing: UUID?
    @State private var loadedFrom = ""
    @FocusState private var focus: UUID?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach($lines) { $line in
                row($line).padding(.top, topPadding(line))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .onAppear(perform: load)
        .onChange(of: markdown) { _, _ in if editing == nil { load() } }
        .onChange(of: focus) { old, new in
            if let old, old != new { commit(old) }
            if new != nil || editing == old { editing = new }
            onEditing(new != nil)
        }
    }

    private func load() {
        guard markdown != loadedFrom else { return }
        loadedFrom = markdown
        title = nil
        lines = NoteMarkdown.parse(markdown).compactMap { b in
            switch b {
            case .title(let s): title = s; return nil
            case .heading(let s): return Line(kind: .heading, text: s)
            case .paragraph(let s): return Line(kind: .paragraph, text: s)
            case .bullet(let l, let s, let t): return Line(kind: .bullet(level: l, task: t), text: s)
            }
        }
    }

    private func topPadding(_ l: Line) -> CGFloat {
        guard l.kind == .heading else { return 0 }
        return lines.first?.id == l.id ? 4 : 24
    }

    @ViewBuilder private func row(_ line: Binding<Line>) -> some View {
        let l = line.wrappedValue
        let mine = authorship.isUser(l.text)
        let color = l.kind == .heading ? NotesTheme.ink : (mine ? NotesTheme.ink : NotesTheme.ink3)
        HStack(alignment: .top, spacing: 10) {
            if case .bullet(_, let task) = l.kind {
                marker(task: task, level: level(l), color: color)
                    .frame(width: 14, height: 24)
                    .onTapGesture { toggleTask(l.id) }
            }
            if editing == l.id {
                TextField("", text: line.text, axis: .vertical)
                    .textFieldStyle(.plain)
                    .font(font(l)).foregroundStyle(NotesTheme.ink)
                    .lineSpacing(6)
                    .focused($focus, equals: l.id)
                    .onSubmit { newLine(after: l.id) }
            } else {
                Text(NoteMarkdown.inline(l.text))
                    .font(font(l)).foregroundStyle(color)
                    .strikethrough(isDone(l), color: NotesTheme.ink3)
                    .lineSpacing(6)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
                    .onTapGesture { beginEditing(l.id) }
            }
        }
        .padding(.leading, CGFloat(level(l)) * 20)
    }

    private func font(_ l: Line) -> Font {
        l.kind == .heading ? .system(size: 17, weight: .semibold) : .system(size: 16)
    }
    private func level(_ l: Line) -> Int { if case .bullet(let lv, _) = l.kind { return lv }; return 0 }
    private func isDone(_ l: Line) -> Bool { if case .bullet(_, let t) = l.kind { return t == true }; return false }

    @ViewBuilder private func marker(task: Bool?, level: Int, color: Color) -> some View {
        if let task {
            RoundedRectangle(cornerRadius: 4, style: .continuous)
                .strokeBorder(NotesTheme.ink3, lineWidth: 1.2)
                .background(RoundedRectangle(cornerRadius: 4).fill(task ? NotesTheme.accentFill : .clear))
                .overlay { if task { Image(systemName: "checkmark").font(.system(size: 8, weight: .bold)).foregroundStyle(NotesTheme.accentInk) } }
                .frame(width: 14, height: 14)
        } else if level == 0 {
            Circle().fill(color).frame(width: 5, height: 5)
        } else {
            Circle().strokeBorder(color, lineWidth: 1).frame(width: 5.5, height: 5.5)
        }
    }

    /// Swap the line to a text field first, then focus it once it exists, so the keyboard stays up.
    private func beginEditing(_ id: UUID) {
        editing = id
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { focus = id }
    }

    private func toggleTask(_ id: UUID) {
        guard let i = lines.firstIndex(where: { $0.id == id }), case .bullet(let lv, let t?) = lines[i].kind else { return }
        lines[i].kind = .bullet(level: lv, task: !t)
        save()
    }

    private func newLine(after id: UUID) {
        guard let i = lines.firstIndex(where: { $0.id == id }) else { return }
        let kind: Line.Kind
        switch lines[i].kind {
        case .bullet(let lv, let t): kind = .bullet(level: lv, task: t == nil ? nil : false)
        case .heading: kind = .bullet(level: 0, task: nil)
        case .paragraph: kind = .paragraph
        }
        let new = Line(kind: kind, text: "")
        lines.insert(new, at: i + 1)
        beginEditing(new.id)
    }

    private func commit(_ id: UUID) {
        if let i = lines.firstIndex(where: { $0.id == id }) {
            lines[i].text = lines[i].text.replacingOccurrences(of: "\n", with: " ").trimmingCharacters(in: .whitespaces)
            if lines[i].text.isEmpty { lines.remove(at: i) }
        }
        save()
    }

    private func save() {
        let md = Self.serialize(title: title, lines: lines)
        guard md != loadedFrom else { return }
        loadedFrom = md
        onSave(md)
    }

    static func serialize(title: String?, lines: [Line]) -> String {
        var out: [String] = []
        if let title { out.append("# \(title)"); out.append("") }
        var prevBullet = false
        for l in lines {
            switch l.kind {
            case .heading:
                if !out.isEmpty, out.last != "" { out.append("") }
                out.append("### \(l.text)")
                prevBullet = false
            case .paragraph:
                if !out.isEmpty, out.last != "" { out.append("") }
                out.append(l.text); out.append("")
                prevBullet = false
            case .bullet(let lv, let t):
                _ = prevBullet
                let box = t.map { $0 ? "[x] " : "[ ] " } ?? ""
                out.append(String(repeating: "  ", count: lv) + "- " + box + l.text)
                prevBullet = true
            }
        }
        while out.last == "" { out.removeLast() }
        return out.joined(separator: "\n") + "\n"
    }
}
