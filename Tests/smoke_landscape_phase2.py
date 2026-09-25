"""smoke_landscape_phase2.py - second half of the landscape test: after a few
editor ticks (the edit layer is resolved asynchronously) it reads the height,
deletes only ITS OWN control points (by the names from phase1), checks the
return to the original count, goes back to TestLevel without saving the copy."""
import json
import time
from pathlib import Path

import unreal

REPORT = Path(r"C:/BRMK/BrickRigs/Plugins/BRMKBridge/Tests/smoke_landscape_report.json")
BACK = "/Game/BrickRigs/Dev/Levels/TestLevel"
ET = unreal.EditorLevelLibrary
L = unreal.BRMKLandscapeTools
report = json.loads(REPORT.read_text(encoding="utf-8"))
p1 = report.get("phase1") or {}
t0 = time.time()


def step(name, **kw):
    kw["step"] = name
    report["steps"].append(kw)
    unreal.log("[land] %s %s" % (name, json.dumps(kw, default=str)[:400]))


try:
    land = list(L.find_landscape_proxies())[0]
    cx, cy, target_z, z0, z1 = p1["cx"], p1["cy"], p1["target_z"], p1["z0"], p1["z1"]
    up = bool(L.is_landscape_up_to_date(land))
    z2 = L.get_height_at_location(land, unreal.Vector(cx, cy, 0))
    z3 = L.get_height_at_location(land, unreal.Vector(cx + 3000, cy, 0))
    moved = z2 is not None and abs(z2 - target_z) < 60.0
    step("heights_after", ok=z2 is not None, up_to_date=up, center_after=z2, east_after=z3,
         center_moved_to_target=moved, delta_center=(z2 - z0) if (z2 is not None and z0 is not None) else None)
    names = set(p1.get("cp_names") or [])
    mine = [c for c in L.get_control_points(land) if c.get_name() in names]
    n_del = L.delete_control_points(land, mine)
    after_cp, after_seg = L.count_control_points(land), L.count_segments(land)
    before = p1.get("before") or [None, None]
    step("delete_mine", ok=len(mine) == 3 and n_del == 5 and [after_cp, after_seg] == before,
         found=len(mine), deleted=n_del, control_points=after_cp, segments=after_seg, expected=before)
    report["ok"] = all(s.get("ok", True) for s in report["steps"]) and (moved or report["steps"][-3].get("rc") == 1)
    report["terrain_deformed"] = moved
except Exception as exc:  # noqa: BLE001
    import traceback
    report["error2"] = str(exc)[:500]
    report["trace2"] = traceback.format_exc()[-2000:]
    report["ok"] = False
finally:
    try:
        ET.load_level(BACK)   # the copy is NOT saved
        report["back_level"] = ET.get_editor_world().get_name()
    except Exception as exc:  # noqa: BLE001
        report["back_error"] = str(exc)[:300]
report["seconds2"] = round(time.time() - t0, 1)
REPORT.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
RESULT = report
