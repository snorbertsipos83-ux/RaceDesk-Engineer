import ctypes
import os
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import pitwall
import lmu_live as live
import edzo
from test_edzo import lap


class LiveProfile(unittest.TestCase):
    def test_isolated_credentials(self):
        with tempfile.TemporaryDirectory() as root, patch.object(pitwall,"adatmappa",return_value=root), patch.dict(os.environ,{}):
            path=Path(root)
            (path/"beallitasok.json").write_text(json.dumps(dict(anthropic_api_kulcs="secret1",elevenlabs_api_kulcs="secret2",elevenlabs_hang="voice")))
            b={}
            for demo,ready in [(False,False),(True,False),(False,True)]:
                if demo:
                    (path/"tudasbazis.md").write_text("Knowledge")
                os.environ["RACEDESK_LIVE_PROFILE"]=root
                keys=pitwall.preview_ai(b,demo)
                self.assertEqual(keys,("secret1","secret2") if ready else ("",""))
                self.assertNotIn("secret",json.dumps(b))
                self.assertEqual(b["radio_offline"],not ready)


class Player(unittest.TestCase):
    def test_native(self):
        buf=bytearray(1888)
        struct.pack_into("<iddi",buf,0,8,.01,672.,2)
        buf[745:750]=bytes([0,1,1,0,2])
        buf[750:754]=bytes([3,5,4,9])
        buf[767]=12
        struct.pack_into("<7f",buf,768,120,.7,63.,1.,2.,3.,4.)
        d=live.player(buf)
        self.assertTrue(d["absOn"] and d["tcOn"])
        self.assertEqual((d["tc"],d["slip"],d["ve"],d["ahead"],d["steps"]),(3,4,.63,3,12))
        buf[745]=9
        self.assertIsNone(live.player(buf))

    def test_live_pipeline(self):
        fd=pitwall.Feldolgozo(dict(jatek="lmu"))
        mem=pitwall.DemoMemoria()
        sc,tel=mem.olvas("allas"),mem.olvas("telemetria")
        vid=next(v.mID for v in sc.mVehicles if v.mIsPlayer)
        t=next(v for v in tel.mVehicles if v.mID==vid)
        buf=bytearray(1888)
        struct.pack_into("<iddi",buf,0,vid,.01,t.mElapsedTime,t.mLapNumber)
        struct.pack_into("<f",buf,776,.62)
        buf[745:749]=bytes([1,1,1,0])
        with tempfile.TemporaryDirectory() as folder,patch("pitwall.adatmappa",return_value=folder):
            fd.lmu=live.player(buf)
            state=fd.feldolgoz(sc,tel,False)
            self.assertTrue(state["me"]["systems"]["tcOn"])
            self.assertTrue(fd.invalid_lap)
            self.assertEqual(state["me"]["ve"],.62)
            fd.lmu=dict(fd.lmu,slot=vid+1)
            self.assertIsNone(fd.feldolgoz(sc,tel,False)["me"]["systems"])
            fd.lmu=dict(live.player(buf),elapsed=t.mElapsedTime-10)
            self.assertEqual(fd.feldolgoz(sc,tel,False)["me"]["ve"],-1)

    def test_incomplete_update(self):
        m=pitwall.MegosztottMemoria.__new__(pitwall.MegosztottMemoria)
        m.rejects=0
        data=ctypes.create_string_buffer(pitwall.VB+4)
        head=pitwall.rF2MappedBufferVersionBlock.from_buffer(data)
        head.mVersionUpdateBegin=1
        m.nezetek={"x":(ctypes.addressof(data),ctypes.c_int)}
        self.assertIsNone(m.olvas("x"))
        head.mVersionUpdateEnd=1
        self.assertEqual(m.olvas("x").value,0)
        self.assertEqual(m.rejects,1)

    def test_coach(self):
        rows=[lap(i) for i in range(1,5)]
        for r in rows:
            trace=[]
            for n in range(6000):
                trace.append(dict(t=n/100,d=n/3,absOn=1400<=n<1450,tcOn=1500<=n<1600,regen=20,str=.25,brk=25))
            r["trace"]=trace
        d=live.coaching(rows,[500,1500],2000)
        c=d["corners"][0]
        self.assertEqual((c["abs"],c["tc"],c["tcLaps"]),(.5,1,4))
        self.assertAlmostEqual(d["regenKJ"],1199.8)
        rows[-1]["trace"][0]["excluded"]={"1":["traffic"]}
        self.assertFalse(live.coaching(rows,[500],2000))

    def test_invalid_not_reference(self):
        trace=lap(1)["trace"]
        self.assertTrue(edzo.valid(trace,2000,60))
        trace[15]["invalid"]=True
        self.assertFalse(edzo.valid(trace,2000,60))

    def test_missing_and_gaps(self):
        self.assertFalse(live.effects(lap(1)["trace"],[500],2000))
        v=dict(t=0,d=500,absOn=True,tcOn=False,brk=0,str=0)
        self.assertFalse(live.effects([v,dict(v,t=2)],[500],2000))


class Service(unittest.TestCase):
    def setUp(self):
        self.box=dict(now=8,left=15,finish=22,target=10,stops=1,veRate=.04)
        self.me=dict(lap=8,fuel=12,fuelPerLap=3,ve=.2)
        self.raw=dict(pitStopTimes=dict(times=dict(FuelFillRate=4,FuelInsert=1,FuelRemove=1,FuelTimeConcurrent=1,
            virtualEnergyFillRate=.025,virtualEnergyInsert=0,virtualEnergyRemove=0,virtualEnergyTimeConcurrent=1,
            FourTireChange=12,FixAllDamage=30,FixTimeConcurrent=0)),pitStopLength=dict(timeInSeconds=20))
    def test_concurrent(self):
        d=live.service(self.raw,self.me,self.box)
        self.assertEqual((d["litres"],d["energy"],d["options"]["fill"],d["options"]["tyres"],d["options"]["repair"]),(33.9,41.2,16.5,16.5,30))
        self.assertEqual(d["breakEven"]["repair"],1.125)
        self.assertEqual(d["game"],20)
        self.raw["pitStopTimes"]["times"].update(virtualEnergyTimeConcurrent=0,FuelTimeConcurrent=0)
        self.assertGreater(live.service(self.raw,self.me,self.box)["options"]["fill"],26)

    def test_missing_and_multiple(self):
        self.assertEqual(live.service({},self.me,self.box)["options"],{})
        self.assertEqual(live.service(self.raw,self.me,dict(self.box,stops=2))["options"],{})
        self.assertEqual(live.service(self.raw,self.me,dict(self.box,now=1))["options"],{})
        self.assertFalse(live.selected([dict(name="X",currentSetting=-1,settings=[{"text":"bad"}])]))

    def test_menu(self):
        menu=[dict(name=k,currentSetting=0,settings=[dict(text=v)]) for k,v in
              [("FUEL:","12 L"),("VIRTUAL ENERGY:","20% 5 laps"),("REPLACE BRAKES:","Yes")]]
        result=live.service(self.raw,self.me,self.box,menu)
        self.assertEqual(set(result["warnings"]),{"brakes","energy","fuel"})


class Requests(unittest.TestCase):
    def test_adaptive(self):
        fd=pitwall.Feldolgozo({})
        fd.serules_menet=("A",1)
        fd.rest_box=False
        fd.rest_has_ve=True
        paths=[]
        def fetch(path,timeout):
            paths.append(path)
            return {"virtualEnergy":.2} if path.endswith("usage") else {"ok":True}
        with tempfile.TemporaryDirectory() as folder,patch("pitwall.adatmappa",return_value=folder),patch("pitwall.rest_json",side_effect=fetch),patch("pitwall.time.monotonic") as clock:
            for i in range(240):
                fd.rest_beat=clock.return_value=100+i/4
                pitwall.rest_tick(fd)
            # 12 alaplekérdezés, plusz percenként 6 boxidő-becslés és 1 gumikészlet: ennél sűrűbben nem terheljük a játékot
            self.assertEqual(sum("pitstop-estimate" in p for p in paths),6)
            self.assertEqual(sum("TireManagement" in p for p in paths),1)
            self.assertEqual(len(paths),19)
            self.assertFalse(any("usage" in p for p in paths))
            self.assertEqual(fd.poll.stats()["rpm"],19)
            clock.return_value=200
            pitwall.rest_tick(fd)
            self.assertEqual(len(paths),19)
            fd.rest_has_ve=False
            fd.rest_beat=200
            pitwall.rest_tick(fd)
            self.assertEqual(fd.ve,.2)
            fd.setup_check.set()
            pitwall.rest_tick(fd)
            self.assertEqual(paths.count("/rest/garage/setup"),1)
            fd.beall["jatek"]="gt7"
            clock.return_value=201
            before=len(paths)
            pitwall.rest_tick(fd)
            self.assertEqual(len(paths),before)

    def test_failed(self):
        p=live.Poll()
        def fail():
            raise TimeoutError()
        with patch("time.monotonic") as clock:
            for i in range(60):
                clock.return_value=i
                p.request("test",1,fail)
        self.assertEqual(p.failed,5)
        self.assertIsNone(pitwall.ve_kereso(dict(virtualEnergyFillRate=.02)))
        self.assertEqual(pitwall.ve_kereso(dict(currentVirtualEnergy=92)),.92)
