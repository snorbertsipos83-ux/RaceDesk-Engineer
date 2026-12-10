import Foundation
import HealthKit

// Apple Watch pulzus → a gépen futó RaceDesk-Engineer program (POST /pulzus), onnan minden kijelzőre.
// Az óra magától csak néhány percenként mér; ha versenyzés előtt az órán elindítasz egy edzést
// (Edzés app → Egyéb), folyamatosan mér, és pár másodperces késéssel ide is megérkezik.
final class Pulzus {
    static let shared = Pulzus()
    private let store = HKHealthStore()
    private var query: HKAnchoredObjectQuery?
    private var timer: Timer?
    private var utolso: (bpm: Double, ido: Date)?
    var host: String? { didSet { if host != nil { indit() } } }

    private func indit() {
        guard HKHealthStore.isHealthDataAvailable(), query == nil,
              let tipus = HKObjectType.quantityType(forIdentifier: .heartRate) else { return }
        store.requestAuthorization(toShare: nil, read: [tipus]) { [weak self] ok, _ in
            guard ok, let self = self else { return }
            DispatchQueue.main.async { self.figyel(tipus) }
        }
    }

    private func figyel(_ tipus: HKQuantityType) {
        let kezdet = Date().addingTimeInterval(-15 * 60)
        let pred = HKQuery.predicateForSamples(withStart: kezdet, end: nil, options: [])
        let kezelo: (HKAnchoredObjectQuery, [HKSample]?, [HKDeletedObject]?, HKQueryAnchor?, Error?) -> Void = { [weak self] _, minta, _, _, _ in
            self?.uj(minta)
        }
        let q = HKAnchoredObjectQuery(type: tipus, predicate: pred, anchor: nil, limit: HKObjectQueryNoLimit, resultsHandler: kezelo)
        q.updateHandler = kezelo
        store.execute(q)
        query = q
        // 5 mp-enként újraküldjük a legutóbbit (a gép így tudja, mennyire friss)
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in self?.kuld() }
    }

    private func uj(_ minta: [HKSample]?) {
        guard let q = (minta as? [HKQuantitySample])?.max(by: { $0.endDate < $1.endDate }) else { return }
        let bpm = q.quantity.doubleValue(for: HKUnit.count().unitDivided(by: .minute()))
        DispatchQueue.main.async {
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
