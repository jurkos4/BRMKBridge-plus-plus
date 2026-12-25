"""Import libraries from the ModKit DLLs (same method as BRMKBridge/make_implibs.py, see its notes:
variables must be marked DATA, judged by the marker right after the FIRST '@@').
Usage: python make_implibs.py <kit Binaries\\Win64> <out dir> <msvc bin dir> Module1 Module2 ..."""
import re
import subprocess
import sys
from pathlib import Path

KIT, OUT, MSVC = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
MODULES = sys.argv[4:]
EXPORT_RE = re.compile(r"^\s+\d+\s+[0-9A-F]+\s+[0-9A-F]+\s+(\S+)", re.M)


def is_data(name):
    if not name.startswith("?"):
        return False
    i = name.find("@@")
    return i >= 0 and name[i + 2:i + 3].isdigit()


OUT.mkdir(parents=True, exist_ok=True)
bad = 0
for m in MODULES:
    dll = KIT / ("BrickRigsModKitSteam-%s.dll" % m)
    if not dll.exists():
        print("  %-24s NO DLL" % m)
        bad += 1
        continue
    raw = subprocess.run([str(MSVC / "dumpbin.exe"), "/exports", str(dll)], capture_output=True, text=True, errors="replace").stdout
    names = EXPORT_RE.findall(raw)
    lines = ["LIBRARY BrickRigsModKitSteam-%s.dll" % m, "EXPORTS"] + ["    %s%s" % (n, " DATA" if is_data(n) else "") for n in names]
    deff = OUT / ("%s.def" % m)
    deff.write_text("\n".join(lines) + "\n", encoding="ascii", errors="replace")
    libf = OUT / ("UE4Editor-%s.lib" % m)
    subprocess.run([str(MSVC / "lib.exe"), "/nologo", "/def:%s" % deff, "/machine:x64", "/out:%s" % libf], capture_output=True)
    print("  %-24s symbols %6d  lib %s" % (m, len(names), libf.exists()))
    bad += not libf.exists()
sys.exit(1 if bad else 0)
