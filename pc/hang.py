"""
ElevenLabs hang a versenymérnökhöz és a spotterhez.

A PC-n futó szerver kéri le a hangot az ElevenLabs-tól (a kulcs csak a gépen van), és fájlba menti
(RaceDesk_adatok/hang). Az eszközök (tévé, telefon, PC böngésző) a /tts címről játsszák le.
Ugyanazt a mondatot csak egyszer kell legenerálni, a spotter rövid mondatai előre elkészülnek,
így azok azonnal szólnak.
"""
import hashlib
import ket_hang
import radiotar
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request

from kiejtes import kiejtes

API = os.environ.get("RACEDESK_EL_API", "https://api.elevenlabs.io/v1")   # teszthez felülírható
# a 4.0.17-ig használt két hang: helyettük új készült, a beállításokban maradt régi azonosító sosem szólalhat meg harmadik hangként
REGI_HANGOK = {"ksVQQfTFzAeU9NdPYEiJ", "mQaconZLT409sWICDfCF"}
ALAP_MODELL = "eleven_flash_v2_5"   # ~100 ms, magyarul is beszél


def gyari_hangtar():
    """A programmal érkező hangok (gyari/hang/hangtar.json): (nyelv, szöveg, hang-azonosító) -> fájl."""
    import sys
    ki = {}
    for alap in (os.path.dirname(os.path.abspath(__file__)), getattr(sys, "_MEIPASS", "")):
        mappa = os.path.join(alap, "gyari", "hang")
        try:
            with open(os.path.join(mappa, "hangtar.json"), encoding="utf-8") as f:
                for h in json.load(f).get("hangok", []):
                    ut = os.path.join(mappa, h["fajl"])
                    if os.path.isfile(ut):
                        ki[(h["nyelv"], h["szoveg"].strip(), h["hang"])] = ut
            if ki:
                return ki
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return ki


class Hang:
    def __init__(self, beall, adatmappa):
        self.beall = beall
        self.library = None
        self.mappa = os.path.join(adatmappa, "hang")
        os.makedirs(self.mappa, exist_ok=True)
        self.hangok = []            # [{"id", "name"}] a fiókban elérhető hangok
        self.hiba = ""
        self.q = queue.PriorityQueue()
        self.seq = 0
        self.szünet = 0
        self.folyamatban = {}       # kulcs -> threading.Event
        self.lock = threading.Lock()
        self.gyari = gyari_hangtar()
        self.csomag = ket_hang.betolt()      # versenyigazgató + versenymérnök, előre elkészítve
        self._keszek = None
        self.halott = set()                  # a fiókból már törölt hangok: ezekkel nem próbálkozunk tovább
        if self.csomag:
            for nyelv, szoveg, hang, adat in self.csomag.sorok:
                self.gyari.setdefault((nyelv, szoveg, hang), adat)
        for _ in range(2):
            threading.Thread(target=self._szal, daemon=True).start()

    def kesz_felvetel(self, adat):
        """A csomag kész felvétele-e: abban már benne van a rádióeffekt, a többire lejátszáskor kerül rá."""
        if self._keszek is None:
            self._keszek = frozenset(self.csomag.fajlok.values()) if self.csomag else frozenset()
        return adat in self._keszek

    # ---------------- beállítások ----------------
    def kulcs(self):
        return (getattr(self,"_live_key","") or self.beall.get("elevenlabs_api_kulcs") or os.environ.get("ELEVENLABS_API_KEY") or "").strip()

    def aktiv(self):
        cached = self.beall.get("radio_offline") and self.hang_id()
        return bool(self.kulcs() or cached or self.ket_hang()) and self.beall.get("elevenlabs", True)

    def ket_hang(self):
        """Szólhat-e az előre elkészített két hang (kikapcsolható: "ket_hang": false)."""
        return self.csomag is not None and self.beall.get("ket_hang", True) is not False

    def elo(self):
        """Készülhet-e élőben új hang? Kikapcsolva csak az előre elkészített és a már elmentett felvételek szólnak."""
        return self.beall.get("elo_hang", True) is not False

    def _torolt(self, v):
        """A beállított hang már nincs a fiókban."""
        return v in self.halott or v in REGI_HANGOK or bool(self.hangok) and not any(h["id"] == v for h in self.hangok)

    def _csomag_hang(self, szerep):
        """A csomag hangja, ha élőben is elérhető a fiókban, vagy ha úgysem generálunk."""
        v = self.csomag.hangok.get(szerep, "") if self.ket_hang() else ""
        if v and v not in self.halott and (not self.kulcs() or self.beall.get("radio_offline") or any(h["id"] == v for h in self.hangok)):
            return v
        return ""

    def hang_id(self, szerep="mernok"):
        """A versenyigazgató és a versenymérnök (aki a spotter is) hangja. Ha az igazgatóé nincs meg, a mérnöké szól."""
        if szerep == "igazgato":
            v = (self.beall.get("elevenlabs_hang_igazgato") or "").strip()
            return (v if v and not self._torolt(v) else "") or self._csomag_hang("igazgato") \
                or (self.csomag.hangok.get("igazgato", "") if self.ket_hang() and not self.hangok else "") or self.hang_id()
        v = ""   # mint a valóságban (F1, WEC): minden a versenymérnök hangján szól, külön spotter-hang nincs
        v = v or (self.beall.get("elevenlabs_hang") or "").strip()
        if v in REGI_HANGOK:
            v = ""
        if v and self.kulcs() and not self.beall.get("radio_offline") and self._torolt(v):
            v = ""
        v = v or self._csomag_hang("mernok")
        if not v and self.hangok:
            factory=next((k[2] for k in self.gyari if k[0]=="hu"),"")
            v = next((h["id"] for h in self.hangok if h["id"]==factory),self.hangok[0]["id"])
        if not v and self.ket_hang():
            v = self.csomag.hangok.get("mernok", "")      # a hanglista még nem töltődött be
        if not v:
            v=next((k[2] for k in self.gyari if k[0]=="hu"),"")
        return v

    def modell(self):
        return self.beall.get("elevenlabs_modell") or ALAP_MODELL

    def allapot(self):
        # ttsKulcs: van ElevenLabs-kulcs – ilyenkor a gépen csak az ElevenLabs beszél (gépi hang soha, tartaléknak sem)
        return {"tts": self.aktiv() and bool(self.hang_id()), "ttsKulcs": bool(self.kulcs()), "ttsErr": self.hiba,
                "localRadio": bool(self.beall.get("radio_offline")), "eloHang": self.elo()}

    # ---------------- hanglista ----------------
    def hangok_frissit(self):
        if not self.kulcs() or self.beall.get("radio_offline"):
            self.hangok = []
            return
        try:
            req = urllib.request.Request(API + "/voices", headers={"xi-api-key": self.kulcs()})
            with urllib.request.urlopen(req, timeout=15) as r:
                v = json.loads(r.read().decode("utf-8"))
            self.hangok = [{"id": h.get("voice_id"), "name": h.get("name", "?")} for h in v.get("voices", []) if h.get("voice_id")]
            self.hiba = "" if self.hangok else "a fiókban nincs hang"
        except urllib.error.HTTPError as e:
            self.hiba = f"ElevenLabs hiba ({e.code})"
        except Exception as e:  # hálózat
            self.hiba = f"ElevenLabs nem érhető el: {e.__class__.__name__}"

    # ---------------- generálás ----------------
    def _kulcs_fajl(self, szoveg, nyelv, hang):
        h = hashlib.sha1(f"{self.modell()}|{hang}|{nyelv}|{kiejtes(szoveg, nyelv)}".encode("utf-8")).hexdigest()   # a kiejtett alak a kulcs: a régi, rosszul ejtett felvételek nem jönnek elő
        ut = os.path.join(self.mappa, h + ".mp3")
        if not os.path.isfile(ut):
            # gyári felvétel ugyanezzel a hanggal: a szöveg szerint keressük (modell- és kiejtésfüggetlenül),
            # és a gyorsítótárba másoljuk – így ElevenLabs-kredit nélkül, azonnal szól
            g = self.gyari.get((nyelv, (szoveg or "").strip(), hang))
            if g:
                try:
                    tmp = ut + str(threading.get_ident()) + ".tmp"
                    if not isinstance(g, bytes):
                        with open(g, "rb") as be:
                            g = be.read()
                    with open(tmp, "wb") as ki:
                        ki.write(g)
                    os.replace(tmp, ut)
                except OSError:
                    pass
        return ut

    @staticmethod
    def _ep(ut):
        """Ép-e a mentett felvétel. A sérültet töröljük, hogy újra elkészülhessen, különben a mondat végleg néma maradna."""
        try:
            with open(ut, "rb") as f:
                eleje = f.read(501)
        except OSError:
            return False
        if len(eleje) > 500 and (eleje.startswith(b"ID3") or eleje[0] == 255 and eleje[1] & 224 == 224):
            return True
        try:
            os.remove(ut)
        except OSError:
            pass
        return False

    def _ker(self, szoveg, nyelv, hang, prioritas, varj, deadline=None):
        hang = hang or self.hang_id()
        if not self.aktiv() or not hang or not szoveg:
            return None
        ut = self._kulcs_fajl(szoveg, nyelv, hang)
        with self.lock:
            if self._ep(ut):
                return ut
            if not self.kulcs() or not self.elo() or self.beall.get("radio_offline") or time.monotonic() < self.szünet:
                return None
            munka = self.folyamatban.get(ut)
            if not munka:
                if len(self.folyamatban) >= (192 if prioritas>=9 else 224):
                    return None
                munka = {"ev": threading.Event(), "p": 100}
                self.folyamatban[ut] = munka
            if prioritas < munka["p"]:
                self.seq += 1
                munka["p"] = prioritas
                munka["hatar"] = deadline or time.monotonic() + (varj or 900)
                self.q.put((prioritas, self.seq, szoveg, nyelv, ut, munka, hang))
        if varj:
            munka["ev"].wait(varj)
        return ut if os.path.isfile(ut) else None

    def fajl(self, szoveg, nyelv, hang=None, varj=12.0, prioritas=2):
        return self._ker(szoveg, nyelv, hang, prioritas, varj)

    def clips(self, message, text, lang, voice, timeout):
        """One full cache hit wins. Queue missing fragments together under one deadline."""
        if not self.aktiv() or not voice or timeout<=0 or not text:
            return []
        whole = self._kulcs_fajl(text,lang,voice)
        short = lang=="hu" and (message or {}).get("code") in ("lap","pb")
        if os.path.isfile(whole) and not short:
            if self.library:
                self.library.count("hit")
            return [whole]
        parts = (message.get("groupAudio") or radiotar.fragments(message,lang)) if message else []
        if not (1 if short else 2) <= len(parts) <= 10 or not all(parts):
            parts = [text]
        deadline = time.monotonic()+timeout
        priority = (message or {}).get("priority",2)
        paths = [self._kulcs_fajl(part,lang,voice) for part in parts]
        missing = {path:part for path,part in zip(paths,parts) if not os.path.isfile(path)}
        helyi = self.beall.get("radio_offline") or not self.elo()
        if helyi and missing and os.path.isfile(whole):
            return [whole]
        if helyi and missing:
            if self.library:
                self.library.count("miss")
            return []
        # Queue both workers without blocking. Never repeat a failed generation in this request.
        jobs = []
        for path,part in missing.items():
            self._ker(part,lang,voice,priority,0,deadline)
            with self.lock:
                job = self.folyamatban.get(path)
                if job:
                    jobs.append(job["ev"])
        for event in jobs:
            event.wait(max(0,deadline-time.monotonic()))
        if not all(os.path.isfile(path) for path in paths):
            return []
        if self.library and len(parts)>1:
            self.library.count("joined")
            self.library.count("reused",len(paths)-len(missing))
            if not missing:
                self.library.count("hit")
        return paths

    def elore(self, mondatok, hang=None):
        for szoveg, nyelv in mondatok:
            self._ker(szoveg, nyelv, hang, 9, 0)

    def _szal(self):
        while True:
            p, _, szoveg, nyelv, ut, munka, hang = self.q.get()
            with self.lock:
                if munka["p"] != p:
                    self.q.task_done()
                    continue
                munka["p"] = -1
            try:
                if not self.kulcs() or not self.elo() or self.beall.get("radio_offline") or not self.aktiv() or not self.szünet <= time.monotonic() < munka["hatar"]:
                    continue
                test = {"text": kiejtes(szoveg, nyelv), "model_id": self.modell(), "language_code": nyelv,
                        "voice_settings": {"stability": 0.55, "similarity_boost": 0.75, "speed": 1.08}}
                req = urllib.request.Request(f"{API}/text-to-speech/{hang}?output_format=mp3_44100_64",
                                             data=json.dumps(test).encode("utf-8"), method="POST",
                                             headers={"xi-api-key": self.kulcs(), "content-type": "application/json",
                                                      "accept": "audio/mpeg"})
                if self.library:
                    self.library.count("tts")
                    self.library.count("characters",len(test["text"]))
                with urllib.request.urlopen(req, timeout=20) as r:
                    adat = r.read()
                if len(adat) <= 500 or not (adat.startswith(b"ID3") or (adat[0]==255 and adat[1]&224==224)):
                    self.hiba="Hibás MP3-válasz"
                    self.szünet=time.monotonic()+10
                    continue
                with open(ut + ".tmp", "wb") as f:
                    f.write(adat)
                os.replace(ut + ".tmp", ut)
                self.hiba = ""
            except urllib.error.HTTPError as e:
                try:
                    uz = json.loads(e.read().decode("utf-8")).get("detail", {})
                    uz = uz.get("message", "") if isinstance(uz, dict) else str(uz)
                except Exception:
                    uz = ""
                if e.code in (400,404) and "voice" in uz.casefold() and ("not found" in uz.casefold() or "does not exist" in uz.casefold()):
                    self.halott.add(hang)       # a hangot törölték a fiókból: a listából másikat választunk
                    if not self.hangok:
                        self.hangok_frissit()
                if e.code in (401,403,429):
                    self.szünet = time.monotonic() + 10
                self.hiba = f"ElevenLabs hiba ({e.code})"
            except Exception as e:
                self.hiba = f"ElevenLabs nem érhető el: {e.__class__.__name__}"
            finally:
                with self.lock:
                    self.folyamatban.pop(ut, None)
                    munka["ev"].set()
                self.q.task_done()

    def atir(self, hang_bytes, tipus, nyelv):
        """Beszéd → szöveg (ElevenLabs Speech-to-Text, scribe_v2). A pilóta rádióüzenetéhez."""
        if not self.kulcs() or self.beall.get("radio_offline"):
            raise RuntimeError("nincs ElevenLabs-kulcs")
        hatar = "----RaceDesk" + os.urandom(8).hex()
        kit = "m4a" if "mp4" in tipus or "m4a" in tipus or "aac" in tipus else "ogg" if "ogg" in tipus else "webm"
        def mezo(nev, ertek):
            return (f"--{hatar}\r\nContent-Disposition: form-data; name=\"{nev}\"\r\n\r\n{ertek}\r\n").encode()
        test = (mezo("model_id", "scribe_v2") + mezo("language_code", "hu" if nyelv == "hu" else "en") +
                mezo("tag_audio_events", "false") +
                f"--{hatar}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"radio.{kit}\"\r\nContent-Type: {tipus or 'application/octet-stream'}\r\n\r\n".encode() +
                hang_bytes + f"\r\n--{hatar}--\r\n".encode())
        req = urllib.request.Request(API + "/speech-to-text", data=test, method="POST",
                                     headers={"xi-api-key": self.kulcs(), "Content-Type": f"multipart/form-data; boundary={hatar}"})
        with urllib.request.urlopen(req, timeout=40) as r:
            return (json.loads(r.read().decode("utf-8")).get("text") or "").strip()

