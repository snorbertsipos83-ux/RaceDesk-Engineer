"""Private relay. Only the local Windows user can unlock provisioned keys."""
import asyncio, ctypes, json, os, time
from pathlib import Path
from websockets.asyncio.client import connect

HOST="racedesk-live.lmulivetiming.workers.dev"

def credential(role):
    class Blob(ctypes.Structure):
        _fields_=[("size",ctypes.c_uint32),("data",ctypes.c_void_p)]
    raw=(Path(os.environ["LOCALAPPDATA"])/"RaceDeskLive"/(role+".dat")).read_bytes()
    buf=ctypes.create_string_buffer(raw)
    src=Blob(len(raw),ctypes.addressof(buf))
    dst=Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)):
        raise OSError("Profile mismatch")
    try:
        if dst.size!=32: raise ValueError("Invalid pairing")
        return ctypes.string_at(dst.data,dst.size).hex()
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))

def member_path():
    return Path(os.environ["LOCALAPPDATA"])/"RaceDeskLive"/"publisher.dat"

def join(code):
    import re,secrets,http.client
    if not re.fullmatch("[0-9a-f]{32}",code) or keys():raise ValueError("Invalid invitation")
    raw=secrets.token_bytes(32)
    class Blob(ctypes.Structure):
        _fields_=[("size",ctypes.c_uint32),("data",ctypes.c_void_p)]
    buf=ctypes.create_string_buffer(raw)
    src=Blob(len(raw),ctypes.addressof(buf))
    dst=Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)):
        raise OSError("Profile unavailable")
    try:protected=ctypes.string_at(dst.data,dst.size)
    finally:ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))
    dest=member_path()
    dest.parent.mkdir(parents=True,exist_ok=True)
    c=http.client.HTTPSConnection(HOST,timeout=8)
    try:
        c.request("POST","/pc-join",headers={"Authorization":"Bearer "+raw.hex(),"X-Invite":code,"User-Agent":"RaceDeskLive/14"})
        if c.getresponse().status!=204:raise ValueError("Invalid invitation")
        with dest.open("xb") as file:file.write(protected)
    finally:c.close()

def keys():
    if os.name!="nt":return None
    try:return (credential("pc"),"admin")
    except (OSError,ValueError,KeyError):
        try:return (credential("publisher"),"guest")
        except (OSError,ValueError,KeyError):return None

def manage(token,action):
    import http.client, re
    headers={"Authorization":"Bearer "+token,"User-Agent":"RaceDeskLive/12"}
    if re.fullmatch("revoke:[0-9a-f]{16}",action):
        headers["X-Device"]=action[7:]
        action="revoke"
    elif re.fullmatch("approve:[0-9]{8}",action):
        headers["X-Pin"]=action[8:]
        action="approve"
    elif re.fullmatch("pc-remove:[0-9a-f]{16}",action):
        headers["X-Device"]=action[10:]
        action="pc-remove"
    elif action not in ("devices","invite","pin","pc-invite","pc-list","pc-leave"):
        raise ValueError("Invalid request")
    c=http.client.HTTPSConnection(HOST,timeout=6)
    try:
        c.request("GET" if action in ("devices","pc-list") else "POST","/"+action,headers=headers)
        r=c.getresponse()
        if r.status!=200:raise OSError("Pairing unavailable")
        return json.loads(r.read(65536))
    finally:c.close()

def invite(token):
    import re
    value=manage(token,"invite").get("code","")
    if not re.fullmatch("[0-9a-f]{64}",value):raise ValueError("Missing code")
    return "rdl3|"+value

def public_frame(raw):
    f=json.loads(raw)
    if f.get("state")=="idle":return '{"state":"idle"}'
    if f.get("state")!="live":
        return '{"state":"waiting"}' if f.get("state")=="waiting" else '{"state":"offline"}'
    f.pop("me",None)
    for car in f.get("cars",[]):
        for k in ("x","z","paintKey","lmuVariant","liveryId"):
            car.pop(k,None)
    return json.dumps(f,ensure_ascii=False,separators=(",",":"),allow_nan=False)

def incremental(previous,frame,full):
    cars=frame.get("cars",[])
    if not previous or frame.get("state")!="live" or len(previous)!=len(cars):return full
    changes=[]
    for i,(before,after) in enumerate(zip(previous,cars)):
        if before.get("id")!=after.get("id") or before.keys()!=after.keys():return full
        diff={k:v for k,v in after.items() if v!=before[k]}
        if diff:
            diff["i"]=i
            changes.append(diff)
    delta=json.dumps(dict(state="delta",session=frame.get("session"),changes=changes),
                     separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return delta if len(delta)<len(full) else full

async def relay(b,token):
    import lmu_cars
    while True:
        try:
            async with connect("wss://"+HOST+"/pc",additional_headers={"Authorization":"Bearer "+token},
                               open_timeout=10,close_timeout=2,max_size=8192,compression=None,proxy=None) as ws:
                b.cloud="Cloudflare • online"
                sent=set()
                wanted=set()
                mode="idle"
                last=base=0
                signature=previous=prior=None
                while True:
                    try:
                        msg=await asyncio.wait_for(ws.recv(),.5)
                        if msg in ("join","view","idle"):
                            mode=msg
                            if mode=="join":sent.clear()
                            if mode=="idle":wanted.clear()
                            previous=signature=None
                        elif isinstance(msg,str) and msg.startswith("pics:"):
                            if len(wanted)<120:wanted.update(msg[5:].split(",")[:104])
                        elif msg=="reset":previous=signature=None
                    except asyncio.TimeoutError:pass
                    now=time.monotonic()
                    data=public_frame(b.latest) if now-b.stamp<4 else '{"state":"offline"}'
                    frame=json.loads(data)
                    s=frame.get("session",{})
                    sig=(s.get("name"),s.get("track"),s.get("flag"),frame.get("state"))
                    watching=mode!="idle"
                    live=frame.get("state")=="live"
                    period=(5 if mode=="join" else 90) if not live else (4 if watching else 30)
                    if sig!=signature or now-last>=period or (live and watching and data!=prior):
                        payload=incremental(previous,frame,data) if live and watching and sig==signature and now-base<20 else data
                        await ws.send(payload)
                        if payload==data:base=now
                        previous=frame.get("cars") if watching else None
                        prior=data
                        signature=sig
                        last=now
                    if not watching or not live:continue
                    for car in frame.get("cars",[]):
                        key=car.get("previewKey")
                        record=b.grid.get(car["id"])
                        if not key or not record or len(record)<3:continue
                        if key not in wanted and (mode!="join" or key in sent):continue
                        info=record[2]
                        if key!=info.get("customKey",info["carId"]):continue
                        wanted.discard(key)
                        sent.add(key)
                        packet=info.get("customPacket") or await asyncio.to_thread(lmu_cars.preview,key,info["vehicleFilename"])
                        if packet and len(packet)<=150044:await ws.send(packet)
                        break
        except Exception as exc:
            if getattr(getattr(exc,"response",None),"status_code",0)==403:
                b.cloud="Cloudflare • hozzáférés visszavonva"
                return
            b.cloud="Cloudflare • újracsatlakozás"
            await asyncio.sleep(6)
