import XCTest
@testable import Oatmeal

final class FormattingTests: XCTestCase {
    func testElapsed() {
        XCTAssertEqual(formatElapsed(0), "00:00")
        XCTAssertEqual(formatElapsed(65.9), "01:05")
        XCTAssertEqual(formatElapsed(3599), "59:59")
        XCTAssertEqual(formatElapsed(3600 + 62), "1:01:02")
    }

    func testLevelIsMonotonicAndBounded() {
        var last: Float = -1
        for db in stride(from: Float(-160), through: 0, by: 5) {
            let l = normalizedLevel(db: db)
            XCTAssert(l >= last && (0...1).contains(l))
            last = l
        }
        XCTAssertEqual(normalizedLevel(db: 0), 1)
    }
}

@MainActor
final class UploadQueueTests: XCTestCase {
    var root: URL!

    override func setUp() async throws {
        root = FileManager.default.temporaryDirectory.appendingPathComponent("oatmeal-tests-\(UUID().uuidString)")
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: root) }

    func testPersistsAndPrunes() throws {
        let q = UploadQueue(root: root)
        _ = try q.makeFolder(id: "a")
        _ = try q.makeFolder(id: "b")
        try q.save(RecordingMeta(id: "a", startedAt: Date(timeIntervalSince1970: 1), duration: 3, device: "Mac"))
        try q.save(RecordingMeta(id: "b", startedAt: Date(timeIntervalSince1970: 2), duration: 3, device: "Mac",
                                 uploadedAt: Date(timeIntervalSince1970: 10)))
        let reopened = UploadQueue(root: root)
        XCTAssertEqual(reopened.all().map(\.id), ["a", "b"])
        XCTAssertEqual(reopened.pending.map(\.id), ["a"])
        reopened.prune(now: Date(timeIntervalSince1970: 10 + UploadQueue.keepAfterUpload + 1))
        XCTAssertEqual(reopened.all().map(\.id), ["a"])
    }

    func testMultipartRequest() throws {
        let q = UploadQueue(root: root)
        let dir = try q.makeFolder(id: "x")
        try Data("MICDATA".utf8).write(to: dir.appendingPathComponent("mic.m4a"))
        let m = RecordingMeta(id: "x", startedAt: Date(timeIntervalSince1970: 0), duration: 12.5, device: "iPhone")
        try q.save(m)
        let (req, bodyURL) = try q.request(for: m, server: URL(string: "http://fractal:8765")!, token: "secret")
        defer { try? FileManager.default.removeItem(at: bodyURL) }
        XCTAssertEqual(req.url?.absoluteString, "http://fractal:8765/recordings")
        XCTAssertEqual(req.value(forHTTPHeaderField: "Authorization"), "Bearer secret")
        let body = try String(contentsOf: bodyURL, encoding: .utf8)
        XCTAssert(body.contains("name=\"id\"\r\n\r\nx\r\n"))
        XCTAssert(body.contains("name=\"duration\"\r\n\r\n12.50\r\n"))
        XCTAssert(body.contains("name=\"mic\"; filename=\"mic.m4a\""))
        XCTAssert(body.contains("MICDATA"))
        XCTAssertFalse(body.contains("name=\"system\""))
        let boundary = req.value(forHTTPHeaderField: "Content-Type")!.components(separatedBy: "boundary=")[1]
        XCTAssert(body.hasSuffix("--\(boundary)--\r\n"))
    }

    func testNoteFieldsAreUploaded() throws {
        let q = UploadQueue(root: root)
        let dir = try q.makeFolder(id: "n")
        try Data("MIC".utf8).write(to: dir.appendingPathComponent("mic.m4a"))
        let m = RecordingMeta(id: "n", startedAt: Date(timeIntervalSince1970: 0), duration: 60, device: "iPhone",
                              title: "1:1 Sam <> Jack", attendees: ["Sam", "Jack"], userNotes: "- launch on track")
        try q.save(m)
        let (_, bodyURL) = try q.request(for: m, server: URL(string: "http://fractal:8765")!, token: "")
        defer { try? FileManager.default.removeItem(at: bodyURL) }
        let body = try String(contentsOf: bodyURL, encoding: .utf8)
        XCTAssert(body.contains("name=\"title\"\r\n\r\n1:1 Sam <> Jack\r\n"))
        XCTAssert(body.contains("name=\"attendees\"\r\n\r\nSam, Jack\r\n"))
        XCTAssert(body.contains("name=\"user_notes\"\r\n\r\n- launch on track\r\n"))
        XCTAssertEqual(UploadQueue(root: root).all().first?.attendees, ["Sam", "Jack"])
    }

    func testOldMetaStillDecodes() throws {
        let q = UploadQueue(root: root)
        let dir = try q.makeFolder(id: "old")
        try Data(#"{"id":"old","startedAt":"2026-01-01T00:00:00Z","duration":5,"device":"Mac"}"#.utf8)
            .write(to: dir.appendingPathComponent("meta.json"))
        XCTAssertEqual(q.all().first?.id, "old")
        XCTAssertNil(q.all().first?.title)
    }
}
