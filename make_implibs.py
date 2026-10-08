"""make_implibs.py - import libraries from the ModKit's DLLs.

Why. The plugin is built against the engine on E:, so its import table lists
UE4Editor-Core.dll, which the ModKit does not have. The DLL name comes from the
import library, so we make our own - straight from the ModKit's DLLs.

THE MAIN SUBTLETY: variables must be marked as DATA, otherwise the linker makes
a thunk out of them and the read crashes. But they cannot be found by a naive
search for "@@3": in MSVC mangling, digits after @@ also occur as BACK
REFERENCES to repeated parameter types. For example

    ?NotifyHit@AActor@@UEAAXPEAVUPrimitiveComponent@@PEAV1@0_NUFVector@@33AEBUFHitResult@@@Z

contains "@@33", but it is a function. Because of this mistake NotifyHit was
marked as data, no thunk was generated, and the vtable of our actor could not
find the address.

THE CORRECT RULE: the marker sits right after the FIRST "@@", the one that ends
the qualified name. A "3" there means a variable, a letter means a function.
"""
import re
import subprocess
import sys
from pathlib import Path

MSVC = Path(r"C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools"
            r"/VC/Tools/MSVC/14.29.30133/bin/Hostx64/x64")
DUMPBIN = MSVC / "dumpbin.exe"
LIB = MSVC / "lib.exe"
KIT = Path(r"C:/BRMK/BrickRigs/Binaries/Win64")
OUT = Path(r"E:/brmk_implib")

# The list must match the dependencies in BRMKBridge.Build.cs. When a module is
# added there but not here, the build COMPILES cleanly and fails only at the
# relink with LNK1181 - and `build.ps1` used to hide the linker output in
# Out-Null, so the error looked like an unexplained "relink produced no DLL".
MODULES = ["Core", "CoreUObject", "Engine", "UnrealEd", "BlueprintGraph",
           "AssetTools", "EditorStyle", "GraphEditor", "Kismet",
           "KismetCompiler", "Slate", "SlateCore", "ImageWrapper",
           # Foliage and landscape splines (2026-09-15). The exports of both
           # ModKit DLLs match the stock 4.27 build completely
           # (Foliage 374/374, Landscape 1036/1036), so linking is safe.
           "Foliage", "Landscape",
           # UMG widget trees (1.2.4, BRMKWidgetTools): UWidgetBlueprint lives in
           # UMGEditor, the widgets and slots in UMG.
           "UMG", "UMGEditor"]

EXPORT_RE = re.compile(r"^\s+\d+\s+[0-9A-F]+\s+[0-9A-F]+\s+(\S+)", re.M)


def is_data(name):
    """Whether the symbol is a VARIABLE under the MSVC mangling rules."""
    if not name.startswith("?"):
        return False          # C-style name, treat it as a function
    i = name.find("@@")
    if i < 0:
        return False
    tail = name[i + 2:]
    return bool(tail) and tail[0] in "0123456789"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    total_data = 0
    for m in MODULES:
        dll = KIT / ("BrickRigsModKitSteam-%s.dll" % m)
        if not dll.exists():
            print("  %-16s NO DLL" % m)
            continue
        raw = subprocess.run([str(DUMPBIN), "/exports", str(dll)],
                             capture_output=True, text=True, errors="replace").stdout
        names = EXPORT_RE.findall(raw)
        lines = ["LIBRARY BrickRigsModKitSteam-%s.dll" % m, "EXPORTS"]
        ndata = 0
        for n in names:
            if is_data(n):
                lines.append("    %s DATA" % n)
                ndata += 1
            else:
                lines.append("    %s" % n)
        deff = OUT / ("%s.def" % m)
        deff.write_text("\n".join(lines) + "\n", encoding="ascii", errors="replace")
        libf = OUT / ("UE4Editor-%s.lib" % m)
        r = subprocess.run([str(LIB), "/nologo", "/def:%s" % deff,
                            "/machine:x64", "/out:%s" % libf],
                           capture_output=True, text=True, errors="replace")
        ok = libf.exists()
        total_data += ndata
        print("  %-16s symbols %6d   data %5d   lib %s" % (m, len(names), ndata, ok))
        if not ok:
            print("      ", (r.stderr or r.stdout)[:200])
    print("total marked as data:", total_data)


main()
