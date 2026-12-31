"""Local RaceDesk gallery. No LMU files are written."""
import hashlib, http.client, io, os, re, tempfile, threading, queue
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image, ImageOps

HOME = Path(os.environ.get("LOCALAPPDATA",Path.home()))/"RaceDeskLive"/"Liveries"
LIMIT = 8_000_000

def target(blob):
    if not re.fullmatch("[a-f0-9]{24}",blob):
        raise ValueError("Érvénytelen festésazonosító.")
    return HOME/(blob+".webp")

def download(url):
    parsed=urlsplit(url.strip())
    if (parsed.scheme!="https" or parsed.netloc!="cdn.raceos.gg"
        or not re.fullmatch(r"/liveries/[\w./%-]+\.(webp|png|jpe?g)",parsed.path,re.I)
        or ".." in parsed.path or "%2e" in parsed.path.lower()):
        raise ValueError("Közvetlen https://cdn.raceos.gg/liveries/ képlink szükséges.")
    conn=http.client.HTTPSConnection("cdn.raceos.gg",timeout=10)
    try:
        conn.request("GET",parsed.path+("?"+parsed.query if parsed.query else ""))
        response=conn.getresponse()
        if response.status!=200:
            raise ValueError(f"A képet nem sikerült letölteni (HTTP {response.status}).")
        return response.read(LIMIT+1)
    finally:
        conn.close()

def convert(data):
    if len(data)>LIMIT:
        raise ValueError("Legfeljebb 8 MB-os kép választható.")
    with Image.open(io.BytesIO(data),formats=["WEBP","PNG","JPEG"]) as pic:
        if pic.width*pic.height>16000000 or getattr(pic,"is_animated",False):
            raise ValueError("Állóképet válassz, legfeljebb 16 megapixelig.")
        image=ImageOps.exif_transpose(pic).convert("RGBA")
        image.thumbnail((500,200), Image.Resampling.LANCZOS)
        buf=io.BytesIO()
        image.save(buf,"WEBP",quality=90)
        return buf.getvalue()

def save(blob,image):
    dest=target(blob)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as tmp:
        tmp.write(image)
    os.replace(tmp.name,dest)

def attach(info):
    blob=info.get("paintBlobId","").lower()
    if not blob or not info["matched"]: return
    try:
        with target(blob).open("rb") as f: data=f.read(150001)
        if len(data)>150000 or data[:4]!=b"RIFF" or data[8:12]!=b"WEBP": return
        with Image.open(io.BytesIO(data),formats=["WEBP"]) as img:
            if img.width>500 or img.height>200: return
            img.load()
    except (OSError,ValueError,Image.DecompressionBombError):
        return
    key=hashlib.sha256(blob.encode()+data).hexdigest()[:40]
    info.update(customKey=key, customPacket=b"RDL1"+key.encode()+data)

def dialog(root,grid):
    import tkinter as tk
    from tkinter import ttk,filedialog,simpledialog,messagebox
    from PIL import ImageTk
    import lmu_cars
    win=tk.Toplevel(root)
    win.title("RaceDesk • Egyedi festések")
    box=ttk.Frame(win,padding=16)
    box.pack(fill="both",expand=True)
    ttk.Label(box,text="Válaszd ki az autót, majd rendeld hozzá a festés képét.").pack()
    choices={}
    for slot,item in grid.items():
        if len(item)<3: continue
        info=item[2]
        blob=info.get("paintBlobId","").lower()
        if blob:
            choices[blob]=f"Élő  •  #{info['num']}  {info['model']}  •  slot {slot}  •  {blob}"
    for slot,(veh,blob) in lmu_cars.paints(lmu_cars.ROOT).items():
        if blob: choices.setdefault(blob.lower(),f"Napló  •  {veh}  •  slot {slot}  •  {blob}")
    cache=lmu_cars.ROOT/"UserData/CustomLiveryCache"
    for path in cache.glob("*.mas"):
        if re.fullmatch("[a-f0-9]{24}",path.stem):
            choices.setdefault(path.stem,"Gyorsítótár  •  "+path.stem)
    if not choices:
        ttk.Label(box,text="Nincs elérhető festés. Nyisd meg újra egy online futam alatt.").pack()
        return
    selector=ttk.Combobox(box,width=85,values=list(choices.values()),state="readonly")
    selector.pack(pady=8)
    selector.current(0)
    picture=ttk.Label(box)
    picture.pack()
    status=ttk.Label(box)
    status.pack(pady=6)
    def selected(): return list(choices)[selector.current()]
    def display(data):
        photo=ImageTk.PhotoImage(Image.open(io.BytesIO(data)),master=win)
        picture.configure(image=photo)
        picture.image=photo
    def refresh(event=None):
        try:
            display(target(selected()).read_bytes())
            status.configure(text="Mentett egyedi kép")
        except (ValueError,OSError):
            picture.configure(image="")
            status.configure(text="Nincs hozzárendelt kép. A telefon a gyári sablont mutatja.")
    def accept(blob,data):
        if selected()!=blob: return
        try:
            image=convert(data)
            display(image)
            win.update_idletasks()
            if messagebox.askyesno("Kép mentése",f"Ehhez a festéshez mented a képet?\n{choices[blob]}",parent=win):
                save(blob,image)
        except Exception as exc:
            messagebox.showerror("Képhiba",str(exc),parent=win)
        refresh()
    def local():
        path=filedialog.askopenfilename(parent=win,filetypes=[("Autókép","*.webp *.jpg *.jpeg *.png")])
        if path:
            try:
                with open(path,"rb") as f: accept(selected(),f.read(LIMIT+1))
            except OSError as exc: messagebox.showerror("Képhiba",str(exc),parent=win)
    def online():
        url=simpledialog.askstring("RaceControl","A festés közvetlen cdn.raceos.gg képlinkje",parent=win)
        if not url: return
        blob=selected()
        results=queue.Queue()
        def fetch():
            try: results.put(download(url))
            except Exception as exc: results.put(exc)
        def poll():
            if results.empty(): win.after(150,poll); return
            result=results.get()
            link.configure(state="normal")
            refresh()
            if isinstance(result,Exception): messagebox.showerror("Képhiba",str(result),parent=win)
            else: accept(blob,result)
        link.configure(state="disabled")
        status.configure(text="Letöltés…")
        threading.Thread(target=fetch,daemon=True).start()
        poll()
    selector.bind("<<ComboboxSelected>>",refresh)
    def reset():
        file=target(selected())
        if file.is_file() and messagebox.askyesno("Gyári sablon","Visszaállítod a gyári sablont? A korábbi kép .bak fájlként megmarad.",parent=win):
            try: file.replace(file.with_suffix(".webp.bak"))
            except OSError as exc: messagebox.showerror("Mentési hiba",str(exc),parent=win)
            refresh()
    ttk.Button(box,text="Kép kiválasztása a gépről",command=local).pack(fill="x")
    link=ttk.Button(box,text="RaceControl-képlink beillesztése",command=online)
    link.pack(fill="x",pady=6)
    ttk.Button(box,text="Gyári sablon visszaállítása",command=reset).pack(fill="x",pady=4)
    ttk.Label(box,text="Mentés után a telefon néhány másodpercen belül frissül.").pack()
    refresh()
