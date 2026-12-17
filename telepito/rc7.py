"""Assemble only runtime + tracked app files. No live profile in the archive."""
from pathlib import Path
import shutil
import sys
import zipfile
from app_csomag import app_fajlok

def build(source,folder,archive):
    folder=folder.resolve()
    program=folder/"Program"
    program.mkdir(parents=True,exist_ok=True)
    if not (program/"_internal").exists():
        shutil.copytree(source/"_internal",program/"_internal")
    shutil.copy2(source/"RaceDesk-Engineer.exe",program)
    (program/"preview.flag").write_text("RC7")
    for rel in app_fajlok("pc"):
        dst=program/"app"/rel
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(Path("pc")/rel,dst)
    for name in ("Demo","LMU"):
        live=name=="LMU"
        lines=["@echo off","setlocal",'set "RACEDESK_PREVIEW=1"',
               'set "RACEDESK_LIVE_PROFILE=%APPDATA%\\RaceDesk-Engineer"' if live else 'set "RACEDESK_LIVE_PROFILE="',
               'set "APPDATA=%~dp0Tesztadat"',
               'if not exist "%APPDATA%\\RaceDesk-Engineer" mkdir "%APPDATA%\\RaceDesk-Engineer"',
               'if not exist "%APPDATA%\\RaceDesk-Engineer\\beallitasok.json" echo {}>"%APPDATA%\\RaceDesk-Engineer\\beallitasok.json"']
        if live:
            lines.append('if exist "%RACEDESK_LIVE_PROFILE%\\tudasbazis.md" if not exist "%APPDATA%\\RaceDesk-Engineer\\tudasbazis.md" copy /y "%RACEDESK_LIVE_PROFILE%\\tudasbazis.md" "%APPDATA%\\RaceDesk-Engineer\\tudasbazis.md" >nul')
        lines.append('start "" "%~dp0Program\\RaceDesk-Engineer.exe" --port 18769'+('' if live else ' --demo'))
        (folder/(name+".cmd")).write_text("\n".join(lines)+"\n",encoding="ascii")
    shutil.copy2("RC7.md",folder/"OLVASS-EL.txt")
    allowed=[folder/f for f in ("LMU.cmd","Demo.cmd","OLVASS-EL.txt")]
    allowed.extend([program/"preview.flag",program/"RaceDesk-Engineer.exe"])
    allowed.extend(program/"app"/f for f in app_fajlok("pc"))
    allowed.extend(f for f in (program/"_internal").rglob("*") if f.is_file())
    with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as z:
        for path in allowed:
            if path.suffix.lower() in (".sqlite",".mp3",".db",".log") or path.name in ("beallitasok.json","tudasbazis.md"):
                raise RuntimeError(path.name)
            z.write(path,path.relative_to(folder))
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise RuntimeError("Zip validation failed")
        print(len(z.namelist()),"files checked")

if __name__=="__main__":
    build(*map(Path,sys.argv[1:4]))
