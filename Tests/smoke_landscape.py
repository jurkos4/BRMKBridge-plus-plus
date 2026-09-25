"""smoke_landscape.py - live check of BRMKLandscapeTools on a COPY of a landscape level.

Run (two phases; between them the editor must tick for a few seconds):

    python ue_live.py py - < smoke_landscape.py
    python ue_live.py py - < smoke_landscape_phase2.py

Phase 1 makes a copy of Raceway via "Save As" into /Game/BRMK_Scratch/L_LandTest
(the original is not changed), adds a three-point landscape spline above the
landscape center (with one mesh entry), reads the height before, applies the
splines (apply is irreversible on a classic landscape, hence the copy; on a
landscape with edit layers it goes into a layer, asynchronously). Phase 2 reads
the height after, deletes ONLY its own points, checks that the count is back to
the original (Raceway has 58 points of its own), loads TestLevel without
saving the copy. Report in RESULT and Tests/smoke_landscape_report.json.
"""
import json
import time
import traceback
from pathlib import Path

import unreal

SRC = "/Game/BrickRigs/Levels/Raceway/Raceway"
COPY = "/Game/BRMK_Scratch/L_LandTest"
REPORT = Path(r"C:/BRMK/BrickRigs/Plugins/BRMKBridge/Tests/smoke_landscape_report.json")
ET = unreal.EditorLevelLibrary
EA = unreal.EditorAssetLibrary
L = unreal.BRMKLandscapeTools
report = {"ok": False, "steps": []}
t0 = time.time()


def step(name, **kw):
    kw["step"] = name
    report["steps"].append(kw)
    unreal.log("[land] %s %s" % (name, json.dumps(kw, default=str)[:400]))


try:
    # duplicate_asset returns None for maps; do a "Save As" instead: load the
    # original and save it under a new path - the original is not changed.
    if EA.does_asset_exist(COPY):
        loaded = bool(ET.load_level(COPY))
    else:
        loaded = bool(ET.load_level(SRC))
        w = ET.get_editor_world()
        saved_as = bool(unreal.EditorLoadingAndSavingUtils.save_map(w, COPY))
        step("save_as", ok=saved_as, exists=bool(EA.does_asset_exist(COPY)))
        loaded = loaded and saved_as
    w = ET.get_editor_world()
    pkg = w.get_outer().get_path_name() if w else ""
    step("load", ok=loaded and pkg.startswith(COPY), level=w.get_name(), package=pkg)

    proxies = list(L.find_landscape_proxies())
    step("proxies", count=len(proxies), labels=[p.get_actor_label() for p in proxies][:5])
    land = proxies[0]
    org, ext = land.get_actor_bounds(False)
    cx, cy = org.x, org.y
    # bool return + one out parameter: Python hands back JUST the value, or None
    z0 = L.get_height_at_location(land, unreal.Vector(cx, cy, 0)); ok0 = z0 is not None
    z1 = L.get_height_at_location(land, unreal.Vector(cx + 3000, cy, 0)); ok1 = z1 is not None
    target_z = (z0 if ok0 else org.z) + 300.0
    pts = [unreal.Vector(cx - 3000, cy, target_z), unreal.Vector(cx, cy, target_z), unreal.Vector(cx + 3000, cy, target_z)]
    before_cp, before_seg = L.count_control_points(land), L.count_segments(land)
    report["smc_before"] = len(list(L.get_or_create_splines_component(land).get_spline_mesh_components()))
    spec = unreal.BRMKLandscapeMeshSpec()
    spec.set_editor_property("mesh", EA.load_asset("/Engine/BasicShapes/Cube"))
    spec.set_editor_property("scale", unreal.Vector(1.0, 1.0, 0.2))
    cps = list(L.add_spline(land, pts, [spec], 400.0, 300.0, 300.0, "None", True, True, False, True))
    after_cp, after_seg = L.count_control_points(land), L.count_segments(land)
    # Control point properties (Width, Location...) are EditAnywhere without
    # BlueprintReadWrite - from Python "protected and cannot be read". Proof that
    # segments got a mesh entry: UpdateSplinePoints creates a USplineMeshComponent
    # per segment with an entry, and listing them is a public UFUNCTION.
    smc_before = int(report.get("smc_before", -1))
    smc_after = len(list(L.get_or_create_splines_component(land).get_spline_mesh_components()))
    names = [c.get_name() for c in cps]
    step("add_spline", ok=len(cps) == 3 and after_cp == before_cp + 3 and after_seg == before_seg + 2
                          and smc_after >= smc_before + 2,
         control_points=after_cp, segments=after_seg, before=[before_cp, before_seg],
         cp_names=names, spline_mesh_components=[smc_before, smc_after],
         height_before_center=z0 if ok0 else None, height_before_east=z1 if ok1 else None, target_z=target_z)

    layers = bool(L.has_layers_content(land))
    rc = L.apply_splines(land, "None")
    step("apply", ok=rc >= 0, rc=rc, edit_layers=layers, up_to_date_now=bool(L.is_landscape_up_to_date(land)))
    report["phase1"] = {"cx": cx, "cy": cy, "target_z": target_z, "z0": z0, "z1": z1,
                        "cp_names": [c.get_name() for c in cps], "before": [before_cp, before_seg]}
    report["ok"] = all(s.get("ok", True) for s in report["steps"])
except Exception as exc:  # noqa: BLE001
    report["error"] = str(exc)[:500]
    report["trace"] = traceback.format_exc()[-2000:]
report["seconds"] = round(time.time() - t0, 1)
REPORT.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
RESULT = report
