"""Never prune original artwork, LMU or manual assignments."""
import hashlib, os, re, tempfile, time
import liveries
CACHE=liveries.HOME.parent/"PreviewCache"
CAP=500_000_000
def prune(cap=CAP):
    files=[]
    for path in CACHE.glob("*.webp"):
        if not re.fullmatch("[a-f0-9]{64}",path.stem) or path.is_symlink():continue
        stat=path.stat()
        files.append((stat.st_mtime_ns,path,stat.st_size))
    total=sum(x[2] for x in files)
    for _,path,size in sorted(files):
        if total<=cap:break
        path.unlink(missing_ok=True)
        total-=size

def attach(info,root):
    blob=(info.get("paintBlobId") or "").lower()
    if not info.get("matched") or not re.fullmatch("[a-f0-9]{24}",blob) or "customKey" in info:return
    for folder in (root/"UserData"/"CustomLiveryCache",root/"UserData"/"Liveries",liveries.HOME.parent/"Incoming"):
        for ext in (".webp",".png",".jpg",".jpeg"):
            path=folder/(blob+ext)
            if not path.is_file() or path.is_symlink():continue
            stat=path.stat()
            if stat.st_size>liveries.LIMIT:continue
            digest=hashlib.sha256(f"{path}:{stat.st_mtime_ns}:{stat.st_size}".encode()).hexdigest()
            dest=CACHE/(digest+".webp")
            if dest.is_file() and not dest.is_symlink():
                with dest.open("rb") as f:data=f.read(150001)
                if time.time()-dest.stat().st_mtime>60:os.utime(dest,None)
            else:
                with path.open("rb") as f:data=liveries.convert(f.read(liveries.LIMIT+1))
                if len(data)>150000:continue
                CACHE.mkdir(parents=True,exist_ok=True)
                prune(CAP-len(data))
                with tempfile.NamedTemporaryFile(dir=CACHE,delete=False) as tmp:tmp.write(data)
                os.replace(tmp.name,dest)
            if len(data)>150000 or data[:4]!=b"RIFF" or data[8:12]!=b"WEBP":continue
            key=hashlib.sha256(data).hexdigest()[:40]
            info.update(customKey=key,customPacket=b"RDL1"+key.encode()+data)
            return
