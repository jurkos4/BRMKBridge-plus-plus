"""make_implibs.py - імпортні бібліотеки з DLL модкіта.

Навіщо. Плагін збирається проти рушія на E:, тому в таблиці імпорту стоїть
UE4Editor-Core.dll, якого в модкіті немає. Ім'я DLL береться з імпортної
бібліотеки, тож ми робимо власні - прямо з модкітових DLL.

ГОЛОВНА ТОНКІСТЬ: змінні треба позначати як DATA, інакше лінкер зробить із
них перехідник і читання впаде. Але визначати їх наївним пошуком "@@3" не
можна: у мангленні MSVC цифри після @@ трапляються ще й як ЗВОРОТНІ
ПОСИЛАННЯ на повторювані типи параметрів. Наприклад

    ?NotifyHit@AActor@@UEAAXPEAVUPrimitiveComponent@@PEAV1@0_NUFVector@@33AEBUFHitResult@@@Z

містить "@@33", але це функція. Через таку помилку NotifyHit був позначений
як дані, перехідник не згенерувався, і таблиця віртуальних функцій нашого
актора не змогла знайти адресу.

ПРАВИЛЬНЕ ПРАВИЛО: маркер стоїть одразу після ПЕРШОГО "@@", яке завершує
кваліфіковане ім'я. "3" там означає змінну, літера - функцію.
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

# Список мусить збігатися з залежностями в BRMKBridge.Build.cs. Коли туди
# додають модуль, а сюди ні, збірка КОМПІЛЮЄТЬСЯ чисто й падає аж на
# перелінкуванні з LNK1181 — а `build.ps1` до сьогодні ховав вивід лінкера в
# Out-Null, тож помилка виглядала як безпричинне «перелінковка не дала DLL».
MODULES = ["Core", "CoreUObject", "Engine", "UnrealEd", "BlueprintGraph",
           "AssetTools", "EditorStyle", "GraphEditor", "Kismet",
           "KismetCompiler", "Slate", "SlateCore", "ImageWrapper",
           # Фоліедж і ландшафтні сплайни (2026-09-15). Експорти обох DLL
           # модкіта збігаються зі стоковою збіркою 4.27 повністю
           # (Foliage 374/374, Landscape 1036/1036), тож лінкуватися безпечно.
           "Foliage", "Landscape"]

EXPORT_RE = re.compile(r"^\s+\d+\s+[0-9A-F]+\s+[0-9A-F]+\s+(\S+)", re.M)


def is_data(name):
    """Чи є символ ЗМІННОЮ за правилами манглення MSVC."""
    if not name.startswith("?"):
        return False          # C-подібне ім'я, вважаємо функцією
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
            print("  %-16s НЕМА DLL" % m)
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
        print("  %-16s символів %6d   даних %5d   lib %s" % (m, len(names), ndata, ok))
        if not ok:
            print("      ", (r.stderr or r.stdout)[:200])
    print("усього позначено даними:", total_data)


main()
