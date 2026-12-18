import Foundation

struct NoteSummary: Codable, Identifiable, Hashable {
    var id: String
    var title: String?
    var status: String
    var started_at: String
    var duration: Double
    var device: String
    var attendees: [String]? = nil
    var user_notes: String? = nil
    var folder: String? = nil
    var template: String? = nil
    var template_used: String? = nil

    var startedAt: Date { NoteDates.parse(started_at) ?? .distantPast }
    var isFinished: Bool { status == "done" || status == "error" }
}

struct NoteDetail: Codable, Hashable {
    var id: String
    var title: String?
    var status: String
    var error: String?
    var started_at: String
    var duration: Double
    var device: String
    var transcript: String?
    var notes: String?
    var attendees: [String]? = nil
    var user_notes: String? = nil
    var ai_notes: String? = nil
    var folder: String? = nil
    var template: String? = nil
    var template_used: String? = nil
    var language: String? = nil
}

struct ChatTurn: Codable, Hashable, Identifiable {
    var id = UUID()
    var role: String   // "user" | "assistant"
    var content: String
    private enum CodingKeys: String, CodingKey { case role, content }
}

/// One-tap prompts for Ask. The server and web client use the same texts.
enum Recipes {
    static let all: [(label: String, prompt: String)] = [
        ("Write follow-up email", "Write a short follow-up email to the attendees recapping decisions and next steps."),
        ("TL;DR", "Give me a TL;DR of this meeting in 3 bullets."),
        ("Action items", "List every action item with its owner."),
        ("Blind spots", "What risks, open questions or blind spots came up or were missed?"),
        ("Make notes longer", "Rewrite the notes in more detail, keeping the same structure."),
    ]
}

enum NoteDates {
    private static let plain: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter(); f.formatOptions = [.withInternetDateTime]; return f
    }()
    private static let fractional: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter(); f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]; return f
    }()

    static func parse(_ s: String) -> Date? { plain.date(from: s) ?? fractional.date(from: s) }

    /// "Today", "Yesterday", "Monday", or "Mon, Dec 8" / "Dec 8, 2025" further back.
    static func dayLabel(_ d: Date, now: Date = Date(), calendar: Calendar = .current) -> String {
        if calendar.isDateInToday(d) { return "Today" }
        if calendar.isDateInYesterday(d) { return "Yesterday" }
        let days = calendar.dateComponents([.day], from: calendar.startOfDay(for: d), to: calendar.startOfDay(for: now)).day ?? 99
        let f = DateFormatter()
        f.calendar = calendar
        if days < 7 { f.setLocalizedDateFormatFromTemplate("EEEE") }
        else if calendar.component(.year, from: d) == calendar.component(.year, from: now) { f.setLocalizedDateFormatFromTemplate("EEE MMM d") }
        else { f.setLocalizedDateFormatFromTemplate("MMM d yyyy") }
        return f.string(from: d)
    }

    static func time(_ d: Date) -> String { d.formatted(date: .omitted, time: .shortened) }

    static func length(_ seconds: Double) -> String {
        let m = Int(seconds / 60)
        return m < 1 ? "1 min" : m < 60 ? "\(m) min" : "\(m / 60) hr \(m % 60) min"
    }
}

/// Server notes, cached on disk so they read offline. Refreshes quickly while anything is still processing.
@MainActor
final class NotesStore: ObservableObject {
    @Published var items: [NoteSummary] = []
    @Published var details: [String: NoteDetail] = [:]
    @Published private(set) var reachable = true
    @Published var folders: [Folder] = []
    @Published var templates: [NoteTemplate] = []
    @Published var recipes: [Recipe] = Recipe.builtins

    private let cacheDir: URL
    private var polling: Task<Void, Never>?

    init(cacheDir: URL? = nil) {
        self.cacheDir = cacheDir ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Oatmeal/notes", isDirectory: true)
        try? FileManager.default.createDirectory(at: self.cacheDir, withIntermediateDirectories: true)
        loadCache()
    }

    // MARK: grouping

    struct Day: Identifiable { var id: String { label }; let label: String; let items: [NoteSummary] }

    static func group(_ items: [NoteSummary], now: Date = Date()) -> [Day] {
        var order: [String] = []
        var buckets: [String: [NoteSummary]] = [:]
        for n in items.sorted(by: { $0.startedAt > $1.startedAt }) {
            let label = NoteDates.dayLabel(n.startedAt, now: now)
            if buckets[label] == nil { order.append(label) }
            buckets[label, default: []].append(n)
        }
        return order.map { Day(label: $0, items: buckets[$0]!) }
    }

    // MARK: network

    func request(_ path: String) -> URLRequest? {
        guard let server = ServerSettings.server else { return nil }
        let base = server.absoluteString.hasSuffix("/") ? String(server.absoluteString.dropLast()) : server.absoluteString
        guard let url = URL(string: base + "/" + path) else { return nil }
        var req = URLRequest(url: url)
        req.timeoutInterval = 10
        if !ServerSettings.token.isEmpty { req.setValue("Bearer \(ServerSettings.token)", forHTTPHeaderField: "Authorization") }
        return req
    }

    func get<T: Decodable>(_ path: String, as: T.Type) async -> T? {
        guard let req = request(path),
              let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return try? JSONDecoder().decode(T.self, from: data)
    }

    func send(_ method: String, _ path: String, json: [String: Any]? = nil, timeout: TimeInterval = 10) async -> (Data, Int)? {
        guard var req = request(path) else { return nil }
        req.httpMethod = method
        req.timeoutInterval = timeout
        if let json {
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try? JSONSerialization.data(withJSONObject: json)
        }
        guard let (data, resp) = try? await URLSession.shared.data(for: req), let http = resp as? HTTPURLResponse else { return nil }
        return (data, http.statusCode)
    }

    func rename(_ id: String, to title: String) async {
        let t = title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        details[id]?.title = t
        if let i = items.firstIndex(where: { $0.id == id }) { items[i].title = t }
        if let (data, code) = await send("PATCH", "recordings/\(id)", json: ["title": t]), code == 200,
           let d = try? JSONDecoder().decode(NoteDetail.self, from: data) {
            details[id] = d
            save(d, as: "\(id).json")
        }
    }

    /// Moves the note to the server's trash. Returns false if the server couldn't be reached.
    func delete(_ id: String) async -> Bool {
        guard let (_, code) = await send("DELETE", "recordings/\(id)"), code == 204 || code == 404 else { return false }
        items.removeAll { $0.id == id }
        details[id] = nil
        save(items, as: "index.json")
        try? FileManager.default.removeItem(at: cacheDir.appendingPathComponent("\(id).json"))
        return true
    }

    func regenerate(_ id: String) async {
        guard let (_, code) = await send("POST", "recordings/\(id)/regenerate"), code == 202 else { return }
        details[id]?.status = "summarizing"
        if let i = items.firstIndex(where: { $0.id == id }) { items[i].status = "summarizing" }
        startPolling()
    }

    enum AskScope: Equatable { case all, note(String), live(String) }

    /// Asks within a chat (created on first question). Returns the answer and the chat id, or nil if the server couldn't answer.
    func ask(_ question: String, scope: AskScope, chatID: String?, history: [ChatTurn],
             userNotes: String? = nil, title: String? = nil) async -> (answer: String, chatID: String?)? {
        var body: [String: Any] = ["question": question,
                                   "history": history.map { ["role": $0.role, "content": $0.content] }]
        if let chatID { body["chat_id"] = chatID }
        let path: String
        switch scope {
        case .all: path = "ask"
        case .note(let id): path = "recordings/\(id)/ask"
        case .live(let id):
            path = "live/\(id)/ask"
            if let userNotes { body["user_notes"] = userNotes }
            if let title { body["title"] = title }
        }
        guard let (data, code) = await send("POST", path, json: body, timeout: 300), code == 200,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let answer = obj["answer"] as? String else { return nil }
        return (answer, obj["chat_id"] as? String)
    }

    func refresh() async {
        if folders.isEmpty || templates.isEmpty {
            await loadFolders(); await loadTemplates(); await loadRecipes()
        }
        guard let list = await get("recordings", as: [NoteSummary].self) else { reachable = false; return }
        reachable = true
        if list != items {
            items = list
            save(list, as: "index.json")
        }
        // Keep finished notes fresh only when they change status; fetch anything new or still in flight.
        for n in list where details[n.id] == nil || details[n.id]?.status != n.status {
            await load(n.id)
        }
    }

    func load(_ id: String) async {
        guard let d = await get("recordings/\(id)", as: NoteDetail.self) else { return }
        details[id] = d
        save(d, as: "\(id).json")
    }

    /// Refresh now, then every 6 s while something is processing, else every 60 s, until stopped.
    func startPolling() {
        guard polling == nil else { return }
        polling = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                await self.refresh()
                let busy = self.items.contains { !$0.isFinished }
                try? await Task.sleep(for: .seconds(busy ? 6 : 60))
            }
        }
    }

    func stopPolling() { polling?.cancel(); polling = nil }

    // MARK: cache

    func save<T: Encodable>(_ v: T, as name: String) {
        try? JSONEncoder().encode(v).write(to: cacheDir.appendingPathComponent(name), options: .atomic)
    }

    private func loadCache() {
        let d = JSONDecoder()
        if let data = try? Data(contentsOf: cacheDir.appendingPathComponent("index.json")),
           let list = try? d.decode([NoteSummary].self, from: data) {
            items = list
            for n in list {
                if let data = try? Data(contentsOf: cacheDir.appendingPathComponent("\(n.id).json")),
                   let detail = try? d.decode(NoteDetail.self, from: data) {
                    details[n.id] = detail
                }
            }
        }
    }
}
