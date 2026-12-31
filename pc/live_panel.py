import asyncio, base64, io, json, threading, time
from bridge import Bridge
import cloud,qrcode
_instance=None
_stop=threading.Event()
_error="Live inaktív"
_lock=threading.RLock()
_enabled=False
def start(port):
    global _instance,_error,_stop,_enabled
    _enabled=True
    _stop=threading.Event()
    stop=_stop
    keys=cloud.keys()
    if not keys:
        _error="Nincs beállított felhős párosítás"
        return
    b=Bridge("127.0.0.1",source=port,cloud_only=True)
    b.cloud_keys=keys
    b.cloud="Cloudflare • kapcsolódás…"
    _instance=b
    def run():
        global _error
        try:asyncio.run(b.run(stop))
        except Exception as exc:_error="Live • "+type(exc).__name__
        finally:b.cloud_keys=None
    threading.Thread(target=run,name="RaceDesk Live",daemon=True).start()

def handle(h,n):
    port=h.server.server_port
    host=h.headers.get("Host","")
    h.close_connection=True
    if (h.client_address[0] not in ("127.0.0.1","::1") or host not in (f"localhost:{port}",f"127.0.0.1:{port}")
        or h.headers.get("Origin")!="http://"+host or h.headers.get("Sec-Fetch-Site")!="same-origin"
        or not 0<n<=128 or h.headers.get_content_type()!="application/json"):
        return h.send_error(403)
    try:action=json.loads(h.rfile.read(n))["action"]
    except Exception:return h.send_error(400)
    import frissites
    if action in ("auto-on","auto-off") and frissites.telepitett():
        frissites.set_auto(action=="auto-on")
    b=_instance
    keys=b.cloud_keys if b else None
    data={"installed":frissites.telepitett(),"auto":frissites.auto_enabled(),"status":(b.status+" • "+b.cloud).strip(" •") if keys else _error,"available":bool(keys)}
    if not isinstance(action,str):return h.send_error(400)
    data["role"]=keys[1] if keys else ("new" if _enabled else "disabled")
    if _enabled and action.startswith("pc-join:") and not keys:
        try:
            with _lock:
                cloud.join(action[8:])
                start(port)
                data["joined"]=True
        except Exception:data["error"]=True
    if keys and keys[1]=="guest" and action=="pc-leave":
        with _lock:
            _stop.set()
            try:cloud.manage(keys[0],"pc-leave")
            except Exception:pass
            cloud.member_path().unlink(missing_ok=True)
            b.cloud_keys=None
            data["left"]=True
    if keys and keys[1]=="admin":
        try:
            if action=="pc-invite":
                data["code"]=cloud.manage(keys[0],action)["code"]
            elif action=="pc-list":
                data["publishers"]=cloud.manage(keys[0],action)
            elif action.startswith("pc-remove:"):
                data["removed"]=cloud.manage(keys[0],action).get("ok",False)
            elif action=="qr":
                buf=io.BytesIO()
                qrcode.make(cloud.invite(keys[0])).save(buf,format="PNG")
                data["image"]="data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()
            elif action=="pin":
                data["pin"]=cloud.manage(keys[0],"pin")["pin"]
            elif action.startswith("approve:"):
                data["approved"]=cloud.manage(keys[0],action).get("ok",False)
            elif action=="devices":
                data["devices"]=cloud.manage(keys[0],action)
            elif action.startswith("revoke:"):
                data["revoked"]=cloud.manage(keys[0],action).get("ok",False)
        except Exception:
            data["error"]=True
    payload=json.dumps(data).encode()
    h.send_response(200)
    h.send_header("Content-Type","application/json")
    h.send_header("Cache-Control","no-store")
    h.send_header("Content-Length",str(len(payload)))
    h.end_headers()
    h.wfile.write(payload)
