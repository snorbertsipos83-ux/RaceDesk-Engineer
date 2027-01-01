"""RaceDesk Live: private-LAN, read-only WebSocket adapter."""
import argparse, asyncio, datetime, ipaddress, json, math, os, secrets, socket, ssl
import tempfile, threading, time
from pathlib import Path
import qrcode
import cloud
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

LAN = [ipaddress.ip_network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
def local(ip):
    return any(ipaddress.ip_address(ip) in net for net in LAN)

def addresses():
    ips = socket.gethostbyname_ex(socket.gethostname())[2]
    return list(dict.fromkeys(x for x in ips if local(x)))

def pick(data, names):
    if not isinstance(data, dict): return {}
    out = {}
    for k in names.split():
        v = data.get(k)
        if isinstance(v, str): out[k] = v[:100]
        elif isinstance(v, (int,float)) and math.isfinite(v): out[k] = v
    return out

def vehicle_index(data):
    if isinstance(data, dict):
        data = data.get("standings") or data.get("vehicles") or data.get("entries")
    if not isinstance(data,list): return {}
    result = {}
    for item in data:
        if not isinstance(item,dict): continue
        slot = item.get("slotID",item.get("slotId",item.get("id")))
        if not str(slot).isascii() or not str(slot).isdigit() or len(str(slot))>10: continue
        fields = [str(item.get(k) or "").replace(chr(92),"/").split("/")[-1][:100]
                  for k in ("vehicleName","vehicleFilename","vehicleModel","manufacturer")]
        number = str(item.get("carNumber") or item.get("vehicleNumber") or item.get("number") or "").strip().lstrip("#")
        result[int(slot)] = ("" if number=="397" else number, " ".join(fields).strip())
    return result

def read_grid():
    import http.client
    import lmu_cars
    import liveries
    import tyre_feed
    import preview_cache
    try:
        data, details = lmu_cars.live()
        compounds=tyre_feed.read()
        index = vehicle_index(data)
        for slot, info in details.items():
            if slot in index:
                try:
                    liveries.attach(info)
                    preview_cache.attach(info,lmu_cars.ROOT)
                except (OSError,ValueError,liveries.Image.DecompressionBombError):
                    pass
                info["compound"]=compounds.get(slot)
                index[slot] = (info["num"], info["model"] or index[slot][1], info)
        return index
    except (OSError,ValueError,TypeError,KeyError,http.client.HTTPException):
        return {}

def snapshot(raw,grid=None):
    d = json.loads(raw)
    if not isinstance(d,dict) or not isinstance(d.get("cars"),list) or "waiting" in d:
        return '{"state":"waiting"}'
    if d.get("demo") or (d.get("diagnostics") or {}).get("demo"): grid = {}
    cars = []
    for c in d["cars"][:180]:
        row = pick(c, "id cls num name team me pos classPos laps last best ls1 ls2 ls3 gap lapsBehind int inPit pits penalties finishStatus x z")
        if type(row.get("id")) != int: continue
        row["num"] = str(row.get("num",""))
        record=(grid or {}).get(row["id"],("",""))
        num,model=record[:2]
        current=row["num"].strip().lstrip("#")
        if num and current.isdigit() and current != "397" and num.lstrip("0")!=current.lstrip("0"):
            model=""
        else:
            if num: row["num"]=num
            if len(record)>2:
                info=record[2]
                if info.get("compound"):
                    row["compound"]=info["compound"]
                row.update(carId=info["carId"], paintKey=info["paintKey"],
                           previewKey=info["carId"] if info["matched"] else "",
                           lmuModel=info["model"], lmuVariant=info["variant"])
                if "customKey" in info:
                    # Build 1.1 (3) recognizes exact, locally catalogued pictures by this prefix.
                    row.update(previewKey=info["customKey"],paintKey="catalog:"+info["customKey"],
                               liveryId=info["paintKey"])
        if row.get("me") and isinstance(d.get("me"),dict):
            model=str(d["me"].get("model") or "")+" "+model
        row["vehicle"]=(str(c.get("model") or c.get("vehicleName") or "")+" "+model).strip()[:320]
        cars.append(row)
    s = pick(d.get("session"), "name track elapsed timeLeft flag air trackTemp rain")
    player = d.get("me") or {}
    me = pick(player, "fuel fuelPerLap speed gear rpm")
    if isinstance(player,dict) and isinstance(player.get("tyres"),list):
        me["tyres"] = [pick(t,"compound") for t in player["tyres"][:4]]
    demo = bool((d.get("diagnostics") or {}).get("demo") or d.get("demo"))
    return json.dumps(dict(state="demo" if demo else "live",session=s,cars=cars,me=me),
                      separators=(",",":"),allow_nan=False)

def certificate(ip):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "RaceDesk Live")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now-datetime.timedelta(minutes=5)).not_valid_after(now+datetime.timedelta(days=7))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip))]),False)
        .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]),False)
        .sign(key,hashes.SHA256()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"session.pem"
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption())+cert.public_bytes(serialization.Encoding.PEM))
        ctx.load_cert_chain(path)
    return ctx,cert.fingerprint(hashes.SHA256()).hex()

class Bridge:
    def __init__(self,ip,port=8766,source=8765,*,cloud_only=False):
        self.grid={}
        self.lmu_running=None
        self.cloud_keys=None
        self.cloud="Helyi mód"
        self.ip,self.port,self.source=ip,port,source
        self.ctx,self.pin=(None,"") if cloud_only else certificate(ip)
        self.token=secrets.token_urlsafe(32)
        self.latest,self.stamp,self.clients,self.status='{"state":"offline"}',0,0,""
    def pairing(self):
        return f"rdl1|{self.ip}|{self.port}|{self.pin}|{self.token}"
    async def read_engineer(self):
        while True:
            try:
                async with connect(f"ws://127.0.0.1:{self.source}/ws",proxy=None,compression=None,
                                   open_timeout=4,close_timeout=1,ping_interval=None,max_size=16*1024*1024) as ws:
                    while True:
                        raw=await asyncio.wait_for(ws.recv(),8)
                        if time.monotonic()-self.stamp < .15: continue
                        self.latest='{"state":"idle"}' if self.lmu_running is False else snapshot(raw,self.grid)
                        self.stamp=time.monotonic()
                        self.status="Engineer kapcsolódva"
            except Exception:
                self.stamp=0
                self.status="Várakozás az Engineerre"
                await asyncio.sleep(2)
    async def stream(self,ws):
        if ws.request.path!="/live" or not secrets.compare_digest(
            ws.request.headers.get("Authorization","").encode(),("Bearer "+self.token).encode()):
            return await ws.close(1008,"Pair again")
        self.clients+=1
        import lmu_cars
        sent=set()
        try:
            while True:
                frame=self.latest if time.monotonic()-self.stamp<4 else '{"state":"offline"}'
                await ws.send(frame)
                for car in json.loads(frame).get("cars",[]):
                    key=car.get("previewKey")
                    record=self.grid.get(car["id"])
                    if not key or key in sent or not record or len(record)<3:
                        continue
                    info=record[2]
                    if key!=info.get("customKey",info["carId"]): continue
                    packet=info.get("customPacket") or await asyncio.to_thread(lmu_cars.preview,key,info["vehicleFilename"])
                    if packet:
                        await ws.send(packet)
                        sent.add(key)
                        break
                    sent.add(key)
                await asyncio.sleep(.25)
        except ConnectionClosed: pass
        finally: self.clients-=1
    async def run(self,stop):
        if not self.cloud_keys and self.ctx is None:
            raise RuntimeError("Local TLS unavailable")
        from contextlib import nullcontext
        listener=nullcontext() if self.cloud_keys else serve(self.stream,self.ip,self.port,ssl=self.ctx,origins=[None],
                         max_size=2048,compression=None,close_timeout=1)
        async with listener:
            tasks=[asyncio.create_task(self.read_engineer())]
            if self.cloud_keys:tasks.append(asyncio.create_task(cloud.relay(self,self.cloud_keys[0])))
            try:
                while not stop.is_set():
                    try:
                        if os.name=="nt":
                            import psutil
                            self.lmu_running=await asyncio.to_thread(lambda:any((p.info["name"] or "").lower()=="le mans ultimate.exe" for p in psutil.process_iter(["name"])))
                        self.grid={} if self.lmu_running is False else await asyncio.to_thread(read_grid)
                    except Exception:
                        self.grid={}
                    for _ in range(16):
                        if stop.is_set(): break
                        await asyncio.sleep(.25)
            finally:
                for task in tasks:task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)

def main():
    import tkinter as tk
    from tkinter import ttk
    from PIL import ImageTk
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",type=int,default=8765)
    args=parser.parse_args()
    root=tk.Tk()
    root.title("RaceDesk Live • PC • 10")
    root.configure(bg="#09172a")
    def label(t,n=11,c="white"):
        widget=tk.Label(root,text=t,font=("Segoe UI",n),fg=c,bg="#09172a")
        widget.pack(padx=22,pady=5)
        return widget
    label("RACEDESK   /   LIVE",19,"#38ebdb")
    hint=label("1. Indítsd el a RaceDesk Engineert.\n2. Válaszd az iPhone-nal közös hálózatot.")
    ips=addresses()
    box=ttk.Combobox(root,values=ips,state="readonly")
    box.pack(pady=5)
    if ips: box.current(0)
    keys=cloud.keys()
    online=tk.BooleanVar(value=bool(keys))
    qr=label("")
    status=label("Nincs helyi IPv4-cím." if not ips else "Kapcsolódás…",11,"#74e6e2")
    label("3. Olvasd be a kódot a RaceDesk Live appban.\nA felhős QR-kód tartós hozzáférést ad. Ne oszd meg!",10)
    active=[]
    import liveries
    ttk.Button(root,text="Egyedi festések…",command=lambda: liveries.dialog(root,active[0][0].grid if active else {})).pack(pady=8)
    def change(event=None):
        hint.configure(text="Indítsd el a RaceDesk Engineert.\nCloudflare módban mobilinternet is használható." if online.get() else "Indítsd el a RaceDesk Engineert.\nVálaszd az iPhone-nal közös hálózatot.")
        box.configure(state="disabled" if online.get() else "readonly")
        if not box.get() and not online.get(): return
        if active: active.pop()[1].set()
        b=Bridge(box.get() or '127.0.0.1')
        if online.get():
            b.cloud_keys=keys
            b.cloud="Cloudflare • kapcsolódás…"
        stop=threading.Event()
        active.append((b,stop))
        code=qrcode.QRCode(box_size=5,border=4)
        code.add_data(cloud.invite(keys[0]) if b.cloud_keys else b.pairing())
        img=ImageTk.PhotoImage(code.make_image().convert('RGB'))
        qr.configure(image=img);qr.image=img
        def start():
            try: asyncio.run(b.run(stop))
            except Exception as e:
                b.status=f"Indítási hiba ({type(e).__name__})"
                if b.cloud_keys:b.cloud="Cloudflare • leállt"
                elif isinstance(e,OSError):b.status+=" • Ellenőrizd a címet és a 8766-os portot."
        threading.Thread(target=start,daemon=True).start()
    def update():
        if active:
            b=active[0][0]
            status.configure(text=f"{b.status}  •  {b.cloud}" if b.cloud_keys else f"{b.status}  •  {b.clients} telefon")
        root.after(500,update)
    if keys:
        ttk.Checkbutton(root,text="Cloudflare • iPhone 1.1 (9+)   /   kikapcsolva helyi QR",variable=online,command=change).pack(pady=5)
    box.bind("<<ComboboxSelected>>",change)
    change();update();root.mainloop()
    if active: active[0][1].set()
if __name__=="__main__": main()
