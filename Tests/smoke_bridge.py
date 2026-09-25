"""smoke_bridge.py - live check of the BRMKBridge 1.2 libraries in the OPEN editor.

Run through the live channel (the editor must be restarted with the new DLL):

    python C:/BRMK/brmk-claude-plugin/plugins/brmk/mcp/ue_live.py file C:/BRMK/BrickRigs/Plugins/BRMKBridge/Tests/smoke_bridge.py

or through MCP: ue_exec {"file": "C:/BRMK/BrickRigs/Plugins/BRMKBridge/Tests/smoke_bridge.py"}.

What it does: creates a SEPARATE level /Game/BRMK_Scratch/L_BridgeSmoke (it does
not touch the current level, but the current level gets CLOSED in the process -
do not run it during someone else's run), lays a floor, and runs in turn:
layout diagnostics, actor+components, spline+meshes, foliage (type, add,
paint, along_spline, transforms, remove), landscape splines (only if the
level has a landscape - there is none in scratch, so this part is marked skip).

Every step READS BACK what it wrote. Report: JSON in RESULT and in the file
Tests/smoke_bridge_report.json. `ok` is computed from checks, not set at the end.
"""
import json
import time
import traceback
from pathlib import Path

import unreal

REPORT = Path(r"C:/BRMK/BrickRigs/Plugins/BRMKBridge/Tests/smoke_bridge_report.json")
LEVEL = "/Game/BRMK_Scratch/L_BridgeSmoke"
FOLIAGE_DIR = "/Game/BRMK_Scratch"
ET = unreal.EditorLevelLibrary
EA = unreal.EditorAssetLibrary

steps = []
t_all = time.time()


def step(name, fn):
    t = time.time()
    entry = {"step": name}
    try:
        out = fn()
        entry.update(out or {})
        entry.setdefault("ok", True)
    except Exception as exc:  # noqa: BLE001
        entry["ok"] = False
        entry["error"] = str(exc)[:400]
        entry["trace"] = traceback.format_exc()[-1500:]
    entry["seconds"] = round(time.time() - t, 2)
    steps.append(entry)
    unreal.log("[smoke] %s -> %s" % (name, "OK" if entry["ok"] else "FAIL " + str(entry.get("error"))))
    return entry


# ------------------------------------------------------------------ 0. diag
def diag():
    D = unreal.BRMKDiagTools
    rows = [str(r) for r in D.check_class_layouts()]
    mism = [r for r in rows if r.endswith("|MISMATCH")]
    return {"ok": True, "version": str(D.get_bridge_version()),
            "libraries": [str(x) for x in D.list_bridge_libraries()],
            "mismatches": mism, "layouts": rows}


# ------------------------------------------------------------------ 1. level
def level():
    ok = bool(ET.new_level(LEVEL))
    w = ET.get_editor_world()
    if not ok:
        # the level already exists from a previous run: new_level refuses;
        # load it, clear the actors and work in it - the test is idempotent
        if w is None or w.get_name() != "L_BridgeSmoke":
            ET.load_level(LEVEL)
            w = ET.get_editor_world()
        for a in list(ET.get_all_level_actors()):
            ET.destroy_actor(a)
        ok = w is not None and w.get_name() == "L_BridgeSmoke" and len(ET.get_all_level_actors()) == 0
    # Floor: the engine cube stretched into a 200 m x 200 m slab, 1 m thick.
    cube = EA.load_asset("/Engine/BasicShapes/Cube")
    floor = ET.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0, 0, -50), unreal.Rotator())
    floor.set_actor_label("SmokeFloor")
    smc = floor.get_component_by_class(unreal.StaticMeshComponent)
    smc.set_static_mesh(cube)
    floor.set_actor_scale3d(unreal.Vector(200, 200, 1))
    smc.set_collision_profile_name("BlockAll")
    return {"ok": ok and w is not None and w.get_name() == "L_BridgeSmoke",
            "level": w.get_name() if w else None, "floor": floor.get_actor_label()}


# ------------------------------------------------------------------ 2. actor + components
def actor():
    A = unreal.BRMKActorTools
    t = unreal.Transform()
    t.translation = unreal.Vector(1000, 0, 0)
    a = A.spawn_empty_actor(t, "SmokeActor", True, None)
    n, comps, info, xf = A.list_components(a)
    info = [str(i) for i in info]
    root_ok = any(i.startswith("DefaultSceneRoot|") and "|Instance|" in i for i in info)
    spl = A.add_instance_component(a, unreal.SplineComponent, "Spline", None, unreal.Transform(), True,
                                   unreal.ComponentMobility.STATIC, True)
    n2, comps2, info2, xf2 = A.list_components(a)
    info2 = [str(i) for i in info2]
    spl_ok = any(i.startswith("Spline|SplineComponent|Instance|DefaultSceneRoot") for i in info2)
    # the component is visible to stock Python as well
    py_sees = any(c.get_name() == "Spline" for c in a.get_components_by_class(unreal.SplineComponent))
    loc = a.get_actor_location()
    # the actor must live in the SAME world as the editor's (FWorldContext::World() is inline)
    same_world = a.get_world() == ET.get_editor_world()
    selected = [x.get_actor_label() for x in ET.get_selected_level_actors()]
    return {"ok": a is not None and root_ok and spl is not None and spl_ok and py_sees
                  and abs(loc.x - 1000) < 1 and same_world,
            "components_after": info2, "actor_location": [loc.x, loc.y, loc.z],
            "same_world": same_world, "selected_after_spawn": selected}


# ------------------------------------------------------------------ 3. spline + meshes
def spline():
    A = unreal.BRMKActorTools
    a = next(x for x in ET.get_all_level_actors() if x.get_actor_label() == "SmokeActor")
    s = a.get_component_by_class(unreal.SplineComponent)
    pts = [unreal.Vector(1000, 0, 0), unreal.Vector(2000, 500, 0), unreal.Vector(3000, 0, 100)]
    ok_set = bool(A.set_spline_points(s, pts, True, False, True))
    desc = str(A.describe_spline(s))
    npts, length, closed = desc.split("|")
    edited = bool(s.get_editor_property("spline_has_been_edited"))
    spec = unreal.BRMKSplineMeshSpec()
    spec.set_editor_property("mesh", EA.load_asset("/Engine/BasicShapes/Cylinder"))
    spec.set_editor_property("scale", unreal.Vector2D(0.5, 0.5))
    spec.set_editor_property("collision_profile", "BlockAll")
    n, meshes = A.build_spline_meshes(s, spec)
    meshes = list(meshes)
    n3, comps3, info3, xf3 = A.list_components(a)
    info3 = [str(i) for i in info3]
    sm_rows = [i for i in info3 if "|SplineMeshComponent|Instance|Spline" in i]
    samples = list(A.sample_spline(s, 500.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1, False))
    # a ray from above at half the spline length (near the joint of the two
    # segments) must hit a SplineMesh
    mid = s.get_location_at_distance_along_spline(float(length) * 0.5, unreal.SplineCoordinateSpace.WORLD)
    hit = unreal.SystemLibrary.line_trace_single(ET.get_editor_world(),
                                                 unreal.Vector(mid.x, mid.y, mid.z + 500),
                                                 unreal.Vector(mid.x, mid.y, mid.z - 500),
                                                 unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, [],
                                                 unreal.DrawDebugTrace.NONE, True)
    hit_comp = hit.to_tuple()[10].get_name() if hit and hit.to_tuple()[0] else None
    cleared = A.clear_spline_meshes(s, "BRMK_SplineMesh", True)
    n4, comps4, info4, xf4 = A.list_components(a)
    left = [str(i) for i in info4 if "SplineMeshComponent" in str(i)]
    return {"ok": ok_set and int(npts) == 3 and edited and n == 2 and len(sm_rows) == 2
                  and len(samples) >= 4 and hit_comp is not None and "SM" in str(hit_comp)
                  and cleared == 2 and not left,
            "describe": desc, "built": n, "sm_rows": sm_rows, "samples": len(samples),
            "trace_hit_component": hit_comp, "cleared": cleared, "left_after_clear": left}


# ------------------------------------------------------------------ 4. foliage
def foliage():
    F = unreal.BRMKFoliageTools
    W = ET.get_editor_world()
    ifa = F.get_foliage_actor(W, True)
    ft = F.create_foliage_type_asset(FOLIAGE_DIR, "FT_SmokeCube", EA.load_asset("/Engine/BasicShapes/Cone"))
    ft.set_editor_property("align_to_normal", True)
    ft.set_editor_property("random_yaw", True)
    # Structs in this Python take no constructor arguments: FloatInterval(0.5, 1.5) -> TypeError.
    iv = unreal.FloatInterval(); iv.set_editor_property("min", 0.5); iv.set_editor_property("max", 1.5)
    ft.set_editor_property("scale_x", iv)
    ft.set_editor_property("radius", 0.0)
    saved = bool(EA.save_loaded_asset(ft))
    before = F.get_instance_count(ifa, ft)          # -1: type not on the actor yet
    xfs = []
    for i in range(5):
        t = unreal.Transform()
        t.translation = unreal.Vector(-2000 + i * 200, -2000, 0)
        xfs.append(t)
    n_add = F.add_instances_from_transforms(ifa, ft, xfs, True)
    after_add = F.get_instance_count(ifa, ft)
    pts = [unreal.Vector(-2000 + i * 150, 2000 + (i % 3) * 150, 0) for i in range(20)]
    n_paint = F.add_instances_by_trace(W, ft, pts, 1000.0, 5000.0, True, True, False, False, True, 7, True)
    after_paint = F.get_instance_count(ifa, ft)
    # independent check VIA THE HISM TREE: FoliageStatistics counts from render data
    box = unreal.Box(unreal.Vector(-3000, 1500, -500), unreal.Vector(3000, 3000, 2000))
    stat_box = unreal.FoliageStatistics.foliage_overlapping_box_count(W, EA.load_asset("/Engine/BasicShapes/Cone"), box)
    xf_back = list(F.get_instance_transforms(ifa, ft, box, True))
    z_min = min(t.translation.z for t in xf_back) if xf_back else None
    z_max = max(t.translation.z for t in xf_back) if xf_back else None
    # along the spline
    A = unreal.BRMKActorTools
    a = next(x for x in ET.get_all_level_actors() if x.get_actor_label() == "SmokeActor")
    s = a.get_component_by_class(unreal.SplineComponent)
    along = list(A.sample_spline(s, 300.0, 0.0, 150.0, 0.0, 0.0, 30.0, 0.8, 1.2, 3, False))
    n_along = F.add_instances_by_trace(W, ft, [t.translation for t in along], 1000.0, 5000.0, True, True, False, False, False, 0, True)
    after_along = F.get_instance_count(ifa, ft)
    types = [str(x) for x in F.list_foliage_types(ifa)]
    removed = F.remove_instances_in_box(ifa, ft, box)
    after_remove = F.get_instance_count(ifa, ft)
    # Expectations are RELATIVE to the pre-test state: on a repeat run, the IFA
    # with old instances survives the actor cleanup (not removed by destroy_actor).
    base = max(before, 0)
    return {"ok": ifa is not None and ft is not None and saved and n_add == 5 and after_add == base + 5
                  and n_paint == 20 and after_paint == base + 25 and stat_box == 20 and len(xf_back) == 20
                  and z_min is not None and abs(z_min) < 5 and abs(z_max) < 5
                  and n_along == len(along) and after_along == base + 25 + len(along)
                  and removed == 20 and after_remove == base + 5 + len(along),
            "type": ft.get_path_name().split(".")[0] if ft else None, "saved": saved,
            "count_before": before, "added": n_add, "after_add": after_add,
            "painted": n_paint, "after_paint": after_paint, "hism_box_count": stat_box,
            "transforms_in_box": len(xf_back), "z_range": [z_min, z_max],
            "along_sampled": len(along), "along_placed": n_along, "after_along": after_along,
            "removed": removed, "after_remove": after_remove, "types": types}


# ------------------------------------------------------------------ 5. landscape (skip without a landscape)
def landscape():
    L = unreal.BRMKLandscapeTools
    proxies = list(L.find_landscape_proxies())
    if not proxies:
        return {"ok": True, "skipped": "the scratch level has no landscape; test on a map with a Landscape"}
    land = proxies[0]
    before_cp = L.count_control_points(land)
    cps = L.add_spline(land, [unreal.Vector(0, 0, 0), unreal.Vector(3000, 0, 0), unreal.Vector(6000, 2000, 0)], [],
                       300.0, 200.0, 200.0, "None", True, True, False, True)
    after_cp, after_seg = L.count_control_points(land), L.count_segments(land)
    ok_h, z = L.get_height_at_location(land, unreal.Vector(1500, 0, 0))
    n_del = L.delete_all_splines(land)
    return {"ok": len(cps) == 3 and after_cp == before_cp + 3 and after_seg >= 2 and n_del >= 5,
            "control_points": after_cp, "segments": after_seg, "height_ok": ok_h, "height": z, "deleted": n_del,
            "note": "apply_splines deliberately not called (irreversible on a classic landscape)"}


# ------------------------------------------------------------------ 6. save + reload + persistence
def persist():
    A = unreal.BRMKActorTools
    F = unreal.BRMKFoliageTools
    ok_save = bool(unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True))
    ET.load_level(LEVEL)
    W = ET.get_editor_world()
    a = next((x for x in ET.get_all_level_actors() if x.get_actor_label() == "SmokeActor"), None)
    n, comps, info, xf = A.list_components(a) if a else (0, [], [], [])
    info = [str(i) for i in info]
    s = a.get_component_by_class(unreal.SplineComponent) if a else None
    ifa = F.get_foliage_actor(W, False)
    ft = EA.load_asset(FOLIAGE_DIR + "/FT_SmokeCube")
    cnt = F.get_instance_count(ifa, ft) if ifa and ft else -1
    return {"ok": ok_save and a is not None and s is not None and s.get_number_of_spline_points() == 3
                  and any("Spline|SplineComponent|Instance" in i for i in info) and cnt >= 13,
            "components_after_reload": info, "spline_points": s.get_number_of_spline_points() if s else None,
            "foliage_after_reload": cnt}


for name, fn in [("diag", diag), ("level", level), ("actor", actor), ("spline", spline),
                 ("foliage", foliage), ("landscape", landscape), ("persist", persist)]:
    e = step(name, fn)
    if name == "level" and not e["ok"]:
        break

RESULT = {"ok": all(s["ok"] for s in steps), "seconds": round(time.time() - t_all, 1), "steps": steps}
REPORT.write_text(json.dumps(RESULT, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
unreal.log("[smoke] DONE ok=%s -> %s" % (RESULT["ok"], REPORT))
