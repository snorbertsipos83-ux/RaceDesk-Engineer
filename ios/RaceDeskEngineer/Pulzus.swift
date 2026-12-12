import Foundation
import HealthKit

// Apple Watch pulzus → a gépen futó RaceDesk-Engineer program (POST /pulzus), onnan minden kijelzőre.
// Az óra magától csak néhány percenként mér; ha versenyzés előtt az órán elindítasz egy edzést
// (Edzés app → Egyéb), folyamatosan mér, és pár másodperces késéssel ide is megérkezik.
final class Pulzus: ObservableObject {
    static let shared = Pulzus()
    @Published var uzenet: String? = nil      // látható visszajelzés (engedély / hiba / első mérés)
    private var engedelyKert = false
    private let store = HKHealthStore()
    private var query: HKAnchoredObjectQuery?
    private var timer: Timer?
    private var utolso: (bpm: Double, ido: Date)?
    var host: String? { didSet { if host != nil { indit() } } }

    private func jelez(_ s: String?) { DispatchQueue.main.async { self.uzenet = s } }

    /// Az app indulásakor kéri az engedélyt (nem csak a géphez kapcsolódáskor), és kiírja, ha nem sikerül.
    func engedely() {
        guard !engedelyKert else { return }
        engedelyKert = true
        guard HKHealthStore.isHealthDataAvailable() else { jelez("Pulzus: ezen az eszközön nincs Egészség-adat."); return }
        guard let tipus = HKObjectType.quantityType(forIdentifier: .heartRate) else { return }
        store.requestAuthorization(toShare: nil, read: [tipus]) { [weak self] ok, hiba in
            guard let self = self else { return }
            if let h = hiba {
                // tipikusan: az aláírásból hiányzik a HealthKit-jogosultság (com.apple.developer.healthkit)
                self.jelez("Pulzus: az Egészség-engedély nem kérhető.\n\(h.localizedDescription)")
                return
            }
            if ok { DispatchQueue.main.async { self.figyel(tipus) } }
        }
    }

    private func indit() { engedely() }

    private func figyel(_ tipus: HKQuantityType) {
        let kezdet = Date().addingTimeInterval(-15 * 60)
        let pred = HKQuery.predicateForSamples(withStart: kezdet, end: nil, options: [])
        let kezelo: (HKAnchoredObjectQuery, [HKSample]?, [HKDeletedObject]?, HKQueryAnchor?, Error?) -> Void = { [weak self] _, minta, _, _, _ in
            self?.uj(minta)
        }
        guard query == nil else { return }
        let q = HKAnchoredObjectQuery(type: tipus, predicate: pred, anchor: nil, limit: HKObjectQueryNoLimit, resultsHandler: kezelo)
        q.updateHandler = kezelo
        store.execute(q)
        query = q
        uzenet = "♥ Pulzus: engedély rendben, várom az óra adatát…"
        // ha egy percig nem jön mérés, megmondjuk, mi a teendő (az Egészség-engedély a Beállítások → Egészség alatt állítható)
        DispatchQueue.main.asyncAfter(deadline: .now() + 60) { [weak self] in
            guard let self = self, self.utolso == nil else { return }
            self.uzenet = "Pulzus: egy perce nem érkezett mérés.\nIndíts edzést az órán, és nézd meg: Beállítások → Egészség → Adathozzáférés → RaceDesk Engineer → Pulzus bekapcsolva?"
        }
        // 5 mp-enként újraküldjük a legutóbbit (a gép így tudja, mennyire friss)
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in self?.kuld() }
    }

    private func uj(_ minta: [HKSample]?) {
        guard let q = (minta as? [HKQuantitySample])?.max(by: { $0.endDate < $1.endDate }) else { return }
        let bpm = q.quantity.doubleValue(for: HKUnit.count().unitDivided(by: .minute()))
        DispatchQueue.main.async {
            if self.utolso == nil { self.uzenet = "♥ Pulzus: \(Int(bpm.rounded())) (Apple Watch)"; DispatchQueue.main.asyncAfter(deadline: .now() + 6) { if self.uzenet?.hasPrefix("♥") == true { self.uzenet = nil } } }
            if self.utolso == nil || q.endDate > self.utolso!.ido {
                self.utolso = (bpm, q.endDate)
                self.kuld()
            }
        }
    }

    private func kuld() {
        guard let h = host, let u = utolso, let url = URL(string: "http://\(h):\(pitwallPort)/pulzus") else { return }
        let kor = max(0, Date().timeIntervalSince(u.ido))
        if kor > 300 { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 3
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: ["bpm": u.bpm, "kor": kor, "forras": "Apple Watch"])
        URLSession.shared.dataTask(with: req).resume()
    }
}
