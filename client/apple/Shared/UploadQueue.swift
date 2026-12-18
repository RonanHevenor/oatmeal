import Foundation

struct RecordingMeta: Codable, Equatable {
    var id: String
    var startedAt: Date
    var duration: Double
    var device: String
    var uploadedAt: Date?
    var title: String?
    var attendees: [String]?
    var userNotes: String?
    var template: String?
    var folder: String?
    var language: String?
}

enum ServerSettings {
    static let serverKey = "server_url"
    static let tokenKey = "token"
    static let languageKey = "language"

    static let languages: [(code: String, name: String)] = [
        ("auto", "Auto"), ("en", "English"), ("es", "Spanish"), ("fr", "French"), ("de", "German"), ("pt", "Portuguese"),
        ("it", "Italian"), ("nl", "Dutch"), ("ja", "Japanese"), ("zh", "Chinese"), ("ko", "Korean"), ("hi", "Hindi"),
    ]
    static var language: String { UserDefaults.standard.string(forKey: languageKey) ?? "auto" }
    static var host: String { server?.host ?? "server" }
    static let defaultServer = ""                      // empty = find the server automatically
    static let fallbackServer = "http://fractal:8765"
    static let discoveredKey = "discovered_server"

    static func register() {
        UserDefaults.standard.register(defaults: [serverKey: defaultServer, tokenKey: "", languageKey: "auto"])
    }

    /// A custom address you typed, if any; otherwise automatic.
    static var custom: URL? {
        let raw = (UserDefaults.standard.string(forKey: serverKey) ?? "").trimmingCharacters(in: .whitespaces)
        guard !raw.isEmpty else { return nil }
        return URL(string: raw.contains("://") ? raw : "http://\(raw)")
    }

    static var discovered: URL? {
        get { UserDefaults.standard.string(forKey: discoveredKey).flatMap(URL.init(string:)) }
        set { UserDefaults.standard.set(newValue?.absoluteString, forKey: discoveredKey) }
    }

    static var server: URL? { custom ?? discovered ?? URL(string: fallbackServer) }

    /// Every custom server you've used, newest first, so you can switch back.
    static let recentsKey = "recent_servers"
    static var recents: [String] { UserDefaults.standard.stringArray(forKey: recentsKey) ?? [] }
    static func remember(_ url: String) {
        let list = [url] + recents.filter { $0 != url }
        UserDefaults.standard.set(Array(list.prefix(8)), forKey: recentsKey)
    }
    static func forget(_ url: String) {
        UserDefaults.standard.set(recents.filter { $0 != url }, forKey: recentsKey)
    }

    static var token: String { UserDefaults.standard.string(forKey: tokenKey) ?? "" }
}

/// Builds a multipart/form-data body on disk so large recordings never sit in memory.
struct Multipart {
    let boundary = "oatmeal-\(UUID().uuidString)"
    var fields: [(String, String)] = []
    var files: [(name: String, url: URL)] = []

    var contentType: String { "multipart/form-data; boundary=\(boundary)" }

    func write(to url: URL) throws {
        FileManager.default.createFile(atPath: url.path, contents: nil)
        let h = try FileHandle(forWritingTo: url)
        defer { try? h.close() }
        func put(_ s: String) throws { try h.write(contentsOf: Data(s.utf8)) }
        for (k, v) in fields {
            try put("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(k)\"\r\n\r\n\(v)\r\n")
        }
        for f in files {
            try put("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(f.name)\"; filename=\"\(f.url.lastPathComponent)\"\r\nContent-Type: audio/mp4\r\n\r\n")
            let r = try FileHandle(forReadingFrom: f.url)
            while let chunk = try r.read(upToCount: 1 << 20), !chunk.isEmpty { try h.write(contentsOf: chunk) }
            try r.close()
            try put("\r\n")
        }
        try put("--\(boundary)--\r\n")
    }
}

/// Recordings waiting for the server. Each lives in its own folder with meta.json + audio.
@MainActor
final class UploadQueue {
    let root: URL
    private(set) var uploading = false
    var onChange: (() -> Void)?

    static let keepAfterUpload: TimeInterval = 7 * 24 * 3600

    init(root: URL? = nil) {
        self.root = root ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Oatmeal/recordings", isDirectory: true)
        try? FileManager.default.createDirectory(at: self.root, withIntermediateDirectories: true)
    }

    func folder(for id: String) -> URL { root.appendingPathComponent(id, isDirectory: true) }

    func makeFolder(id: String) throws -> URL {
        let f = folder(for: id)
        try FileManager.default.createDirectory(at: f, withIntermediateDirectories: true)
        return f
    }

    func save(_ m: RecordingMeta) throws {
        let e = JSONEncoder()
        e.dateEncodingStrategy = .iso8601
        try e.encode(m).write(to: folder(for: m.id).appendingPathComponent("meta.json"), options: .atomic)
        onChange?()
    }

    func discard(id: String) { try? FileManager.default.removeItem(at: folder(for: id)) }

    func all() -> [RecordingMeta] {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .iso8601
        let dirs = (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil)) ?? []
        return dirs.compactMap { dir in
            (try? Data(contentsOf: dir.appendingPathComponent("meta.json"))).flatMap { try? d.decode(RecordingMeta.self, from: $0) }
        }.sorted { $0.startedAt < $1.startedAt }
    }

    var pending: [RecordingMeta] { all().filter { $0.uploadedAt == nil } }

    func prune(now: Date = Date()) {
        for m in all() where m.uploadedAt.map({ now.timeIntervalSince($0) > Self.keepAfterUpload }) ?? false {
            discard(id: m.id)
        }
    }

    static func isoString(_ d: Date) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        f.timeZone = .current
        return f.string(from: d)
    }

    func request(for m: RecordingMeta, server: URL, token: String) throws -> (URLRequest, URL) {
        var mp = Multipart()
        mp.fields = [("id", m.id), ("started_at", Self.isoString(m.startedAt)),
                     ("duration", String(format: "%.2f", m.duration)), ("device", m.device)]
        if let t = m.title, !t.isEmpty { mp.fields.append(("title", t)) }
        if let a = m.attendees, !a.isEmpty { mp.fields.append(("attendees", a.joined(separator: ", "))) }
        if let n = m.userNotes, !n.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { mp.fields.append(("user_notes", n)) }
        if let t = m.template, !t.isEmpty { mp.fields.append(("template", t)) }
        if let f = m.folder, !f.isEmpty { mp.fields.append(("folder", f)) }
        if let l = m.language, !l.isEmpty { mp.fields.append(("language", l)) }
        let dir = folder(for: m.id)
        for name in ["mic", "system"] {
            let u = dir.appendingPathComponent("\(name).m4a")
            if let size = try? u.resourceValues(forKeys: [.fileSizeKey]).fileSize, size > 0 { mp.files.append((name, u)) }
        }
        let body = FileManager.default.temporaryDirectory.appendingPathComponent("upload-\(m.id).multipart")
        try mp.write(to: body)
        var req = URLRequest(url: server.appendingPathComponent("recordings"))
        req.httpMethod = "POST"
        req.timeoutInterval = 60  // idle timeout: a stalled upload gives up and retries later
        req.setValue(mp.contentType, forHTTPHeaderField: "Content-Type")
        if !token.isEmpty { req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        return (req, body)
    }

    /// Uploads everything pending, oldest first. Stops at the first failure and tries again later.
    func flush() async {
        guard !uploading, let server = ServerSettings.server else { return }
        uploading = true
        defer { uploading = false; onChange?() }
        for var m in pending {
            do {
                let (req, body) = try request(for: m, server: server, token: ServerSettings.token)
                defer { try? FileManager.default.removeItem(at: body) }
                let (_, resp) = try await URLSession.shared.upload(for: req, fromFile: body)
                guard let code = (resp as? HTTPURLResponse)?.statusCode, (200..<300).contains(code) else { return }
                m.uploadedAt = Date()
                try save(m)
            } catch {
                return
            }
        }
        prune()
    }
}
