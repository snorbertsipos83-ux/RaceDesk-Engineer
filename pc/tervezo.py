"""Helyi mérnöki elemzés. A javaslatok nem változtatják meg az autó beállításait."""
import math
from statistics import median

import strategia
import taktika


def leintes(st, auto, ido, tempo):
    """Hány másodperc múlva intik le a futamot: az első helyen álló autó az idő lejárta után még befejezi a körét.
    Ha te vezetsz, vagy az első autó tempója nem ismert, a hátralévő idő marad."""
    elso = next((c for c in st.get("cars") or [] if c.get("pos") == 1), None)
    if not elso or elso.get("me") or elso.get("id") is not None and elso.get("id") == auto.get("id") or elso.get("inPit"):
        return ido
    L, d = st.get("trackLen") or 0, elso.get("lapDist")
    k = [v for v in (elso.get("last"), elso.get("best")) if isinstance(v, (int, float)) and math.isfinite(v) and .6 * tempo < v < 1.15 * tempo]
    if not L or not k or not isinstance(d, (int, float)) or not math.isfinite(d):
        return ido
    t = min(1, max(0, d / L))
    return max(ido, (math.ceil(ido / k[0] + t) - t) * k[0])


def boxterv(st, auto, tempo, ve_kor, gumi_kor=None):
    """A legkevesebb megállással számol, majd egyenletes etapokat keres."""
    ses, me = st["session"], st["me"]
    if ses.get("name") != "VERSENY" or auto.get("inPit"):
        return None
    if any(v is not None and (not isinstance(v, (int,float)) or not math.isfinite(v)) for v in
           (st.get("trackLen"), auto.get("lapDist"), auto.get("laps"), ses.get("timeLeft"), ses.get("maxLaps"),
            me.get("fuel"), me.get("fuelPerLap"), me.get("ve"), ve_kor, tempo)):
        return None
    if me.get("fuel") is None or me["fuel"] < 0 or (me.get("fuelPerLap") or 0) <= 0:
        return None
    hossz = st.get("trackLen") or 0
    tort = min(1, max(0, (auto.get("lapDist") or 0) / hossz)) if hossz > 0 else 0
    akt = (auto.get("laps") or 0) + 1
    ido = ses.get("timeLeft")
    if ido == 0 or (ido and ido > 0 and not (tempo and tempo > 0)):
        return None
    if ido and ido > 0:
        kor = max(1, math.ceil(leintes(st, auto, ido, tempo) / tempo + tort - 1e-9))
    elif ses.get("maxLaps"):
        kor = ses["maxLaps"] - akt + 1
    else:
        return None
    er = strategia.eroforras(me, ve_kor)
    tav, tank = er["kor"], er["tank_kor"]
    if not 0 < kor < 10000 or tav is None or tav < 0 or hossz <= 0:
        return None
    # A célhoz 0,3 kör tartalékot hagyunk. A boxot csak egész kör végén érjük el.
    elso = math.floor(tav + tort - 0.3 + 1e-8)
    terv = dict(range=round(tav, 2), left=round(kor-tort, 2), ve=er["korlat"] != "üzemanyag",
                now=akt, margin=round(tav-kor+tort, 2))
    terv.update(veRate=ve_kor,reserve=0.3, resource="ve" if terv["ve"] else "fuel",
                vePending=me.get("ve") is not None and me["ve"] >= 0 and not (ve_kor and ve_kor>0))
    mandatory = st.get("requiredStops")
    terv.update(mandatory=mandatory, finish=akt+kor-1, capacity=math.floor(tank-.3+1e-8) if tank else None)
    if mandatory is not None and (type(mandatory) is not int or mandatory < 0 or mandatory >= kor):
        return dict(terv, unknown=True, rulesConflict=True)
    if elso >= kor:
        if not mandatory:
            return dict(terv, stops=0)
        return dict(terv,stops=mandatory,start=akt,end=akt+kor-mandatory-1,
                    target=akt+max(1,kor//(mandatory+1))-1,requiredOnly=True)
    if elso < 1:
        return dict(terv, urgent=True)
    cap = me.get("fuelCap")
    if not isinstance(cap,(float,int)) or not math.isfinite(cap) or cap <= 0:
        return dict(terv, unknown=True, capacity=None)
    if not tank or tank < 1.3:
        return dict(terv, unknown=True)
    kap = math.floor(tank-0.3+1e-8)
    need = math.ceil((kor-elso)/kap)
    db = max(need,mandatory or 0)
    elso = min(elso,kor-db)
    if elso < 1:
        return dict(terv, unknown=True, rulesConflict=True)
    if not mandatory and not terv["vePending"]:
        terv["savePct"] = strategia.sporolas(kor-tort+.3,tav,db)
    kezd = max(1, kor-db*kap)
    ideal = min(elso, max(kezd, round((kor-tort)/(db+1)+tort)))
    if gumi_kor is not None:
        ideal = min(ideal, max(kezd, math.floor(gumi_kor+tort)))
    return dict(terv, stops=db, start=akt+kezd-1, end=akt+elso-1, target=akt+ideal-1,
                tyreEarly=gumi_kor is not None and gumi_kor+tort < kezd)


def gumik(korok):
    """Csak három egymást követő, azonos etapon belüli mérésből extrapolál."""
    m = korok[-3:]
    if len(m)<3 or any(k.get("box") or k.get("excluded") or not k.get("ido_s") for k in m):
        return None
    if any(b["kor"] != a["kor"]+1 for a,b in zip(m,m[1:])):
        return None
    jeloltek = []
    for i, sor in enumerate(zip(*(k.get("kopas") or [] for k in m))):
        if not all(isinstance(v,(float,int)) and 0 < v <= 1 for v in sor):
            continue
        a,b,c = sor
        if a >= b >= c and 0.002 <= a-c <= 0.3:
            jeloltek.append((max(0,(c-0.4)*2/(a-c)), i, c))
    if jeloltek:
        kor,i,c = min(jeloltek)
        return dict(wheel=i, laps=round(kor,1), percent=round(100*c))


def beallitas(korok, fokusz):
    """Futófelület közepe a két váll átlagához képest. Csak ismétlődő eltérés."""
    m=korok[-3:]
    if len(m)<3 or any(k.get("box") or k.get("excluded") or not k.get("ido_s") for k in m):
        return None
    # Különböző keverékeket, setupokat és eltérő körülményeket ne átlagoljunk.
    if any(k.get("compound") != m[0].get("compound") or
           k.get("setupKey") != m[0].get("setupKey") or k.get("wetSetup") for k in m):
        return None
    track = [k.get("setupTrack") for k in m if k.get("setupTrack") is not None]
    if track and (len(track)!=3 or max(track)-min(track)>3):
        return None
    meres=[]
    for i,sor in enumerate(zip(*(k.get("gumi_hok_BE_JE_BH_JH") or [] for k in m))):
        kul=[]
        for t in sor:
            if t and len(t)==3 and all(isinstance(v,(float,int)) and 30<v<160 for v in t):
                kul.append(t[1]-(t[0]+t[2])/2)
        if len(kul)==3 and (min(kul)>=4 or max(kul)<=-4):
            meres.append((abs(median(kul)),i,median(kul)))
    if meres:
        _,i,d=max(meres)
        pressures = [(k.get("nyomas") or [])[i] for k in m if len(k.get("nyomas") or [])>i]
        result = dict(wheel=i, delta=round(d,1))
        if len(pressures)==3 and all(isinstance(v,(float,int)) and 50<v<400 for v in pressures):
            if max(pressures)-min(pressures)>5:
                return None
            result["pressureKPa"] = round(median(pressures),1)
        return result
    # Többször késői gázadás és lassabb kijárat esetén összehasonlító próba.
    if fokusz and fokusz["traction"]>=2:
        return dict(tc=True)


def kanyarok(elemzesek):
    csoport={}
    for elem in elemzesek[-5:]:
        for k in elem["kanyarok"]:
            if (k.get("ido_kul") or 0)>=0.08:
                csoport.setdefault(k["kanyar"],[]).append(k)
    ki=[]
    for i,sor in csoport.items():
        k=sor[-1]
        ki.append(dict(name=k.get("nev") or f"T{i}", count=len(sor),
                       loss=round(median(x["ido_kul"] for x in sor),3),
                       hu=k.get("ok_hu"), en=k.get("ok_en"),
                       traction=sum((x.get("gaz_kul_m") or 0)>=10 and (x.get("kijarat_kul") or 0)<=-4 for x in sor)))
    return sorted(ki,key=lambda x:x["count"]*x["loss"],reverse=True)[:3]


def elozo(archiv, palya, auto, sid):
    if not palya or not auto:
        return []
    with archiv.lock:
        rows=archiv.db.execute("""SELECT k.ido FROM korok k JOIN szakaszok s ON s.id=k.szakasz_id
            WHERE s.palya=? AND s.auto=? AND s.id<>? AND k.ervenyes=1 AND k.box=0 AND k.ido>0
            ORDER BY s.kezd DESC,k.kor DESC LIMIT 30""",(palya,auto,sid)).fetchall()
    return [r[0] for r in rows]


def elemzes(st, auto, korok, ve, regi, edzes):
    tiszta=[k["ido_s"] for k in korok if k.get("ido_s") and not k.get("box") and not k.get("excluded")]
    me=st["me"]
    tempo=median(tiszta[-5:]) if tiszta else me.get("best") or me.get("lastLap")
    gumi=None if auto.get("inPit") else gumik(korok)
    if gumi:
        live=me.get("tyres") or []
        if gumi["wheel"] < len(live):
            wear=live[gumi["wheel"]].get("wear")
            if wear is not None and wear*100 > gumi["percent"]+3:
                gumi=None
    fokusz=kanyarok(edzes)
    hiba=[]
    if not (me.get("fuelPerLap") or 0)>0:
        hiba.append("fuel")
    tyres=me.get("tyres") or []
    if len(tyres)!=4 or any(t.get("wear") is None or not any(t.get("temps") or []) for t in tyres):
        hiba.append("tyres")
    if not (st.get("trackLen") or 0)>0:
        hiba.append("track")
    if not tempo:
        hiba.append("pace")
    if regi is None:
        hiba.append("archive")
    p=dict(n=len(tiszta), history=len(regi or []))
    recent=[]
    for k in reversed(korok[-6:]):
        if k.get("box") or k.get("excluded") or not k.get("ido_s"):
            break
        recent.append(k)
    p["recent"]=len(recent)
    if len(recent)>=3:
        times=[r["ido_s"] for r in recent]
        tempo=median(times)
        p["scatter"]=round(median(abs(t-tempo) for t in times),3)
        sectors=[(r["s1"],r["s2"],r["ido_s"]-r["s1"]-r["s2"]) for r in recent
                 if (r.get("s1") or 0)>0 and (r.get("s2") or 0)>0 and r["ido_s"]>r["s1"]+r["s2"]]
        if len(sectors)>=3:
            p["splits"]=[round(median(x),3) for x in zip(*sectors)]
    if tiszta:
        p.update(best=min(tiszta),pace=round(tempo,3))
    if regi:
        p.update(pb=min(regi),base=round(median(regi),3))
    if len(tiszta)>=3 and len(regi or [])>=3:
        p["delta"]=round(tempo-median(regi),3)
    if len(tiszta)>=6:
        p["trend"]=round(median(tiszta[-3:])-median(tiszta[-6:-3]),3)
    box=boxterv(st,auto,tempo,median(ve[-3:]) if ve else None,gumi["laps"] if gumi else None)
    if box:
        service=[k["allas_s"] for k in korok if (k.get("allas_s") or 0)>3]
        box["service"]=service[-1] if service else None
    age=0
    for lap in reversed(korok):
        if lap.get("box"):
            break
        age+=1
    return dict(drift=taktika.pace_drift(korok),age=age,pace=p, tyres=gumi, setup=beallitas(korok,fokusz[0] if fokusz else None),
                corners=fokusz, samples=len(edzes), box=box, issues=hiba)
