"""Launch a muted local preview on a private port, test and shut down only this child."""
import json, os, subprocess, sys, tempfile, time, urllib.request, socket
import sqlite3, shutil
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.chdir(root)
with tempfile.TemporaryDirectory(dir=root) as tmp:
    env=dict(os.environ,RACEDESK_PREVIEW="1",RACEDESK_ADAT=tmp,TEMP=tmp,TMP=tmp)
    env.pop("RACEDESK_TELEPITES",None)
    env.pop("RACEDESK_LIVE_PROFILE",None)
    source=Path(os.environ["APPDATA"])/"RaceDesk-Engineer"/"archivum"
    target=Path(tmp)/"archivum"
    target.mkdir()
    with sqlite3.connect((source/"archivum.db").as_uri()+"?mode=ro",uri=True) as a, sqlite3.connect(target/"archivum.db") as b:
        a.backup(b)
    a.close()
    b.close()
    for sid in ("102","92","96","72"):
        shutil.copytree(source/"nyom"/sid,target/"nyom"/sid)
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=str(s.getsockname()[1])
    env["RACEDESK_TEST_PORT"]=port
    url="http://127.0.0.1:"+port
    process=subprocess.Popen([sys.executable,"-B","-u","pc/pitwall.py","--demo","--nincs-ablak","--port",port],env=env)
    try:
        for i in range(75):
            if process.poll() is not None:
                raise RuntimeError("Demo exited")
            try:
                with urllib.request.urlopen(url+"/edzo.json",timeout=1) as r:
                    data=json.load(r)
                if data.get("health",{}).get("demo") and data.get("brief"):
                    print(data["mode"], data["brief"]["code"])
                    break
            except OSError:
                pass
            time.sleep(.2)
        else:
            raise TimeoutError("Preview did not start")
        subprocess.run(["node","tests/brief.cjs"],env=env,check=True,timeout=80)
    finally:
        if process.poll() is None:
            try:
                with urllib.request.urlopen(url+"/leallit",data=b"{}",timeout=1):
                    pass
                process.wait(timeout=4)
            except (OSError,subprocess.TimeoutExpired):
                process.terminate()
                process.wait(timeout=4)
