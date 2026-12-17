"""Local radio history and context-safe reusable phrases. Audio stays in Hang."""
import math
import os
import re
import sqlite3
import threading
import time
import unicodedata

from kiejtes import szam, sorszam


class Library:
    def __init__(self, folder):
        self.lock = threading.RLock()
        self.error = ""
        self.run_id = time.time_ns()
        self.db = None
        try:
            self.db = sqlite3.connect(os.path.join(folder, "radio21.sqlite"), timeout=.1,
                                      check_same_thread=False, isolation_level=None)
            self.db.row_factory = sqlite3.Row
            self.db.create_function("fold",1,lambda v:(v or "").casefold())
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS calls(
                  seq INTEGER PRIMARY KEY, run INTEGER, mid INTEGER, t REAL, track TEXT,
                  lap INTEGER, kind TEXT, code TEXT, lang TEXT, text TEXT, status TEXT,
                  delay INTEGER, source TEXT, UNIQUE(run,mid));
                CREATE TABLE IF NOT EXISTS phrases(original TEXT PRIMARY KEY, translation TEXT);
                CREATE TABLE IF NOT EXISTS counters(name TEXT PRIMARY KEY, n INTEGER);
            """)
        except sqlite3.Error as exc:
            self.error = type(exc).__name__

    def run(self, sql, args=()):
        with self.lock:
            if self.db is not None:
                try:
                    return self.db.execute(sql, args).fetchall()
                except sqlite3.Error as exc:
                    self.error = type(exc).__name__
        return []

    def event(self, m, status, st, lap):
        if status == "created":
            track = ((st or {}).get("session") or {}).get("track")
            self.run("""INSERT INTO calls(run,mid,t,track,lap,kind,code,lang,text,status,source)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                     (self.run_id,m["id"],m["t"],track,lap,m["kind"],m.get("code"),
                      m.get("lang"),m["text"],status,m.get("source","rule")))
        else:
            delay = round((time.time()-m["t"])*1000) if status == "playing" else None
            self.run("""UPDATE calls SET status=?,delay=coalesce(delay,?)
                        WHERE run=? AND mid=?""", (status,delay,self.run_id,m["id"]))

    def count(self, name, n=1):
        self.run("""INSERT INTO counters VALUES(?,?) ON CONFLICT(name)
                    DO UPDATE SET n=n+excluded.n""",(name,n))

    def remember(self, text, answer):
        if answer and len(answer)<600 and answer.strip() not in ("-","…"):
            self.run("INSERT OR REPLACE INTO phrases VALUES(?,?)",(text,answer))

    def translation(self, text):
        rows = self.run("SELECT translation FROM phrases WHERE original=?", (text,))
        return rows[0][0] if rows else None

    def snapshot(self, before=0, search=""):
        rows = self.run("""SELECT seq,t,track,lap,kind,code,text,status,delay,source FROM calls
            WHERE seq<? AND (instr(fold(text),fold(?)) OR instr(fold(track),fold(?))
            OR instr(kind,?)) ORDER BY seq DESC LIMIT 31""",
            (before or 2**63-1,search,search,search))
        return dict(rows=[dict(r) for r in rows[:30]],more=len(rows)>30,
                    stats=dict(self.run("SELECT name,n FROM counters")),
                    total=next((r[0] for r in self.run("SELECT count(*) FROM calls")),0),
                    saved=next((r[0] for r in self.run("SELECT count(*) FROM phrases")),0),
                    error=self.error)


def normalized(text):
    text = unicodedata.normalize("NFD",text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+",text))


def topic(text):
    # Only context-independent definitions get persistent AI answers.
    key = normalized(text)
    for term in ("trail braking","abs","tc","lift and coast","undercut","overcut",
                 "apex","alulkormanyzottsag","tulkormanyzottsag","dirty air","full course yellow"):
        if key in {prefix+term for prefix in ("mi az ","mi a ","mit jelent a ","mit jelent az ","what is ")}:
            return term


def intent(text):
    text = normalized(text)
    text = re.sub(r"^(?:mernok |kerlek |most )+|(?: most| kerlek| legyszi)+$", "", text)
    for code, patterns in {
        "finish": "kierunk a vegeig|eleg lesz a benzin|eleg lesz az uzemanyag|eleg lesz a celig|can we finish without stopping",
        "fuel": "mennyi uzemanyagom van meg|mennyi benzin van|mennyi nafta maradt|hogy allunk uzemanyaggal|uzemanyag|mennyi az uzemanyag|mennyi uzemanyag van meg|mennyi uzemanyagom maradt|mennyi uzemanyag van|mennyi a benzin|mennyi uzemanyagom van|mennyi uzemanyag maradt|mennyi benzin maradt|mennyi benzinem van|fuel|how much fuel do i have|fuel level",
        "range": "hany korre eleg|hany korre eleg az uzemanyag|hany korre eleg a benzin|meg hany korre eleg az uzemanyag|hany korre eleg meg az uzemanyag|fuel laps|how many laps of fuel",
        "position": "hanyadik vagyok|mi a helyezesem|pozicio|position|what position am i in",
        "lap": "hanyadik korben vagyok|melyik korben vagyok|melyik korben jarunk|what lap am i on",
        "last": "utolso korido|mennyi volt az utolso korom|last lap time",
        "best": "legjobb korido|mi a legjobb korom|mennyi a legjobb korom|best lap time",
        "trackTemp": "palyahomerseklet|hany fokos a palya|track temperature",
        "air": "levegohomerseklet|hany fokos a levego|air temperature",
        "water": "vizhomerseklet|hany fokos a viz|water temperature",
        "oil": "olajhomerseklet|hany fokos az olaj|oil temperature",
        "ahead": "mennyi a hatranyom|mennyi a kulonbseg elottem|gap ahead",
        "behind": "mennyi az elonyom|mennyi a kulonbseg mogottem|gap behind",
        "tyres": "hogy allnak a gumik|mennyire kopott a gumi|gumiallapot|tyre wear",
        "sector": "melyik szektorban vagyok|aktualis szektor|current sector",
        "pit": "mikor alljak ki|mikor megyunk a boxba|melyik korben alljak ki|when should i pit",
        "weather": "esik az eso|milyen az ido|esik|is it raining",
        "window": "boxablak|mikor nyilik a boxablak|pit window",
    }.items():
        if text in patterns.split("|"):
            return code


def answer(key, st, plan, tactical, lang, variant=0):
    """Only slot values from current telemetry. Never retrieve a previous driving answer."""
    me, session = st.get("me") or {}, st.get("session") or {}
    car = next((x for x in st.get("cars",[]) if x.get("me")), {})
    hu = lang == "hu"
    def num(x):
        return f"{x:.1f}".replace(".","," if hu else ".")
    def valid(x):
        return isinstance(x,(int,float)) and math.isfinite(x) and x >= 0
    def phrase(a,b,value):
        return [(a if hu else b),value]
    if key in ("trackTemp","air","water","oil"):
        value = (session if key in ("trackTemp","air") else me).get(key)
        if isinstance(value,(int,float)) and math.isfinite(value) and -60<value<250 and (value or key in ("air","trackTemp")):
            labels = {"trackTemp":("Pályahőmérséklet","Track temperature"),
                      "air":("Levegő","Air temperature"),"water":("Vízhőmérséklet","Water temperature"),
                      "oil":("Olajhőmérséklet","Oil temperature")}
            return phrase(*labels[key],f"{round(value)} °C.")
    if key == "fuel" and valid(me.get("fuel")):
        return phrase("Üzemanyag" if not variant else "A tankban", "Fuel" if not variant else "Fuel remaining",
                      num(me["fuel"])+(" liter." if hu else " litres."))
    if key == "range" and valid(me.get("fuel")) and (me.get("fuelPerLap") or 0)>0:
        return phrase("Becsült üzemanyag-hatótáv","Estimated fuel range",
                      num(me["fuel"]/me["fuelPerLap"])+(" kör." if hu else " laps."))
    if key in ("best","last"):
        value = me.get("best" if key=="best" else "lastLap")
        if valid(value) and value:
            mins,rest=divmod(round(value*1000),60000)
            return phrase(*(("Legjobb kör","Best lap") if key=="best" else ("Utolsó kör","Last lap")),
                          f"{mins}:{rest//1000:02}.{rest%1000:03}")
    if key == "position" and (car.get("pos") or 0)>0:
        return phrase("Helyezés","Position","P"+str(car["pos"])+".")
    if key == "lap" and (me.get("lap") or 0)>0:
        return phrase("Aktuális kör","Current lap",str(me["lap"]))
    if key in ("ahead","behind"):
        other=tactical.get(key) or {}
        if valid(other.get("gap")):
            return phrase(*(("Előtted","Ahead") if key=="ahead" else ("Mögötted","Behind")),
                          num(other["gap"])+(" másodperc." if hu else " seconds."))
    if key=="weather" and valid(session.get("rain")) and session["rain"]<=1:
        if session["rain"]>.01:
            return ["Esik az eső." if hu else "It is raining."]
        return ["Jelenleg nincs számottevő eső." if hu else "No significant rain right now."]
    if key=="sector" and car.get("sector") in (1,2,3):
        return phrase("Szektor","Sector",str(car["sector"]))
    if key=="tyres":
        wear=[t.get("wear") for t in (me.get("tyres") or [])]
        if len(wear)==4 and all(valid(x) and x<=1 for x in wear):
            return phrase("Legkisebb megmaradt gumiállapot","Lowest remaining tyre life",str(round(min(wear)*100))+"%.")
    if key=="pit":
        box=plan.get("box") or {}
        if session.get("name")=="VERSENY" and box.get("now")==me.get("lap") and box.get("target"):
            return (["Tervezett kiállás",sorszam(box["target"]),"kör végén."] if hu else
                    ["Planned stop at the end of lap",str(box["target"])+"."])
    if key=="finish":
        box=plan.get("box") or {}
        if (session.get("name")!="VERSENY" or not me.get("lap") or box.get("now")!=me.get("lap")
                or box.get("unknown") or box.get("rulesConflict") or not valid(box.get("range"))):
            return None
        if box.get("mandatory"):
            return ["A megadott szabály szerint még ki kell állnunk." if hu else "We still have a mandatory stop."]
        if box.get("urgent") or box.get("stops"):
            return ["A tervezett tartalékkal nem elég a hatótáv." if hu else "Not enough range with our planned reserve."]
        if box.get("stops")==0 and not box.get("vePending"):
            return ["A becslés szerint kiérünk a célig." if hu else "Estimated range is enough to finish."]
    if key=="window":
        box=plan.get("box") or {}
        if box.get("target") and box["end"] >= (me.get("lap") or 0):
            return (["Boxablak",sorszam(box["start"]),"és "+sorszam(box["end"])+" kör között."]
                    if hu else ["Pit window, laps",str(box["start"]),"to "+str(box["end"])+"."])


def race(plan, tactical, lang, variant):
    """Select a brief, evidenced update on the existing automatic radio cadence."""
    hu=lang=="hu"
    for side in ("behind","ahead"):
        x=tactical.get(side) or {}
        if x.get("samples",3)>=2 and x.get("catch") is not None and 0<x["catch"]<=3 and x.get("gain",0)>.05:
            if side=="behind":
                lead=("A mögötted lévő közelít." if hu else "The car behind is closing.")
            else:
                lead=("Közeledsz az előtted lévőhöz." if hu else "You're catching the car ahead.")
            return [lead,("Körönként" if hu else "Gain per lap"),
                    f'{x["gain"]:.1f}'.replace(".","," if hu else ".")+(" másodperc." if hu else " seconds.")]
    trend=(plan.get("pace") or {}).get("trend")
    if trend is not None and .3<=abs(trend)<4:
        start=(("Az utolsó három tiszta körben","A korábbi három körhöz képest") if hu else
               ("Over the last three clean laps","Compared with the previous three laps"))[variant]
        return [start,("gyorsultál." if trend<0 else "lassultál.") if hu else
                ("your pace improved." if trend<0 else "your pace dropped."),
                f"{abs(trend):.1f}".replace(".","," if hu else ".")+(" másodperc körönként." if hu else " seconds per lap.")]


def clock_parts(value, lang):
    m=re.fullmatch(r"(?:(\d+):)?(\d{1,2})\.(\d{3})",value)
    if not m:
        return [value]
    mins,secs,ms=m.groups()
    hu=lang=="hu"
    prefix=[]
    if mins and int(mins):
        prefix=[(szam(int(mins),True)+" perc") if hu else mins+(" minute" if mins=="1" else " minutes")]
    return prefix+[(szam(int(secs))+" egész") if hu else str(int(secs))+" point"]+[
        szam(int(x)) if hu else "zero one two three four five six seven eight nine".split()[int(x)] for x in ms]


def fragments(m, lang):
    """Explicit grammar only. Keep urgent calls and free speech intact."""
    if m.get("kind") in ("flag","critical","spot","traffic","blue","dmg","pen","rc"):
        return []
    code=m.get("code")
    hu=lang=="hu"
    text=m.get(lang) or m["text"]
    if hu and code in ("lap","pb"):
        mat=re.search(r"(?:(\d+):)?(\d{1,2})\.(\d{3})(.*)",text)
        if mat:
            mins,secs,ms,tail=mat.groups()
            head=(szam(int(mins),True)+" perc " if mins and int(mins) else "")
            head+=szam(int(secs),True)+" másodperc"
            fraction=int(ms)
            out=[head+" és" if fraction else head+"."]
            if fraction:
                divisor,unit=(100,"tized") if fraction%100==0 else (10,"század") if fraction%10==0 else (1,"ezred")
                out.append(szam(fraction//divisor,True)+" "+unit+".")
            tail=tail.lstrip(", ").strip()
            if code=="pb":
                return out+["Új legjobb kör!"]
            delta=re.fullmatch(r"\+(\d+)[,.](\d) a legjobbhoz\.?",tail)
            if delta:
                seconds,tenths=map(int,delta.groups())
                units=[]
                if seconds:
                    units.append(szam(seconds,True)+" másodperc")
                if tenths:
                    units.append(szam(tenths,True)+" tized")
                tail=" és ".join(units)+" a hátrányod." if units else "Azonos tizeden belül."
            return out+([tail] if tail else [])
    if m.get("parts") and lang==m["lang"]:
        result=[]
        for x in m["parts"]:
            result.extend(clock_parts(x,lang))
        return result
    if code in ("lap","pb"):
        mat=re.search(r"((?:\d+:)?\d{1,2}\.\d{3})(.*)",text)
        if mat:
            intro=text[:mat.start()].strip()
            tail=mat[2].lstrip(", ").strip()
            return [intro]+clock_parts(mat[1],lang)+([tail] if tail and tail!="!" else [])
    if code in ("fuel_low","strat_veloss","pitloss"):
        match=re.search(r"\d+(?:[,.]\d+)?",text)
        if match:
            return [text[:match.start()].strip(),text[match.start():]]
    if code in ("rival_in","rival_out","rival_stint","rival_out_kor","strat_save","strat_fcy_info"):
        # Keep Hungarian inflections with the number by splitting after whole words.
        parts = re.split(r"(?<=, )(?=\S)",text)
        if len(parts)>1:
            return [x.strip() for x in parts]
    if code=="gaps":
        sep=", mögötted " if hu else ", behind "
        if sep in text:
            a,b=text.rstrip(".").split(sep,1)
            parts=[]
            for segment in (a,("Mögötted " if hu else "Behind ")+b+"."):
                match=re.match(r"^(Előtted|Mögötted|Ahead|Behind) (.+)$",segment)
                if not match or "–" in segment:
                    return []
                head,value=match.groups()
                parts.append(head)
                pieces=re.split(r" (?=\(rajtszám |\d+\.\d+ seconds)",value.rstrip("."))
                parts.extend(p.strip("()") for p in pieces)
            return parts
    if code=="lesson":
        mat=re.match(r"^(\d+\. kanyar\.|Turn \d+\.) (.+)$",text)
        if mat:
            return list(mat.groups())
    if code=="strat_window":
        mat=re.search(r"(\d+)\. és (\d+)\. kör között" if hu else r"laps (\d+) to (\d+)",text)
        if mat:
            a,b=mat.groups()
            return [text[:mat.start()].strip(),sorszam(int(a)) if hu else "laps "+a,
                    ("és "+sorszam(int(b))+" kör között.") if hu else "to "+b+".",
                    text[mat.end():].lstrip(". ")]
    return []
