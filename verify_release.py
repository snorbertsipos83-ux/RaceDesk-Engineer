from pathlib import Path
import tempfile,subprocess,os,time,urllib.request,json,sys,shutil,re,socket
sys.path.insert(0,"telepito")
import app_csomag
dst=Path("pc/dist/RaceDesk-Engineer").resolve()
assert {p.name for p in dst.iterdir()}<={"_internal","RaceDesk-Engineer.exe","app"}
for src in app_csomag.app_fajlok("pc"):
    out=dst/"app"/src
    out.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(Path("pc")/src,out)
assert set(app_csomag.app_fajlok("pc"))=={p.relative_to(dst/"app").as_posix() for p in (dst/"app").rglob("*") if p.is_file()}
for p in dst.rglob("*"):
    if p.is_file():
        assert p.suffix.lower() not in (".sqlite",".sqlite3",".db",".log",".env",".jsonl",".key",".pem") and p.name.lower()!="beallitasok.json",p
        if p.suffix in (".html",".py",".json",".md"):
            assert not re.search(rb'sk-ant-[a-zA-Z0-9_-]{20,}|sk_[a-f0-9]{32,}|C:\\Users\\snorb\\',p.read_bytes(),re.I),p
        if p.suffix==".html":
            for script in re.findall(r'<script[^>]*>(.*?)</script>',p.read_text("utf8"),re.S):
                subprocess.run(["node","--check"],input=script.encode("utf8"),check=True)
print("approved files",len(app_csomag.app_fajlok("pc")),flush=True)
with tempfile.TemporaryDirectory() as d:
    env={k:v for k,v in os.environ.items() if not k.startswith(("ANTHROPIC","ELEVENLABS","RACEDESK","PYTHON"))}
    env.update(APPDATA=d,LOCALAPPDATA=d,USERPROFILE=d)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    url="http://127.0.0.1:"+str(port)
    def get(path,b=None):
        req=urllib.request.Request(url+path,data=json.dumps(b).encode() if b else None,headers={"Sec-Fetch-Site":"same-origin","Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=3) as r:return json.load(r)
    proc=subprocess.Popen([str(dst/"RaceDesk-Engineer.exe"),"--demo","--nincs-ablak","--port",str(port)],cwd=d,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for i in range(25):
            try:
                j=get("/helyi");break
            except OSError:
                if proc.poll()!=None:break
                time.sleep(.3)
        else:raise RuntimeError("timeout")
        assert j["verzio"]==re.search(r'^VERZIO = "([^"]+)"',Path("pc/pitwall.py").read_text("utf8"),re.M)[1] and not any(j[k] for k in ("kulcs_anthropic","kulcs_eleven","udvozles_kesz"))
        assert get("/allapot.json")
        a=get("/radio/library")
        assert a["lapPack"]["total"]==120 and a["demo"]
        assert get("/beallitas",dict(udvozles_kesz=True))["ok"]
        assert get("/helyi")["udvozles_kesz"]
        print("DEMO OK",j["verzio"],a["lapPack"]["total"],a["safetyPack"]["total"],flush=True)
    except:
        for p in Path(d).rglob("*.log"):print(p.name,p.read_text("utf8",errors="ignore")[-700:])
        raise
    finally:
        if proc.poll() is None:proc.terminate()
        proc.wait(timeout=10)
