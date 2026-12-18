import SwiftUI

/// Chat about one note, a meeting in progress, or all notes. Conversations are saved on the server.
struct AskView: View {
    @ObservedObject var store: NotesStore
    let scope: NotesStore.AskScope
    let title: String
    let seed: String?
    @State var chatID: String?
    var liveNotes: (() -> (notes: String, title: String))? = nil

    @Environment(\.dismiss) private var dismiss
    @State private var turns: [ChatTurn] = []
    @State private var input = ""
    @State private var thinking = false
    @State private var failed = false
    @State private var editingRecipe: Recipe?
    @State private var newRecipe = false
    @FocusState private var focused: Bool

    init(store: NotesStore, scope: NotesStore.AskScope, title: String, seed: String?, chatID: String? = nil,
         liveNotes: (() -> (notes: String, title: String))? = nil) {
        self.store = store
        self.scope = scope
        self.title = title
        self.seed = seed
        self._chatID = State(initialValue: chatID)
        self.liveNotes = liveNotes
    }

    private var recipes: [Recipe] {
        if case .live = scope { return [Recipe(id: "miss", label: "What did I miss?", prompt: Recipe.whatDidIMiss, builtin: true)] + store.recipes }
        return store.recipes
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text(title).font(.system(size: 15, weight: .semibold)).foregroundStyle(NotesTheme.ink).lineLimit(1)
                Spacer()
                Button { dismiss() } label: { RoundIcon(systemName: "xmark") }.buttonStyle(.plain)
            }
            .padding(.horizontal, 20).padding(.top, 16).padding(.bottom, 8)

            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                        if turns.isEmpty && !thinking { recipeList }
                        ForEach(turns) { t in bubble(t).id(t.id) }
                        if thinking {
                            ProcessingDots().scaleEffect(0.6).frame(width: 38, height: 27).id("thinking")
                        }
                        if failed {
                            Text("Couldn't reach your Mac. Try again.").font(.system(size: 14)).foregroundStyle(NotesTheme.ink3)
                        }
                    }
                    .padding(20)
                    .frame(maxWidth: 680, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollIndicators(.hidden)
                .onChange(of: turns.count) { _, _ in withAnimation { proxy.scrollTo(turns.last?.id, anchor: .bottom) } }
                .onChange(of: thinking) { _, t in if t { withAnimation { proxy.scrollTo("thinking", anchor: .bottom) } } }
            }

            if !turns.isEmpty {
                ScrollView(.horizontal) {
                    HStack(spacing: 6) {
                        ForEach(recipes.prefix(6)) { r in
                            Button { send(r.prompt) } label: { RecipeChip(label: r.label) }.buttonStyle(.plain)
                        }
                    }
                    .padding(.horizontal, 16)
                }
                .scrollIndicators(.hidden)
                .padding(.bottom, 8)
            }

            HStack(spacing: 8) {
                TextField("Ask anything", text: $input, axis: .vertical)
                    .textFieldStyle(.plain).font(.system(size: 15)).lineLimit(1...5)
                    .focused($focused)
                    .onSubmit { send(input) }
                Button { send(input) } label: {
                    Image(systemName: "arrow.up").font(.system(size: 13, weight: .bold)).foregroundStyle(.white)
                        .frame(width: 30, height: 30)
                        .background(Circle().fill(input.trimmingCharacters(in: .whitespaces).isEmpty || thinking ? NotesTheme.ink4 : NotesTheme.black))
                }
                .buttonStyle(.plain)
            }
            .padding(.leading, 16).padding(.trailing, 7).padding(.vertical, 7)
            .background(RoundedRectangle(cornerRadius: 22, style: .continuous).fill(NotesTheme.raised))
            .overlay(RoundedRectangle(cornerRadius: 22, style: .continuous).strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
            .padding(.horizontal, 16).padding(.bottom, 12)
            .frame(maxWidth: 712)
        }
        .background(NotesTheme.surface)
        #if os(macOS)
        .frame(minWidth: 520, minHeight: 560)
        #endif
        .presentationDragIndicator(.visible)
        .task {
            if let chatID, turns.isEmpty, let c = await store.chat(chatID) {
                turns = c.turns.map { ChatTurn(role: $0.role, content: $0.content) }
            }
            if let seed { send(seed) } else if turns.isEmpty { focused = true }
        }
        .sheet(item: $editingRecipe) { r in RecipeEditor(store: store, recipe: r, isNew: newRecipe) }
    }

    private var recipeList: some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(recipes) { r in
                Button { send(r.prompt) } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "sparkle").foregroundStyle(NotesTheme.accent)
                        Text(r.label).foregroundStyle(NotesTheme.ink)
                        Spacer()
                    }
                    .font(.system(size: 15, weight: .medium))
                    .padding(.horizontal, 14).frame(height: 44)
                    .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(NotesTheme.raised))
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .contextMenu {
                    if !r.builtin {
                        Button { newRecipe = false; editingRecipe = r } label: { Label("Edit", systemImage: "pencil") }
                        Button(role: .destructive) { Task { await store.deleteRecipe(r.id) } } label: { Label("Delete", systemImage: "trash") }
                    }
                }
            }
            Button { newRecipe = true; editingRecipe = Recipe(id: "", label: "", prompt: "", builtin: false) } label: {
                Label("Create recipe", systemImage: "plus").font(.system(size: 14, weight: .medium)).foregroundStyle(NotesTheme.ink3)
                    .padding(.horizontal, 4).frame(height: 36)
            }
            .buttonStyle(.plain)
        }
    }

    @ViewBuilder private func bubble(_ t: ChatTurn) -> some View {
        if t.role == "user" {
            HStack {
                Spacer(minLength: 40)
                Text(t.content).font(.system(size: 15)).foregroundStyle(NotesTheme.ink)
                    .padding(.horizontal, 14).padding(.vertical, 10)
                    .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(NotesTheme.soft))
                    .textSelection(.enabled)
            }
        } else {
            VStack(alignment: .leading, spacing: 8) {
                NoteBody(blocks: NoteMarkdown.parse(t.content))
                ShareLink(item: t.content) {
                    Image(systemName: "square.on.square").font(.system(size: 13)).foregroundStyle(NotesTheme.ink3)
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func send(_ text: String) {
        let q = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty, !thinking else { return }
        let history = turns
        turns.append(ChatTurn(role: "user", content: q))
        input = ""
        failed = false
        thinking = true
        let live = liveNotes?()
        Task {
            let r = await store.ask(q, scope: scope, chatID: chatID, history: history, userNotes: live?.notes, title: live?.title)
            thinking = false
            if let r {
                if let id = r.chatID { chatID = id }
                turns.append(ChatTurn(role: "assistant", content: r.answer))
            } else { failed = true }
        }
    }
}

struct RecipeChip: View {
    let label: String
    var body: some View {
        Text(label).font(.system(size: 13, weight: .medium)).foregroundStyle(NotesTheme.ink2)
            .padding(.horizontal, 12).frame(height: 30)
            .background(Capsule().fill(NotesTheme.raised))
            .overlay(Capsule().strokeBorder(NotesTheme.hairline, lineWidth: 0.5))
    }
}
