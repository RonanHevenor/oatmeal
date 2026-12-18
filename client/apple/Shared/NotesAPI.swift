import Foundation

struct Folder: Codable, Identifiable, Hashable { var id: String; var name: String; var count: Int? }

struct TemplateSection: Codable, Hashable { var heading: String; var guidance: String }
struct NoteTemplate: Codable, Identifiable, Hashable {
    var id: String; var name: String; var builtin: Bool; var sections: [TemplateSection]
}

struct Recipe: Codable, Identifiable, Hashable {
    var id: String; var label: String; var prompt: String; var builtin: Bool

    static let builtins: [Recipe] = Recipes.all.enumerated().map {
        Recipe(id: "builtin-\($0.offset)", label: $0.element.label, prompt: $0.element.prompt, builtin: true)
    }
    static let whatDidIMiss = "What did I miss? Summarize the last few minutes in 3 bullets."
}

struct SearchHit: Codable, Identifiable, Hashable {
    var id: String; var title: String?; var started_at: String; var status: String
    var folder: String?; var match: String; var snippet: String
}

struct ChatSummary: Codable, Identifiable, Hashable {
    var id: String; var title: String; var note_id: String?; var note_title: String?; var updated_at: String; var preview: String?
}

struct ChatDetail: Codable, Hashable {
    struct Turn: Codable, Hashable { var role: String; var content: String; var at: String? }
    var id: String; var title: String; var note_id: String?; var turns: [Turn]
}

struct LiveLine: Codable, Identifiable, Hashable { var i: Int; var t: Double; var speaker: String?; var text: String; var id: Int { i } }
struct LiveState: Codable { var lines: [LiveLine]; var next: Int; var pending: Int }

struct ServerHealth: Codable, Equatable {
    struct Tailnet: Codable, Equatable { var name: String?; var host: String?; var ip: String? }
    var status: String; var version: String?; var backend: String?; var llm_model: String?; var whisper_model: String?
    var tailnet: Tailnet? = nil; var port: Int? = nil
    init(status: String) { self.status = status }
}

/// Everything beyond plain notes: folders, templates, recipes, search, chats, live transcript.
@MainActor
extension NotesStore {
    private func decode<T: Decodable>(_ r: (Data, Int)?, ok: Int = 200, as: T.Type) -> T? {
        guard let (data, code) = r, code == ok else { return nil }
        return try? JSONDecoder().decode(T.self, from: data)
    }

    // folders
    func loadFolders() async { if let f = await get("folders", as: [Folder].self) { folders = f } }
    func createFolder(_ name: String) async -> Folder? {
        let r = await send("POST", "folders", json: ["name": name])
        var f = decode(r, ok: 201, as: Folder.self) ?? decode(r, ok: 200, as: Folder.self)
        await loadFolders()
        if f == nil { f = folders.first { $0.name == name } }
        return f
    }
    func renameFolder(_ id: String, to name: String) async { _ = await send("PATCH", "folders/\(id)", json: ["name": name]); await loadFolders() }
    func deleteFolder(_ id: String) async { _ = await send("DELETE", "folders/\(id)"); await loadFolders(); await refresh() }
    func move(_ noteID: String, to folder: String?) async {
        _ = await send("PATCH", "recordings/\(noteID)", json: ["folder": folder as Any? ?? NSNull()])
        if let i = items.firstIndex(where: { $0.id == noteID }) { items[i].folder = folder }
        details[noteID]?.folder = folder
        await loadFolders()
    }

    // templates
    func loadTemplates() async { if let t = await get("templates", as: [NoteTemplate].self) { templates = t } }
    func saveTemplate(_ t: NoteTemplate, isNew: Bool) async {
        let body: [String: Any] = ["name": t.name, "sections": t.sections.map { ["heading": $0.heading, "guidance": $0.guidance] }]
        _ = await send(isNew ? "POST" : "PUT", isNew ? "templates" : "templates/\(t.id)", json: body)
        await loadTemplates()
    }
    func deleteTemplate(_ id: String) async { _ = await send("DELETE", "templates/\(id)"); await loadTemplates() }
    func setTemplate(_ noteID: String, to template: String) async {
        _ = await send("PATCH", "recordings/\(noteID)", json: ["template": template])
        details[noteID]?.template = template
        await regenerate(noteID)
    }

    // recipes
    func loadRecipes() async { if let r = await get("recipes", as: [Recipe].self) { recipes = r } }
    func saveRecipe(_ r: Recipe, isNew: Bool) async {
        _ = await send(isNew ? "POST" : "PUT", isNew ? "recipes" : "recipes/\(r.id)", json: ["label": r.label, "prompt": r.prompt])
        await loadRecipes()
    }
    func deleteRecipe(_ id: String) async { _ = await send("DELETE", "recipes/\(id)"); await loadRecipes() }

    // search
    func search(_ q: String) async -> [SearchHit]? {
        var allowed = CharacterSet.urlQueryAllowed
        allowed.remove(charactersIn: "&+=?#")
        let enc = q.addingPercentEncoding(withAllowedCharacters: allowed) ?? q
        return await get("search?q=\(enc)&limit=30", as: [SearchHit].self)
    }

    // chats
    func chats(noteID: String? = nil) async -> [ChatSummary]? {
        await get(noteID.map { "chats?note_id=\($0)" } ?? "chats", as: [ChatSummary].self)
    }
    func chat(_ id: String) async -> ChatDetail? { await get("chats/\(id)", as: ChatDetail.self) }
    func deleteChat(_ id: String) async { _ = await send("DELETE", "chats/\(id)") }

    // notes editing
    func saveNotes(_ noteID: String, markdown: String) async {
        details[noteID]?.notes = markdown
        save(details[noteID], as: "\(noteID).json")
        _ = await send("PATCH", "recordings/\(noteID)", json: ["notes": markdown])
    }

    // live
    func live(_ id: String, since: Int) async -> LiveState? { await get("live/\(id)?since=\(since)", as: LiveState.self) }
}
