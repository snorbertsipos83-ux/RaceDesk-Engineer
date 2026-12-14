"""Összegyűjti a program (pc/*.py) által használt összes modult, és megírja a _fuggosegek.py-t, amit az indító
importál. Így a PyInstaller minden szükséges szabványos és külső csomagot becsomagol, a program saját fájljai
viszont kimaradnak a csomagból (azok az "app" mappába kerülnek, hogy foltokkal frissíthetők legyenek)."""
import ast
import os
import sys

pc = sys.argv[1]
ki = sys.argv[2]
sajat = {f[:-3] for f in os.listdir(pc) if f.endswith(".py")}
nevek = set()
for f in sorted(os.listdir(pc)):
    if not f.endswith(".py"):
        continue
    fa = ast.parse(open(os.path.join(pc, f), encoding="utf-8").read())
    for n in ast.walk(fa):
        if isinstance(n, ast.Import):
            for a in n.names:
                nevek.add(a.name)
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            nevek.add(n.module)
nevek = sorted(x for x in nevek if x.split(".")[0] not in sajat and x.split(".")[0] != "__future__")
with open(ki, "w", encoding="utf-8") as f:
    f.write("# Automatikusan készül (fuggosegek_gen.py) – ne szerkeszd.\n")
    for n in nevek:
        f.write(f"try:\n    import {n}  # noqa\nexcept Exception:\n    pass\n")
print("modulok:", ", ".join(nevek))
