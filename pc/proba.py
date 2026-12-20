"""One-time snapshot for an explicitly launched, isolated PC preview."""
from pathlib import Path
import json
import os
import shutil
import sqlite3
import tempfile


def snapshot(profile, dest):
    src=Path(profile).resolve()
    dest=Path(dest).resolve()
    if src==dest or src in dest.parents or dest in src.parents or not src.is_dir():
        return {}
    dest.mkdir(parents=True,exist_ok=True)
    archive=src/"archivum"
    if (archive/"archivum.db").is_file() and not (dest/"archivum").exists():
        # No copying a live sqlite file or its journal. Rename only after the consistency check.
        with tempfile.TemporaryDirectory(dir=dest) as root:
            tmp=Path(root)/"archivum"
            tmp.mkdir()
            source=sqlite3.connect((archive/"archivum.db").as_uri()+"?mode=ro",uri=True)
            try:
                backup=sqlite3.connect(tmp/"archivum.db")
                try:
                    source.backup(backup)
                    if backup.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                        raise ValueError("Az archívum másolata nem ép.")
                finally:
                    backup.close()
            finally:
                source.close()
            for data in (archive/"nyom").glob("[0-9]*/*.json.gz"):
                if not data.parent.name.isdigit() or not data.name[:-8].isdigit():
                    continue
                target=tmp/"nyom"/data.parent.name
                target.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(data,target/data.name)
            for mask in ("edges-*.json","systems-*.json"):
                for data in archive.glob(mask):
                    shutil.copyfile(data,tmp/data.name)
            tmp.rename(dest/"archivum")
    sounds=dest/"hang"
    sounds.mkdir(exist_ok=True)
    for data in (src/"hang").glob("*.mp3"):
        if len(data.stem)==40 and not (sounds/data.name).exists() and data.stat().st_size:
            shutil.copyfile(data,sounds/data.name)
    if (src/"tudasbazis.md").is_file() and not (dest/"tudasbazis.md").exists():
        shutil.copyfile(src/"tudasbazis.md",dest/"tudasbazis.md")
    try:
        settings=json.loads((src/"beallitasok.json").read_text(encoding="utf-8-sig"))
    except (OSError,ValueError):
        return {}
    return {k:settings[k] for k in ("elevenlabs_hang","elevenlabs_modell","nyelv")
            if isinstance(settings,dict) and isinstance(settings.get(k),str) and settings[k]}
