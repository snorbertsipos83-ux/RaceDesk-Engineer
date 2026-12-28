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
        Pulzus.shared.host = nil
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
    @ObservedObject var pulzus = Pulzus.shared
    @Environment(\.scenePhase) var fazis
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
        .overlay(alignment: .top) {
            if let u = pulzus.uzenet {
                Text(u).font(.footnote).multilineTextAlignment(.center).foregroundColor(.white)
                    .padding(10).background(Color.black.opacity(0.85)).cornerRadius(10).padding(.top, 12)
                    .onTapGesture { pulzus.uzenet = nil }
            }
        }
        .onAppear { UIApplication.shared.isIdleTimerDisabled = true; finder.start(); Pulzus.shared.engedely() }
        // az iOS visszakapcsolhatja az automatikus zárolást (pl. értesítés, háttérből visszatérés után): mindig újra kikapcsoljuk
        .onChange(of: fazis) { uj in if uj == .active { UIApplication.shared.isIdleTimerDisabled = true } }
    }
}

struct PitWebView: UIViewRepresentable {
    let url: URL
    let onLost: () -> Void

    func makeCoordinator() -> Coord { Coord(onLost: onLost, base: url) }

    func makeUIView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.allowsInlineMediaPlayback = true
        cfg.mediaTypesRequiringUserActionForPlayback = []   // az ElevenLabs hang érintés nélkül is szóljon
        cfg.userContentController.add(context.coordinator, name: "radio")   // rádió gombnyomásra (natív mikrofon)
        let w = WKWebView(frame: .zero, configuration: cfg)
        context.coordinator.web = w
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

    final class Coord: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        let onLost: () -> Void
        let base: URL
        weak var web: WKWebView?
        private var rec: AVAudioRecorder?
        private let recURL = FileManager.default.temporaryDirectory.appendingPathComponent("radio.m4a")
        init(onLost: @escaping () -> Void, base: URL) { self.onLost = onLost; self.base = base }

        private func js(_ s: String) { DispatchQueue.main.async { self.web?.evaluateJavaScript(s, completionHandler: nil) } }

        // A weboldal http-n nem kaphat mikrofont, ezért a felvételt az app készíti, és a gépre küldi (/mernok/hang).
        func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
            guard let cmd = message.body as? String else { return }
            if cmd == "start" { start() } else if cmd.hasPrefix("stop") { stop(lang: cmd.hasSuffix("en") ? "en" : "hu") }
        }

        private func start() {
            AVAudioSession.sharedInstance().requestRecordPermission { ok in
                DispatchQueue.main.async {
                    guard ok else { self.js("window.pttKesz&&pttKesz({ok:false,err:'mic-engedely'})"); return }
                    do {
                        let ses = AVAudioSession.sharedInstance()
                        try ses.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker, .mixWithOthers, .allowBluetooth])
                        try ses.setActive(true)
                        let set: [String: Any] = [AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 16000, AVNumberOfChannelsKey: 1, AVEncoderBitRateKey: 48000]
                        self.rec = try AVAudioRecorder(url: self.recURL, settings: set)
                        self.rec?.record()
                    } catch { self.rec = nil; self.js("window.pttKesz&&pttKesz({ok:false,err:'mikrofon'})") }
                }
            }
        }

        private func stop(lang: String) {
            guard let r = rec else { return }
            r.stop(); rec = nil
            try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio, options: [.mixWithOthers, .duckOthers])
            guard let adat = try? Data(contentsOf: recURL), adat.count > 2000,
                  let url = URL(string: "/mernok/hang?l=\(lang)", relativeTo: base) else { js("window.pttKesz&&pttKesz({ok:false,err:'rovid'})"); return }
            var req = URLRequest(url: url); req.httpMethod = "POST"; req.timeoutInterval = 45
            req.setValue("audio/mp4", forHTTPHeaderField: "Content-Type")
            URLSession.shared.uploadTask(with: req, from: adat) { d, _, _ in
                let v = d.flatMap { String(data: $0, encoding: .utf8) } ?? "{\"ok\":false,\"err\":\"halozat\"}"
                self.js("window.pttKesz&&pttKesz(\(v))")
            }.resume()
        }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { onLost() }
        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { onLost() }
        // ha az iOS memóriahiány miatt leállítja a weboldal folyamatát, újratöltjük (különben üres/fekete lenne)
        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }
    }
}
