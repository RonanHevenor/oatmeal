import Foundation
import Network

/// Finds the Oatmeal server without any setup: the last address that worked, Bonjour on the local network,
/// and on the Mac, every device on your tailnet. Prefers the server's tailnet address so it works away from home.
@MainActor
final class ServerDiscovery: ObservableObject {
    static let shared = ServerDiscovery()
    static let port = 8765
    @Published private(set) var searching = false

    /// Returns the server's URL and remembers it, or nil if nothing answered.
    @discardableResult
    func discover() async -> URL? {
        guard !searching else { return nil }
        searching = true
        defer { searching = false }

        var candidates: [URL] = []
        if let d = ServerSettings.discovered { candidates.append(d) }
        candidates.append(URL(string: ServerSettings.fallbackServer)!)
        if let found = await probeFirst(candidates) { return remember(found) }

        let bonjour = await Self.browseBonjour(seconds: 3)
        #if os(macOS)
        let peers = Self.tailnetPeers()
        #else
        let peers: [URL] = []
        #endif
        if let found = await probeFirst(bonjour + peers) { return remember(found) }
        return nil
    }

    /// Saves the best address for a found server: its tailnet name when it has one and it answers.
    private func remember(_ found: (url: URL, health: ServerHealth)) -> URL {
        var url = found.url
        if let t = found.health.tailnet, let name = t.name ?? t.host, !name.isEmpty,
           let tailURL = URL(string: "http://\(name):\(found.health.port ?? Self.port)"), tailURL != url {
            url = tailURL   // works anywhere on the tailnet, not just this network
        }
        ServerSettings.discovered = url
        return url
    }

    private func probeFirst(_ urls: [URL]) async -> (url: URL, health: ServerHealth)? {
        let unique = Array(NSOrderedSet(array: urls).array as! [URL])
        guard !unique.isEmpty else { return nil }
        return await withTaskGroup(of: (URL, ServerHealth)?.self) { group in
            for u in unique {
                group.addTask { await Self.health(at: u).map { (u, $0) } }
            }
            for await r in group { if let r { group.cancelAll(); return (r.0, r.1) } }
            return nil
        }
    }

    nonisolated static func health(at server: URL, timeout: TimeInterval = 2.5) async -> ServerHealth? {
        var req = URLRequest(url: server.appendingPathComponent("health"))
        req.timeoutInterval = timeout
        req.cachePolicy = .reloadIgnoringLocalCacheData
        if !ServerSettings.token.isEmpty { req.setValue("Bearer \(ServerSettings.token)", forHTTPHeaderField: "Authorization") }
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let h = try? JSONDecoder().decode(ServerHealth.self, from: data), h.status == "ok" else { return nil }
        return h
    }

    /// Oatmeal servers advertising "_oatmeal._tcp" on the local network.
    nonisolated static func browseBonjour(seconds: Double) async -> [URL] {
        await withCheckedContinuation { cont in
            let browser = NWBrowser(for: .bonjourWithTXTRecord(type: "_oatmeal._tcp", domain: nil), using: .tcp)
            let lock = NSLock()
            var urls: [URL] = []
            var pending: [NWConnection] = []
            var finished = false
            func finish() {
                lock.lock(); defer { lock.unlock() }
                guard !finished else { return }
                finished = true
                browser.cancel()
                pending.forEach { $0.cancel() }
                cont.resume(returning: urls)
            }
            browser.browseResultsChangedHandler = { results, _ in
                for r in results {
                    if case .bonjour(let txt) = r.metadata, let name = txt["tailnet"], !name.isEmpty,
                       let u = URL(string: "http://\(name):\(port)") {
                        lock.lock(); urls.append(u); lock.unlock()
                    }
                    // resolve the service to an address on this network
                    let c = NWConnection(to: r.endpoint, using: .tcp)
                    lock.lock(); pending.append(c); lock.unlock()
                    c.stateUpdateHandler = { state in
                        if case .ready = state, case .hostPort(let host, let p)? = c.currentPath?.remoteEndpoint {
                            var h = "\(host)"
                            if let i = h.firstIndex(of: "%") { h = String(h[..<i]) }   // drop interface scope
                            if h.contains(":") { h = "[\(h)]" }
                            if let u = URL(string: "http://\(h):\(p.rawValue)") { lock.lock(); urls.append(u); lock.unlock() }
                            c.cancel()
                        }
                    }
                    c.start(queue: .global())
                }
            }
            browser.start(queue: .global())
            DispatchQueue.global().asyncAfter(deadline: .now() + seconds) { finish() }
        }
    }

    #if os(macOS)
    /// Every online device on the tailnet (and this Mac), at the default port.
    nonisolated static func tailnetPeers() -> [URL] {
        let paths = ["/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale"]
        guard let cli = paths.first(where: { FileManager.default.isExecutableFile(atPath: $0) }) else { return [] }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: cli)
        p.arguments = ["status", "--json"]
        let out = Pipe()
        p.standardOutput = out
        p.standardError = Pipe()
        guard (try? p.run()) != nil else { return [] }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        guard let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [] }
        var nodes: [[String: Any]] = []
        if let me = json["Self"] as? [String: Any] { nodes.append(me) }
        if let peers = json["Peer"] as? [String: [String: Any]] { nodes += peers.values.filter { ($0["Online"] as? Bool) != false } }
        return nodes.compactMap { n in
            let ip = (n["TailscaleIPs"] as? [String])?.first { $0.contains(".") }
            return ip.flatMap { URL(string: "http://\($0):\(port)") }
        }
    }
    #endif
}
