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

def keys():
    if os.name!="nt":return None
    try:return (credential("pc"),)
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
    elif action not in ("devices","invite","pin"):
        raise ValueError("Invalid request")
    c=http.client.HTTPSConnection(HOST,timeout=6)
    try:
        c.request("GET" if action=="devices" else "POST","/"+action,headers=headers)
        r=c.getresponse()
        if r.status!=200:raise OSError("Pairing unavailable")
        return json.loads(r.read(8192))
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

async def relay(b,token):
    import lmu_cars
    while True:
        try:
            async with connect("wss://"+HOST+"/pc",additional_headers={"Authorization":"Bearer "+token},
                               open_timeout=10,close_timeout=2,max_size=1024,compression=None,proxy=None) as ws:
                b.cloud="Cloudflare • online"
                sent=set()
                watching=False
                last=0
                signature=None
                while True:
                    try:
                        msg=await asyncio.wait_for(ws.recv(),.5)
                        watching=msg=="join"
                        if watching:sent.clear()
                    except asyncio.TimeoutError:pass
                    now=time.monotonic()
                    data=public_frame(b.latest) if now-b.stamp<4 else '{"state":"offline"}'
                    frame=json.loads(data)
                    s=frame.get("session",{})
                    sig=(s.get("name"),s.get("track"),s.get("flag"),frame.get("state"))
                    if not watching and sig==signature and now-last<10:continue
                    last=now
                    signature=sig
                    await ws.send(data)
                    if not watching:continue
                    for car in frame.get("cars",[]):
                        key=car.get("previewKey")
                        record=b.grid.get(car["id"])
                        if not key or key in sent or not record or len(record)<3:continue
                        info=record[2]
                        if key!=info.get("customKey",info["carId"]):continue
                        sent.add(key)
                        packet=info.get("customPacket") or await asyncio.to_thread(lmu_cars.preview,key,info["vehicleFilename"])
                        if packet and len(packet)<=1500000:await ws.send(packet)
                        break
        except Exception:
            b.cloud="Cloudflare • újracsatlakozás"
            await asyncio.sleep(6)
