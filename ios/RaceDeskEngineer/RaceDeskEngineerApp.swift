import SwiftUI
import WebKit
import Darwin
import AVFoundation

// RaceDesk Engineer – iPhone
// Megkeresi a helyi hálózaton a gépen futó RaceDesk-Engineer programot (http://IP:8765/ping),
// majd teljes képernyőn megnyitja a Pit Wall képernyőt.

let pitwallPort = 8765

@main
struct RaceDeskEngineerApp: App {
    init() {
        UIApplication.shared.isIdleTimerDisabled = true
        // a mérnök / spotter hangja a némító kapcsoló mellett is szóljon, és ne állítsa le a zenét
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio, options: [.mixWithOthers, .duckOthers])
        try? AVAudioSession.sharedInstance().setActive(true)
    }
    var body: some Scene {
        WindowGroup {
            RootView()
                .statusBarHidden(true)
                .persistentSystemOverlays(.hidden)
                .preferredColorScheme(.dark)
        }
    }
}

@MainActor
final class Finder: ObservableObject {
    @Published var host: String? = nil
    @Published var status = "A gép keresése a hálózaton…"
    @Published var manual = UserDefaults.standard.string(forKey: "host") ?? ""
    private var searching = false

    func start() {
        guard !searching, host == nil else { return }
        searching = true
        status = "A gép keresése a hálózaton…"
        Task {
            var found: String? = nil
            if let last = UserDefaults.standard.string(forKey: "host"), !last.isEmpty, await Finder.ping(last, timeout: 1.0) {
                found = last
            }
            if found == nil { found = await Finder.scan() }
            searching = false
            if let f = found { connect(f) } else {
                status = "Nem találom a gépet. 5 másodperc múlva újra keresem…\n(Első indításkor engedélyezd a helyi hálózat elérését.)"
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                if host == nil { start() }
            }
        }
    }

    func tryManual() {
        let ip = manual.trimmingCharacters(in: .whitespaces)
        guard !ip.isEmpty else { return }
        status = "Kapcsolódás: \(ip) …"
        Task {
            if await Finder.ping(ip, timeout: 2.0) { connect(ip) }
            else { status = "Nem válaszol: \(ip)\nFut a gépen a RaceDesk-Engineer? Engedélyezted a tűzfalon?" }
        }
    }

    func connect(_ ip: String) {
        UserDefaults.standard.set(ip, forKey: "host")
        manual = ip
        host = ip
        Pulzus.shared.host = ip   // Apple Watch pulzus küldése a gépre
    }

    func lost() {
        host = nil
        status = "A kapcsolat megszakadt a géppel. Újrakeresés…"
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            self.start()
        }
    }

    nonisolated static func ping(_ ip: String, timeout: Double) async -> Bool {
        guard let url = URL(string: "http://\(ip):\(pitwallPort)/ping") else { return false }
        var req = URLRequest(url: url)
        req.timeoutInterval = timeout
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = timeout
        cfg.timeoutIntervalForResource = timeout
        let session = URLSession(configuration: cfg)
        defer { session.invalidateAndCancel() }
        do {
            let (data, resp) = try await session.data(for: req)
            guard (resp as? HTTPURLResponse)?.statusCode == 200 else { return false }
            return String(decoding: data, as: UTF8.self).hasPrefix("PITWALL")
        } catch { return false }
    }

    /// A saját hálózat összes címét végigkérdezi (egyszerre legfeljebb 40 kérés).
    nonisolated static func scan() async -> String? {
        let prefixes = localPrefixes()
        if prefixes.isEmpty { return nil }
        let ips = prefixes.flatMap { p in (1...254).map { "\(p)\($0)" } }
        return await withTaskGroup(of: String?.self) { group in
            var next = 0
            for _ in 0..<min(40, ips.count) {
                let ip = ips[next]; next += 1
                group.addTask { await ping(ip, timeout: 1.2) ? ip : nil }
            }
            while let r = await group.next() {
                if let hit = r { group.cancelAll(); return hit }
                if next < ips.count {
                    let ip = ips[next]; next += 1
                    group.addTask { await ping(ip, timeout: 1.2) ? ip : nil }
                }
            }
            return nil
        }
    }

    nonisolated static func localPrefixes() -> [String] {
        var out: [String] = []
        var ifaddr: UnsafeMutablePointer<ifaddrs>? = nil
        guard getifaddrs(&ifaddr) == 0, let first = ifaddr else { return out }
        defer { freeifaddrs(ifaddr) }
        var p: UnsafeMutablePointer<ifaddrs>? = first
        while let cur = p {
            let ifa = cur.pointee
            if let sa = ifa.ifa_addr, sa.pointee.sa_family == UInt8(AF_INET) {
                let name = String(cString: ifa.ifa_name)
                if name.hasPrefix("en") || name.hasPrefix("bridge") {
                    var buf = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                    if getnameinfo(sa, socklen_t(sa.pointee.sa_len), &buf, socklen_t(buf.count), nil, 0, NI_NUMERICHOST) == 0 {
                        let ip = String(cString: buf)
                        if ip.hasPrefix("192.168.") || ip.hasPrefix("10.") || ip.hasPrefix("172.") {
                            let pre = String(ip[..<ip.index(after: ip.lastIndex(of: ".")!)])
                            if !out.contains(pre) { out.append(pre) }
                        }
                    }
                }
            }
            p = ifa.ifa_next
        }
        return out
    }
}

struct RootView: View {
    @StateObject var finder = Finder()
    var body: some View {
        ZStack {
            Color(red: 6/255, green: 8/255, blue: 11/255).ignoresSafeArea()
            if let h = finder.host {
                PitWebView(url: URL(string: "http://\(h):\(pitwallPort)/")!, onLost: { finder.lost() })
                    .ignoresSafeArea()
            } else {
                VStack(spacing: 18) {
                    Text("RACEDESK ENGINEER").font(.system(size: 40, weight: .heavy)).kerning(6)
                        .foregroundColor(Color(red: 24/255, green: 214/255, blue: 200/255))
                    Text(finder.status).multilineTextAlignment(.center).foregroundColor(.white)
                    Text("Indítsd el a gépen a RaceDesk-Engineer programot (ugyanazon a Wi-Fin).\nHa nem találja, írd be a gép IP-címét (a RaceDesk-Engineer ablakában látod):")
                        .font(.footnote).multilineTextAlignment(.center).foregroundColor(.gray)
                    HStack {
                        TextField("pl. 192.168.1.20", text: $finder.manual)
                            .keyboardType(.decimalPad).textFieldStyle(.roundedBorder).frame(maxWidth: 240)
                        Button("Kapcsolódás") { finder.tryManual() }.buttonStyle(.borderedProminent)
                        Button("Keresés újra") { finder.start() }.buttonStyle(.bordered)
                    }
                }.padding()
            }
        }
        .onAppear { finder.start() }
    }
}

struct PitWebView: UIViewRepresentable {
    let url: URL
    let onLost: () -> Void

    func makeCoordinator() -> Coord { Coord(onLost: onLost) }

    func makeUIView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.allowsInlineMediaPlayback = true
        cfg.mediaTypesRequiringUserActionForPlayback = []   // az ElevenLabs hang érintés nélkül is szóljon
        let w = WKWebView(frame: .zero, configuration: cfg)
        w.isOpaque = false
        w.backgroundColor = UIColor(red: 6/255, green: 8/255, blue: 11/255, alpha: 1)
        w.scrollView.isScrollEnabled = false
        w.scrollView.bounces = false
        w.scrollView.contentInsetAdjustmentBehavior = .never
        w.navigationDelegate = context.coordinator
        w.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData))
        return w
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {}

    final class Coord: NSObject, WKNavigationDelegate {
        let onLost: () -> Void
        init(onLost: @escaping () -> Void) { self.onLost = onLost }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { onLost() }
        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { onLost() }
    }
}
