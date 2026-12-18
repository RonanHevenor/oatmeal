import Foundation

/// The small Markdown subset the server writes: "# title", "### heading", paragraphs, nested "-" bullets,
/// "- [ ]" tasks.
enum NoteBlock: Equatable {
    case title(String)
    case heading(String)
    case paragraph(String)
    case bullet(level: Int, text: String, task: Bool?)   // task: nil = plain, false = open, true = done
}

enum NoteMarkdown {
    static func parse(_ md: String) -> [NoteBlock] {
        var out: [NoteBlock] = []
        var paragraph: [String] = []
        func flush() {
            if !paragraph.isEmpty { out.append(.paragraph(paragraph.joined(separator: " "))); paragraph = [] }
        }
        for raw in md.components(separatedBy: .newlines) {
            let line = raw.replacingOccurrences(of: "\t", with: "    ")
            let trimmed = line.trimmingCharacters(in: .whitespaces)
            if trimmed.isEmpty || trimmed == "---" { flush(); continue }
            if trimmed.hasPrefix("#") {
                flush()
                let hashes = trimmed.prefix { $0 == "#" }.count
                let text = trimmed.dropFirst(hashes).trimmingCharacters(in: .whitespaces)
                out.append(hashes == 1 ? .title(text) : .heading(text))
                continue
            }
            if let m = trimmed.firstMatch(of: #/^[-*•]\s+(.*)$/#) {
                flush()
                let indent = line.prefix { $0 == " " }.count
                var text = String(m.1)
                var task: Bool?
                if let t = text.firstMatch(of: #/^\[( |x|X)\]\s*(.*)$/#) {
                    task = t.1 != " "
                    text = String(t.2)
                }
                out.append(.bullet(level: min(indent / 2, 3), text: text, task: task))
                continue
            }
            paragraph.append(trimmed)
        }
        flush()
        return out
    }

    /// Inline Markdown (bold, italics, links) as an AttributedString; falls back to plain text.
    static func inline(_ s: String) -> AttributedString {
        (try? AttributedString(markdown: s, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)))
            ?? AttributedString(s)
    }
}

/// One transcript line: "[m:ss] Me: text".
struct TranscriptLine: Identifiable, Equatable {
    let id: Int
    let time: String
    let speaker: String?   // "Me", "Them" or nil
    let text: String

    static func parse(_ transcript: String) -> [TranscriptLine] {
        var out: [TranscriptLine] = []
        for line in transcript.components(separatedBy: .newlines) where !line.trimmingCharacters(in: .whitespaces).isEmpty {
            if let m = line.firstMatch(of: #/^\[([\d:]+)\]\s*(?:(Me|Them):\s*)?(.*)$/#) {
                out.append(TranscriptLine(id: out.count, time: String(m.1), speaker: m.2.map(String.init), text: String(m.3)))
            } else {
                out.append(TranscriptLine(id: out.count, time: "", speaker: nil, text: line))
            }
        }
        return out
    }

    /// Consecutive lines from the same speaker merged into one bubble.
    static func bubbles(_ lines: [TranscriptLine]) -> [TranscriptLine] {
        var out: [TranscriptLine] = []
        for l in lines {
            if let last = out.last, last.speaker == l.speaker, l.speaker != nil {
                out[out.count - 1] = TranscriptLine(id: last.id, time: last.time, speaker: last.speaker, text: last.text + " " + l.text)
            } else {
                out.append(l)
            }
        }
        return out
    }
}
