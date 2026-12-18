import SwiftUI

// MARK: - Connection

struct ConnectionChip: View {
    @ObservedObject var model: AppModel
    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(color).frame(width: 7, height: 7)
            Text(ServerSettings.host).lineLimit(1)
        }
        .font(.system(size: 12, weight: .medium)).foregroundStyle(NotesTheme.ink2)
        .padding(.horizontal, 10).frame(height: 28)
        .background(Capsule().fill(NotesTheme.soft))
        .contentShape(Capsule())
    }

    private var color: Color {
        if model.lastPing == nil { return NotesTheme.ink4 }
        return model.reachable ? Color(hex: 0x2FA84F) : Color(hex: 0xE5484D)
    }
}

struct ConnectionView: View {
    @ObservedObject var model: AppModel

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { tl in
            VStack(alignment: .leading, spacing: 0) {
                row("Server", ServerSettings.server?.absoluteString ?? "Not set")
                row("Status", model.lastPing == nil ? "Checking" : (model.reachable ? "Connected" : "Not connected"))
                row("Last checked", model.lastPing.map { ago($0, now: tl.date) } ?? "Never")
                row("Latency", model.latency.map { "\(Int($0 * 1000)) ms" } ?? "—")
                row("Notes model", model.health?.llm_model ?? "—")
                row("Transcription", model.health?.backend.map { "\($0)" } ?? "—")
                Button { Task { await model.ping() } } label: {
                    Text(model.checking ? "Checking…" : "Check now").frame(maxWidth: .infinity)
                }
                .buttonStyle(PrimaryButtonStyle())
                .padding(.top, 18)
            }
        }
    }

    private func row(_ k: String, _ v: String) -> some View {
        HStack {
            Text(k).foregroundStyle(NotesTheme.ink3)
            Spacer()
            Text(v).foregroundStyle(NotesTheme.ink).lineLimit(1).truncationMode(.middle)
        }
        .font(.system(size: 15))
        .padding(.vertical, 10)
        .overlay(alignment: .bottom) { Rectangle().fill(NotesTheme.hairline).frame(height: 0.5) }
    }

    private func ago(_ d: Date, now: Date) -> String {
        let s = Int(now.timeIntervalSince(d))
        return s < 5 ? "Just now" : s < 60 ? "\(s) s ago" : "\(s / 60) min ago"
    }
}

/// In-app settings: server, token, transcript language, connection.
struct SettingsSheet: View {
    @ObservedObject var model: AppModel
    @AppStorage(ServerSettings.tokenKey) private var token = ""
    @AppStorage(ServerSettings.languageKey) private var language = "auto"
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                SheetHeader(title: "Settings") { dismiss() }
                label("Server")
                ServerChooser(model: model)
                label("Token")
                field { SecureField("Optional", text: $token).textFieldStyle(.plain).foregroundStyle(NotesTheme.ink) }
                label("Transcript language")
                Menu {
                    Picker("Transcript language", selection: $language) {
                        ForEach(ServerSettings.languages, id: \.code) { Text($0.name).tag($0.code) }
                    }
                } label: {
                    field {
                        HStack {
                            Text(ServerSettings.languages.first { $0.code == language }?.name ?? "Auto").foregroundStyle(NotesTheme.ink)
                            Spacer()
                            Image(systemName: "chevron.up.chevron.down").font(.system(size: 12)).foregroundStyle(NotesTheme.ink3)
                        }
                    }
                }
                .buttonStyle(.plain)
                label("Connection")
                ConnectionView(model: model)
            }
            .padding(20)
        }
        .background(NotesTheme.surface)
        .onChange(of: token) { _, _ in Task { await model.ping() } }
    }

    private func label(_ s: String) -> some View {
        Text(s).font(.system(size: 13, weight: .medium)).foregroundStyle(NotesTheme.ink3).padding(.top, 20).padding(.bottom, 8)
    }

    private func field<C: View>(@ViewBuilder _ c: () -> C) -> some View {
        c().font(.system(size: 15))
            .padding(.horizontal, 14).frame(height: 44)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(NotesTheme.raised))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
    }
}

struct SheetHeader: View {
    let title: String
    var trailing: AnyView? = nil
    let close: () -> Void
    var body: some View {
        HStack {
            Text(title).font(NotesTheme.display(26)).foregroundStyle(NotesTheme.ink)
            Spacer()
            if let trailing { trailing }
            Button(action: close) { RoundIcon(systemName: "xmark") }.buttonStyle(.plain)
        }
        .padding(.top, 4)
    }
}

// MARK: - Chats

struct ChatsView: View {
    @ObservedObject var store: NotesStore
    @Environment(\.dismiss) private var dismiss
    @State private var chats: [ChatSummary] = []
    @State private var open: ChatTarget?
    @State private var loaded = false

    struct ChatTarget: Identifiable { let id = UUID(); let chatID: String?; let noteID: String?; let title: String }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 8) {
                SheetHeader(title: "Chat") { dismiss() }.padding(.bottom, 12)
                Button { open = ChatTarget(chatID: nil, noteID: nil, title: "All notes") } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "sparkle").foregroundStyle(NotesTheme.accent)
                        Text("New chat").foregroundStyle(NotesTheme.ink)
                        Spacer()
                    }
                    .font(.system(size: 15, weight: .semibold))
                }
                .buttonStyle(CardStyle(sidebar: false, selected: false))
                if !chats.isEmpty {
                    Text("Recent").font(.system(size: 13, weight: .medium)).foregroundStyle(NotesTheme.ink3).padding(.top, 16)
                }
                ForEach(chats) { c in
                    Button { open = ChatTarget(chatID: c.id, noteID: c.note_id, title: c.note_title ?? "All notes") } label: {
                        VStack(alignment: .leading, spacing: 3) {
                            Text(c.title).font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink).lineLimit(1)
                            Text([c.note_title ?? "All notes", c.preview].compactMap { $0 }.joined(separator: " · "))
                                .font(.system(size: 13)).foregroundStyle(NotesTheme.ink3).lineLimit(1)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .buttonStyle(CardStyle(sidebar: false, selected: false))
                    .contextMenu {
                        Button(role: .destructive) { Task { await store.deleteChat(c.id); await reload() } } label: { Label("Delete", systemImage: "trash") }
                    }
                }
            }
            .padding(20)
            .frame(maxWidth: 680)
            .frame(maxWidth: .infinity)
        }
        .background(NotesTheme.surface)
        #if os(macOS)
        .frame(minWidth: 520, minHeight: 560)
        #endif
        .task { await reload() }
        .sheet(item: $open, onDismiss: { Task { await reload() } }) { t in
            AskView(store: store, scope: t.noteID.map { .note($0) } ?? .all, title: t.title, seed: nil, chatID: t.chatID)
        }
    }

    private func reload() async { if let c = await store.chats() { chats = c } }
}

// MARK: - Templates

struct TemplatesView: View {
    @ObservedObject var store: NotesStore
    @Environment(\.dismiss) private var dismiss
    @State private var editing: NoteTemplate?
    @State private var isNew = false

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 8) {
                SheetHeader(title: "Templates") { dismiss() }.padding(.bottom, 12)
                Button {
                    isNew = true
                    editing = NoteTemplate(id: "", name: "", builtin: false, sections: [TemplateSection(heading: "", guidance: "")])
                } label: {
                    Label("New template", systemImage: "plus").font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .buttonStyle(CardStyle(sidebar: false, selected: false))
                ForEach(store.templates) { t in
                    Button { isNew = false; editing = t } label: {
                        VStack(alignment: .leading, spacing: 3) {
                            Text(t.name).font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink)
                            Text(t.sections.map(\.heading).joined(separator: " · ")).font(.system(size: 13)).foregroundStyle(NotesTheme.ink3).lineLimit(1)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .buttonStyle(CardStyle(sidebar: false, selected: false))
                }
            }
            .padding(20)
            .frame(maxWidth: 680).frame(maxWidth: .infinity)
        }
        .background(NotesTheme.surface)
        #if os(macOS)
        .frame(minWidth: 520, minHeight: 560)
        #endif
        .task { await store.loadTemplates() }
        .sheet(item: $editing) { t in TemplateEditor(store: store, template: t, isNew: isNew) }
    }
}

struct TemplateEditor: View {
    @ObservedObject var store: NotesStore
    @State var template: NoteTemplate
    let isNew: Bool
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                SheetHeader(title: isNew ? "New template" : template.name) { dismiss() }
                if template.builtin {
                    ForEach(template.sections, id: \.heading) { s in
                        VStack(alignment: .leading, spacing: 3) {
                            Text(s.heading).font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink)
                            Text(s.guidance).font(.system(size: 14)).foregroundStyle(NotesTheme.ink3)
                        }
                    }
                } else {
                    TextField("Name", text: $template.name).textFieldStyle(.plain).font(.system(size: 17, weight: .semibold))
                        .padding(12).background(RoundedRectangle(cornerRadius: 12).fill(NotesTheme.raised))
                    ForEach(template.sections.indices, id: \.self) { i in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                TextField("Section heading", text: $template.sections[i].heading).textFieldStyle(.plain)
                                    .font(.system(size: 15, weight: .semibold))
                                Button { template.sections.remove(at: i) } label: { Image(systemName: "minus.circle").foregroundStyle(NotesTheme.ink3) }
                                    .buttonStyle(.plain)
                            }
                            TextField("What goes here", text: $template.sections[i].guidance, axis: .vertical).textFieldStyle(.plain)
                                .font(.system(size: 14)).foregroundStyle(NotesTheme.ink2)
                        }
                        .padding(12).background(RoundedRectangle(cornerRadius: 12).fill(NotesTheme.raised))
                    }
                    Button { template.sections.append(TemplateSection(heading: "", guidance: "")) } label: {
                        Label("Add section", systemImage: "plus").font(.system(size: 15, weight: .medium)).foregroundStyle(NotesTheme.ink2)
                    }
                    .buttonStyle(.plain)
                    HStack {
                        if !isNew {
                            Button("Delete", role: .destructive) { Task { await store.deleteTemplate(template.id); dismiss() } }
                                .foregroundStyle(Color(hex: 0xE5484D)).buttonStyle(.plain)
                        }
                        Spacer()
                        Button("Save") {
                            template.sections = template.sections.filter { !$0.heading.trimmingCharacters(in: .whitespaces).isEmpty }
                            Task { await store.saveTemplate(template, isNew: isNew); dismiss() }
                        }
                        .buttonStyle(PrimaryButtonStyle())
                        .disabled(template.name.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                    .padding(.top, 8)
                }
            }
            .padding(20)
        }
        .background(NotesTheme.surface)
        #if os(macOS)
        .frame(minWidth: 480, minHeight: 520)
        #endif
    }
}

/// "Auto ▾" chip: pick the template that shapes a note.
struct TemplateChip: View {
    @ObservedObject var store: NotesStore
    let current: String
    var resolved: String? = nil
    let choose: (String) -> Void
    @State private var managing = false

    var body: some View {
        Menu {
            Button { choose("auto") } label: { Label("Auto", systemImage: current == "auto" ? "checkmark" : "sparkle") }
            Divider()
            ForEach(store.templates) { t in
                Button { choose(t.id) } label: {
                    if current == t.id { Label(t.name, systemImage: "checkmark") } else { Text(t.name) }
                }
            }
            Divider()
            Button { managing = true } label: { Label("Edit templates…", systemImage: "slider.horizontal.3") }
        } label: {
            HStack(spacing: 4) {
                Image(systemName: "rectangle.3.group").font(.system(size: 11, weight: .medium))
                Text(label)
                Image(systemName: "chevron.down").font(.system(size: 9, weight: .bold))
            }
            .font(.system(size: 13)).foregroundStyle(NotesTheme.ink2)
            .padding(.vertical, 6).padding(.horizontal, 10)
            .background(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
        }
        .menuStyle(.button).buttonStyle(.plain).menuIndicator(.hidden).fixedSize()
        .sheet(isPresented: $managing) { TemplatesView(store: store) }
    }

    private var label: String {
        func name(_ id: String) -> String? { store.templates.first { $0.id == id }?.name }
        if current == "auto" { return resolved.flatMap(name).map { "Auto · \($0)" } ?? "Auto" }
        return name(current) ?? "Auto"
    }
}

// MARK: - Recipes

struct RecipeEditor: View {
    @ObservedObject var store: NotesStore
    @State var recipe: Recipe
    let isNew: Bool
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            SheetHeader(title: isNew ? "New recipe" : "Edit recipe") { dismiss() }
            TextField("Name", text: $recipe.label).textFieldStyle(.plain).font(.system(size: 17, weight: .semibold))
                .padding(12).background(RoundedRectangle(cornerRadius: 12).fill(NotesTheme.raised))
            TextField("Prompt", text: $recipe.prompt, axis: .vertical).textFieldStyle(.plain).font(.system(size: 15)).lineLimit(4...10)
                .padding(12).background(RoundedRectangle(cornerRadius: 12).fill(NotesTheme.raised))
            HStack {
                if !isNew {
                    Button("Delete", role: .destructive) { Task { await store.deleteRecipe(recipe.id); dismiss() } }
                        .foregroundStyle(Color(hex: 0xE5484D)).buttonStyle(.plain)
                }
                Spacer()
                Button("Save") { Task { await store.saveRecipe(recipe, isNew: isNew); dismiss() } }
                    .buttonStyle(PrimaryButtonStyle())
                    .disabled(recipe.label.trimmingCharacters(in: .whitespaces).isEmpty || recipe.prompt.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            Spacer()
        }
        .padding(20)
        .background(NotesTheme.surface)
        #if os(macOS)
        .frame(minWidth: 460, minHeight: 360)
        #endif
        .presentationDetents([.medium, .large])
    }
}

/// Automatic (found on its own) or a server you added; every server you've used stays in Recent.
struct ServerChooser: View {
    @ObservedObject var model: AppModel
    @ObservedObject private var discovery = ServerDiscovery.shared
    @AppStorage(ServerSettings.serverKey) private var custom = ""
    @AppStorage(ServerSettings.discoveredKey) private var discovered = ""
    @State private var recents: [String] = ServerSettings.recents
    @State private var draft = ""
    @State private var adding = false
    @State private var testing = false
    @State private var failed = false
    @FocusState private var focused: Bool

    private var isAuto: Bool { custom.trimmingCharacters(in: .whitespaces).isEmpty }

    var body: some View {
        VStack(spacing: 0) {
            option(selected: isAuto) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Automatic").font(.system(size: 15, weight: .medium)).foregroundStyle(NotesTheme.ink)
                    Text(discovery.searching ? "Searching…" : (discovered.isEmpty ? "Not found yet" : discovered))
                        .font(.system(size: 13)).foregroundStyle(NotesTheme.ink3).lineLimit(1).truncationMode(.middle)
                }
            } action: {
                custom = ""
                Task { await discovery.discover(); await model.ping() }
            }
            ForEach(recents, id: \.self) { url in
                divider
                option(selected: !isAuto && custom == url) {
                    Text(url).font(.system(size: 15)).foregroundStyle(NotesTheme.ink).lineLimit(1).truncationMode(.middle)
                } action: {
                    custom = url
                    Task { await model.ping() }
                }
                .contextMenu {
                    Button(role: .destructive) {
                        ServerSettings.forget(url); recents = ServerSettings.recents
                        if custom == url { custom = "" }
                    } label: { Label("Remove", systemImage: "trash") }
                }
            }
            divider
            if adding {
                HStack(spacing: 8) {
                    TextField("http://my-mac:8765", text: $draft)
                        .textFieldStyle(.plain).font(.system(size: 15)).foregroundStyle(NotesTheme.ink)
                        .autocorrectionDisabled()
                        #if os(iOS)
                        .textInputAutocapitalization(.never).keyboardType(.URL)
                        #endif
                        .focused($focused)
                        .onSubmit(save)
                    Button(action: save) {
                        Text(testing ? "Checking…" : "Save").font(.system(size: 13, weight: .semibold)).foregroundStyle(.white)
                            .padding(.horizontal, 14).frame(height: 32).background(Capsule().fill(NotesTheme.black))
                    }
                    .buttonStyle(.plain).disabled(testing || draft.trimmingCharacters(in: .whitespaces).isEmpty)
                }
                .padding(.horizontal, 14).frame(height: 52)
                if failed {
                    Text("No Oatmeal server answered there. Saved anyway.")
                        .font(.system(size: 13)).foregroundStyle(Color(hex: 0xE5484D))
                        .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 14).padding(.bottom, 10)
                }
            } else {
                Button { adding = true; draft = ""; failed = false; focused = true } label: {
                    Label("Add server", systemImage: "plus").font(.system(size: 15, weight: .medium)).foregroundStyle(NotesTheme.ink2)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 14).frame(height: 48).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(NotesTheme.raised))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
        .onAppear {
            if !isAuto { ServerSettings.remember(custom) }
            recents = ServerSettings.recents
        }
    }

    private var divider: some View { Rectangle().fill(NotesTheme.hairline).frame(height: 0.5).padding(.leading, 44) }

    private func option<L: View>(selected: Bool, @ViewBuilder label: () -> L, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 12) {
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 18)).foregroundStyle(selected ? NotesTheme.accent : NotesTheme.ink4)
                label()
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 14).frame(minHeight: 52).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func save() {
        var raw = draft.trimmingCharacters(in: .whitespaces)
        guard !raw.isEmpty else { return }
        if !raw.contains("://") { raw = "http://" + raw }
        if URL(string: raw)?.port == nil, raw.filter({ $0 == ":" }).count < 2 { raw += ":\(ServerDiscovery.port)" }
        testing = true
        failed = false
        Task {
            let ok = await URL(string: raw).asyncMap { await ServerDiscovery.health(at: $0) } != nil
            testing = false
            failed = !ok
            ServerSettings.remember(raw)
            recents = ServerSettings.recents
            custom = raw
            if ok { adding = false }
            await model.ping()
        }
    }
}

extension Optional {
    func asyncMap<T>(_ f: (Wrapped) async -> T?) async -> T? {
        guard let v = self else { return nil }
        return await f(v)
    }
}
