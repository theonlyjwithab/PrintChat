#!/usr/bin/env python3
"""Erzeugt einmalig `color.cube` aus der Farbkorrektur der Kodak-App, gegen den Rosastich.

Die Kodak-Bibliothek ist proprietär und gehört nicht in dieses Repository. Zuerst im
Referenzprojekt kodak-p210r-print `fetch_lib.py` ausführen (siehe README dort), dann:

  uv run --with unicorn --with pyelftools --with pillow python tools/farbtabelle.py PFAD/kodak-p210r-print color.cube

Die Datei danach auf dem Server nach /data/color.cube kopieren (README, Abschnitt Farbkorrektur)."""
import sys
from pathlib import Path

from PIL import Image

N = 33

ref, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.append(str(ref.resolve()))
from prinics_ip import apply_luts  # noqa: E402

steps = [round(i * 255 / (N - 1)) for i in range(N)]
grid = bytes(v for b in steps for g in steps for r in steps for v in (r, g, b))  # Rot läuft am schnellsten
res = apply_luts(Image.frombytes("RGB", (N * N, N), grid)).tobytes()
with out.open("w") as f:
    f.write(f"LUT_3D_SIZE {N}\n")
    for i in range(0, len(res), 3):
        f.write("%.6f %.6f %.6f\n" % tuple(c / 255 for c in res[i:i + 3]))
print(f"{out} geschrieben")
