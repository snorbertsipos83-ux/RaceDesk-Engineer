"""Only offline preview instances; never close another RaceDesk process."""
from pathlib import Path
import tempfile, os, sys, json, shutil, socket, subprocess, time, urllib.request, zipfile
base=Path(__file__).resolve().parents[1]
def run(root, demo):
    area=root/("Demoadat" if demo else "Tesztadat")
    dest=area/"RaceDesk-Engineer"
    dest.mkdir(parents=True,exist_ok=True)
    (dest/"beallitasok.json").write_text("{}")
    env=dict(os.environ,APPDATA=str(area),RACEDESK_PREVIEW="1",RACEDESK_LIVE_PROFILE="",RACEDESK_SNAPSHOT="" if demo else str(Path(os.environ["APPDATA"])/"RaceDesk-Engineer"))
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=str(s.getsockname()[1])
    url="http://127.0.0.1:"+port
    exe=root/"Program"/"RaceDesk-Engineer.exe"
    child=subprocess.Popen([str(exe),"--nincs-ablak","--port",port]+(["--demo"] if demo else []),env=env,cwd=root)
    def get(path):
        with urllib.request.urlopen(url+path,timeout=4) as r:
            return json.load(r)
    try:
        for i in range(60):
            if child.poll() is not None:
                raise RuntimeError("Unexpected exit "+str(child.returncode))
            try:
                status=get("/allapot.json")
                if status.get("ver")=="4.0.0" and (not demo or status.get("me")):
                    break
            except OSError:
                pass
            time.sleep(.25)
        else:
            raise TimeoutError("Version check failed")
        print(status.get("ver"),"demo" if demo else "LMU",bool(status.get("me")))
        if not demo:
            hist=get("/edzo/history")
            print("Sessions:",len(hist))
            assert any(r["id"]==102 for r in hist)
            print("Local audio:",len(list((dest/"hang").glob("*.mp3"))))
            time.sleep(3)
            live=get("/allapot.json")
            print("Alerts",get("/radio/library").get("safetyPack"))
            print("LMU input:",live.get("waiting","active"),live.get("game"),live.get("session",{}).get("track"))
            for item in [status,live]:
                print({k:item.get("diagnostics",{}).get(k) for k in ("demo","frames","hz","rejects")},item.get("session",{}).get("elapsed"),(item.get("me") or {}).get("lap"))
                print("Driver", (item.get("me") or {}).get("speed"),(item.get("engineer") or {}).get("mode"),(item.get("engineer") or {}).get("strategyError"),(item.get("engineer") or {}).get("llm"))
            training=get("/edzo.json")
            print("Trainer",training.get("error"),"sample age",(training.get("health") or {}).get("sampleAge"))
            assert not training.get("error")
            assert not str((live.get("engineer") or {}).get("llm","")).startswith("szabály-hiba")
            assert not (live.get("diagnostics") or {}).get("demo")
        assert not (status.get("engineer") or {}).get("hasKey")
    except Exception:
        for p in dest.glob("*.log"):
            lines=p.read_text(encoding="utf-8",errors="replace").splitlines()
            for line in lines[-12:]:
                if "Error" in line or "Traceback" in line or "File " in line:
                    print(line[:200])
        raise
    finally:
        if child.poll() is None:
            try:
                with urllib.request.urlopen(url+"/leallit",data=b"{}",timeout=1):
                    pass
                child.wait(timeout=4)
            except (OSError,subprocess.TimeoutExpired):
                child.terminate()
                child.wait(timeout=5)
with tempfile.TemporaryDirectory(dir=base) as tmp:
    root=Path(tmp)
    with zipfile.ZipFile(base/"RaceDesk-4.0.0-Windows.zip") as z:
        z.extractall(root)
    run(root,True)
    if "--live" in sys.argv:
        run(root,False)
