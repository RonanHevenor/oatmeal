import XCTest
@testable import Oatmeal

final class NoteMarkdownTests: XCTestCase {
    func testParsesServerNotes() {
        let md = """
        # Mobile app launch

        Planning call for the beta.

        ### Beta status
        - Beta ready; ~40 testers
          - Release notes due Thursday
            - deep
        - [ ] Send release notes — Sarah
        - [x] Done thing
        ---
        """
        XCTAssertEqual(NoteMarkdown.parse(md), [
            .title("Mobile app launch"),
            .paragraph("Planning call for the beta."),
            .heading("Beta status"),
            .bullet(level: 0, text: "Beta ready; ~40 testers", task: nil),
            .bullet(level: 1, text: "Release notes due Thursday", task: nil),
            .bullet(level: 2, text: "deep", task: nil),
            .bullet(level: 0, text: "Send release notes — Sarah", task: false),
            .bullet(level: 0, text: "Done thing", task: true),
        ])
    }

    func testTranscriptBubblesMergeSameSpeaker() {
        let lines = TranscriptLine.parse("[0:01] Me: hi\n[0:03] Me: there\n[0:05] Them: hello\n[1:02:03] plain")
        XCTAssertEqual(lines.count, 4)
        XCTAssertEqual(lines[3].time, "1:02:03")
        XCTAssertNil(lines[3].speaker)
        let b = TranscriptLine.bubbles(lines)
        XCTAssertEqual(b.map(\.text), ["hi there", "hello", "plain"])
        XCTAssertEqual(b.map(\.speaker), ["Me", "Them", nil])
    }
}

@MainActor
final class NotesStoreTests: XCTestCase {
    func testDatesAndGrouping() {
        XCTAssertNotNil(NoteDates.parse("2026-12-17T22:01:58-05:00"))
        XCTAssertNotNil(NoteDates.parse("2026-12-17T22:23:27.319-05:00"))
        let now = Date()
        let iso = ISO8601DateFormatter()
        func item(_ id: String, _ d: Date) -> NoteSummary {
            NoteSummary(id: id, title: id, status: "done", started_at: iso.string(from: d), duration: 60, device: "Mac")
        }
        let days = NotesStore.group([item("old", now.addingTimeInterval(-86400 * 40)),
                                     item("a", now.addingTimeInterval(-60)),
                                     item("b", now.addingTimeInterval(-120))], now: now)
        XCTAssertEqual(days.first?.label, "Today")
        XCTAssertEqual(days.first?.items.map(\.id), ["a", "b"])
        XCTAssertEqual(days.count, 2)
        XCTAssertEqual(NoteDates.length(30), "1 min")
        XCTAssertEqual(NoteDates.length(3 * 60 + 20), "3 min")
        XCTAssertEqual(NoteDates.length(95 * 60), "1 hr 35 min")
    }
}
