"""LMU native shared memory and optional installed plugin setup."""
import ctypes
import json
import os
from pathlib import Path
import tempfile
import uuid

from rf2_structs import rF2Scoring, rF2Telemetry

DLL = "rFactor2SharedMemoryMapPlugin64.dll"
SIZE = 324820


def konfiguracio(root):
    if not root:
        return ""
    try:
        base = Path(root)
        if not any((base / d / DLL).is_file() and not (base / d / DLL).is_symlink()
                   for d in ("Plugins", "Bin64/Plugins")):
            return ""
        path = base / "UserData/player/CustomPluginVariables.JSON"
        if path.is_symlink() or not path.parent.resolve().is_relative_to(base.resolve()):
            return ""
        old = path.read_bytes() if path.exists() else None
        data = json.loads(old.decode("utf-8-sig")) if old is not None else {}
        if not isinstance(data, dict):
            raise ValueError()
        key = next((k for k in data if k.casefold() == DLL.casefold()), DLL)
        settings = data.setdefault(key, {})
        if not isinstance(settings, dict):
            raise ValueError()
        before = settings.copy()
        settings[" Enabled"] = 1
        mask = settings.get("UnsubscribedBuffersMask", 0)
        if type(mask) is int and mask & 3:
            settings["UnsubscribedBuffersMask"] = mask & ~3
        if before == settings:
            return ""
        new = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode()
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(new)
        try:
            if old is not None:
                with path.with_suffix("." + uuid.uuid4().hex + ".bak").open("xb") as backup:
                    backup.write(old)
                if path.read_bytes() != old:
                    raise ValueError()
                os.replace(tmp.name, path)
            else:
                os.link(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return "Shared Memory bekapcsolva. Ha fut az LMU, indítsd újra."
    except (OSError, ValueError, RuntimeError):
        return "A plugin beállítása nem sikerült. Várakozás az LMU saját adataira."


def mintak(raw):
    # SharedMemoryInterface.hpp, 104 autó. Csak helyi másolatot alakítunk át.
    if len(raw) != SIZE:
        return None
    sc, tel = rF2Scoring(), rF2Telemetry()
    sc.mScoringInfo = type(sc.mScoringInfo).from_buffer_copy(raw, 1632)
    n = sc.mScoringInfo.mNumVehicles
    count, player, active = raw[128464:128467]
    if not (0 <= n <= 104 and count <= 104 and active <= 1 and (not active or player < 104)):
        return None
    ctypes.memmove(ctypes.addressof(sc.mVehicles), raw[2192:2192+n*584], n*584)
    indices = list(range(count))
    if active and player >= count:
        indices.append(player)
    tel.mNumVehicles = len(indices)
    for i, index in enumerate(indices):
        pos = 128468 + index*1888
        car = raw[pos:pos+1888]
        # LMU mDeltaBest után 8 bájttal később kezdődik a hibrid blokk.
        mapped = car[:696] + car[704:745] + bytes(111) + car[848:]
        tel.mVehicles[i] = type(tel.mVehicles[i]).from_buffer_copy(mapped)
    return {"allas": sc, "telemetria": tel}


def olvas(addr):
    for _ in range(3):
        raw = ctypes.string_at(addr, SIZE)
        if raw == ctypes.string_at(addr, SIZE):
            return mintak(raw)
    return None
