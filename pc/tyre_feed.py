"""Read the public rF2 telemetry plugin mapping without creating or changing it."""
import os, struct, re, ctypes

STRIDE=1888
SIZE=16+128*STRIDE

def compounds(raw):
    if len(raw)<16: return {}
    begin,end,_,count=struct.unpack_from("<IIii",raw)
    if begin!=end or not 1<=count<=128 or len(raw)<16+count*STRIDE: return {}
    rows={}
    for i in range(count):
        offset=16+i*STRIDE
        slot=struct.unpack_from("<i",raw,offset)[0]
        names=[]
        for start in (offset+620,offset+638):
            value=raw[start:start+18].split(b"\0",1)[0].strip()
            if re.fullmatch(rb"[A-Za-z0-9 ._+-]{1,18}",value):
                names.append(value.decode().upper())
        if len(names)==2:
            rows[slot]="/".join(dict.fromkeys(names))
    return rows

def read():
    if os.name!="nt": return {}
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    ptr=ctypes.c_void_p
    u=ctypes.c_uint32
    k.OpenFileMappingW.argtypes=[u,ctypes.c_int,ctypes.c_wchar_p]
    k.OpenFileMappingW.restype=ptr
    k.MapViewOfFile.argtypes=[ptr,u,u,u,ctypes.c_size_t]
    k.MapViewOfFile.restype=ptr
    k.UnmapViewOfFile.argtypes=[ptr]
    k.CloseHandle.argtypes=[ptr]
    h=k.OpenFileMappingW(4,0,"$rFactor2SMMP_Telemetry$")
    if not h: return {}
    try:
        p=k.MapViewOfFile(h,4,0,0,SIZE)
        if not p: return {}
        try:
            for _ in range(3):
                raw=ctypes.string_at(p,SIZE)
                if raw[:4]==raw[4:8] and raw[:8]==ctypes.string_at(p,8):
                    return compounds(raw)
        finally: k.UnmapViewOfFile(p)
    finally: k.CloseHandle(h)
    return {}
