"""brmk-dev, third part: temporary scenes, before/after, speed, materials, effects, menus, animations, own maps."""
import json, os, re, shutil, socket, time
import server as S
from server import tool, ed, keep, RUN, Picture


@tool
def scene(action: str = 'new', like: str = '/Game/BrickRigs/Dev/Levels/TestLevel', vehicle: str = '', at: list = [0, 0, 100], yaw: float = 0.0):
    """Test scenes that never touch a stock level. new: opens an unsaved copy of a level (like; '' = empty). Refuses when the open level has unsaved changes. what: which level is open. In a running session vehicle: puts a saved vehicle (folder name in Saved/Vehicles) at a place. New vehicles are made with swktool's brchain tools."""
    if action == 'vehicle':
        return S.run_test('scene_vehicle', "def test(t):\n    v = t.vehicle(ARGS['v'], V(*ARGS['at']), ARGS['yaw']); yield t.wait(3)\n    n = len(t.bodies(v)); t.check('built', n > 0, v.get_name(), n, v.get_actor_location())\n", None, 20, {'v': vehicle, 'at': at, 'yaw': yaw})
    if action == 'what':
        return {'ok': True, 'level': ed('w = unreal.EditorLevelLibrary.get_editor_world()\nRESULT = w.get_path_name()')}
    r = ed('''
assert not E.worlds(), "stop the play session first"
L = unreal.EditorLoadingAndSavingUtils; m = [str(p.get_name()) for p in L.get_dirty_map_packages()]
open_ = unreal.EditorLevelLibrary.get_editor_world().get_outermost().get_name()
m = [x for x in m if not x.startswith("/Temp/")]
if m: RESULT = {"ok": False, "error": "the open level has unsaved changes", "levels": m}
else:
    w = L.new_map_from_template(A["p"], False) if A["p"] else L.new_blank_map(False)
    RESULT = {"ok": bool(w), "level": w.get_path_name() if w else None, "was": open_}
''', 120, p=like)
    return r


# ------------------------------------------------------------------------------------------------ before / after
def differ(a, b):
    from PIL import Image, ImageChops
    x, y = Image.open(a).convert('RGB'), Image.open(b).convert('RGB')
    if x.size != y.size:
        return None
    h = ImageChops.difference(x, y).convert('L').histogram(); n = sum(h)
    return {'mean': round(sum(i * c for i, c in enumerate(h)) / n, 2), 'pixels_changed_%': round(100 * sum(h[24:]) / n, 1)}


@tool
def test_compare(name: str, step: str, times: int = 3):
    """Did a change make it better, worse or slower? step 'before': runs a saved test a few times and keeps the results; make the change; step 'after': runs it again and compares checks, numbers noted under the same words, frame time and pictures. Differences smaller than the spread of the repeats are called noise."""
    d = os.path.join(RUN, 'cmp_' + re.sub(r'\W+', '_', name)); mine = os.path.join(d, step)
    if step not in ('before', 'after'):
        return {'ok': False, 'error': "step is 'before' or 'after'"}
    if step == 'after' and not os.path.isdir(os.path.join(d, 'before')):
        return {'ok': False, 'error': "run step 'before' first"}
    shutil.rmtree(mine, True); os.makedirs(mine)
    for i in range(times):
        r = S.test_run(name)
        if r.get('error'):
            return {'ok': False, 'error': 'run %d: %s' % (i + 1, r['error'])}
        for p in r.get('png', []):
            shutil.copy2(p, os.path.join(mine, '%d_%s' % (i, os.path.basename(p))))
        json.dump(r, open(os.path.join(mine, '%d.json' % i), 'w')); time.sleep(1.5)

    def numbers(which):
        out = {}
        for f in sorted(x for x in os.listdir(os.path.join(d, which)) if x.endswith('.json')):
            r = json.load(open(os.path.join(d, which, f)))
            for k, v in [('frame_ms', r['frame_ms'][0]), ('slow_frames_ms', r['frame_ms'][1])] + [(c['check'] + '|passed', float(c['ok'])) for c in r['checks']]:
                out.setdefault(k, []).append(v)
            for row in [[c['check']] + c['info'] for c in r['checks']] + [x[1:] for x in r['log']]:
                key = ' '.join(str(x) for x in row if isinstance(x, str) and not x.endswith('.png'))[:80]
                for j, v in enumerate(x for x in row if isinstance(x, (int, float)) and not isinstance(x, bool)):
                    out.setdefault('%s #%d' % (key, j + 1), []).append(v)
        return out
    now = numbers(step)
    if step == 'before':
        return {'ok': True, 'kept': {k: [round(min(v), 3), round(max(v), 3)] for k, v in now.items()}}
    old, rows = numbers('before'), []
    for k in now:
        if k in old:
            a, b = old[k], now[k]; ma, mb = sum(a) / len(a), sum(b) / len(b); apart = min(b) > max(a) or max(b) < min(a)
            if apart or k.startswith(('frame', 'slow')) or k.endswith('|passed'):
                rows.append({'what': k, 'before': round(ma, 3), 'after': round(mb, 3), 'real_change': apart})
    first = sorted(x for x in os.listdir(mine) if x.startswith('0_')); pics = [p for x in first for p in (os.path.join(d, 'before', x), os.path.join(mine, x)) if os.path.exists(p)]
    return Picture(ok=not any(x['what'].endswith('|passed') and x['after'] < x['before'] for x in rows), rows=rows, pictures={x: differ(os.path.join(d, 'before', x), os.path.join(mine, x)) for x in first if os.path.exists(os.path.join(d, 'before', x))}, png=pics[:4])


@tool
def perf(seconds: float = 5.0, bp: str = ''):
    """Speed of the running play session: frame times, how many actors of which kind each world has, and with bp how many of its nodes run per second (its busiest nodes). Numbers from the editor are slower than the game; compare them with each other only."""
    if bp:
        S.bp_trace(bp, 'start')
    r = S.run_test('perf', '''def test(t):
    yield t.wait(ARGS['s'])
    for w in E_worlds():
        n = {}
        for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor): n[a.get_class().get_name()] = n.get(a.get_class().get_name(), 0) + 1
        t.log.append(['actors', w.get_path_name(), sum(n.values()), dict(sorted(n.items(), key=lambda x: -x[1])[:12])])
'''.replace('E_worlds()', '__import__("ed").worlds()'), None, seconds + 20, {'s': seconds})
    if bp:
        n = S.bp_trace(action='stop')['nodes']; tot = sorted(((sum(x['runs'].values()), x['title'], x['id']) for x in n), reverse=True)
        r['nodes_per_second'] = round(sum(x[0] for x in tot) / seconds); r['busiest'] = [{'per_second': round(a / seconds, 1), 'node': b, 'id': c} for a, b, c in tot[:15]]
    return r


# ------------------------------------------------------------------------------------------------ materials, effects
@tool
def material(path: str, nodes: list = [], links: list = [], settings: dict = {}, clear: bool = False, save: bool = False):
    """Make a material or add to one. nodes: {id, type:'ScalarParameter' (any MaterialExpression name), x, y, props:{parameter_name, default_value, texture:'/Game/...', constant:[r,g,b,a] ...}}. links: [from, to] with from 'id' or 'id.OutputName' and to 'id.InputName' or a material pin: base_color, metallic, roughness, emissive_color, opacity, opacity_mask, normal, world_position_offset. settings: {blend_mode:'BLEND_TRANSLUCENT', shading_model:'MSM_UNLIT', two_sided:true, usage:['MATUSAGE_SKELETAL_MESH']}. Answers with parameters, instruction counts; without nodes it only reports."""
    if nodes or links or settings or clear:
        keep(path, 'material')
    r = ed('''
M = unreal.MaterialEditingLibrary; EA = unreal.EditorAssetLibrary; p = A["p"]
if not EA.does_asset_exist(p):
    assert A["n"], "no such material"
    d, n = p.rsplit("/", 1); unreal.AssetToolsHelpers.get_asset_tools().create_asset(n, d, unreal.Material, unreal.MaterialFactoryNew())
m = unreal.load_asset(p); base = m if isinstance(m, unreal.Material) else None; ids, bad = {}, []
assert base or not (A["n"] or A["l"] or A["c"]), "that is a material instance: change its parameters with ue_material_param"
if A["c"]: M.delete_all_material_expressions(m)
ENUM = {"blend_mode": unreal.BlendMode, "shading_model": unreal.MaterialShadingModel, "material_domain": unreal.MaterialDomain}
for k, v in A["s"].items():
    if k == "usage":
        for u in v: M.set_material_usage(m, getattr(unreal.MaterialUsage, u))
    else: m.set_editor_property(k, getattr(ENUM[k], v) if k in ENUM else v)
for n in A["n"]:
    e = M.create_material_expression(m, getattr(unreal, "MaterialExpression" + n["type"]), int(n.get("x", -400)), int(n.get("y", 0))); ids[n["id"]] = e
    for k, v in n.get("props", {}).items():
        if isinstance(v, str) and v.startswith("/"): v = unreal.load_asset(v)
        elif isinstance(v, list) and len(v) >= 3: v = unreal.LinearColor(*v)
        try: e.set_editor_property(k, v)
        except Exception as x: bad.append("%s.%s: %s" % (n["id"], k, str(x)[:160]))
for a, b in A["l"]:
    f, o = (a.split(".", 1) + [""])[:2]; pin = getattr(unreal.MaterialProperty, "MP_" + b.upper(), None)
    ok = M.connect_material_property(ids[f], o, pin) if pin is not None else M.connect_material_expressions(ids[f], o, ids[b.split(".")[0]], (b.split(".", 1) + [""])[1])
    if not ok: bad.append("no link %s -> %s" % (a, b))
if base and (A["n"] or A["l"] or A["s"] or A["c"]): M.recompile_material(m)
s = M.get_statistics(m); src = base or m
R = {"ok": not bad, "problems": bad, "scalars": [str(x) for x in M.get_scalar_parameter_names(src)], "vectors": [str(x) for x in M.get_vector_parameter_names(src)], "textures": [str(x) for x in M.get_texture_parameter_names(src)],
     "used_textures": [t.get_path_name() for t in M.get_used_textures(src)] if base else None, "pixel_instructions": s.num_pixel_shader_instructions, "vertex_instructions": s.num_vertex_shader_instructions, "samplers": s.num_samplers}
if A["save"] and not bad: R["saved"] = EA.save_loaded_asset(m, False)
RESULT = R
''', 200, p=path, n=nodes, l=links, s=settings, c=clear, save=save)
    for _ in range(20):          # the shader compiles for a moment after a change
        if r['pixel_instructions'] or r['problems']:
            break
        time.sleep(1); r.update(ed('s = unreal.MaterialEditingLibrary.get_statistics(unreal.load_asset(A["p"]))\nRESULT = {"pixel_instructions": s.num_pixel_shader_instructions, "vertex_instructions": s.num_vertex_shader_instructions, "samplers": s.num_samplers}', p=path))
    return r


@tool
def effect(path: str, change: dict = {}, save: bool = False):
    """A Cascade particle effect: its emitters and modules. change: {lifetime:[min,max], collision:{damping, max, ...} , alpha:[start, hold share, end], kill:[on_completed, on_deactivate], remove:true, emitters:[name starts]} for the emitters named (all of them without)."""
    if change:
        keep(path, 'effect')
    return ed('''
F = unreal.BRMKFxTools; p = unreal.load_asset(A["p"]); assert isinstance(p, unreal.ParticleSystem), "not a Cascade effect"
c = A["c"]; pre = c.get("emitters") or [str(x) for x in F.emitter_names(p)]; R = {"ok": True}
assert not (c and E.worlds()), "stop the play session first: changing an effect that is playing crashes the editor"
if "lifetime" in c: R["lifetime"] = F.set_lifetime(p, pre, *c["lifetime"])
if "alpha" in c: R["alpha"] = F.set_alpha_hold_fade(p, pre, *c["alpha"])
if "kill" in c: R["kill"] = F.set_kill_flags(p, pre, *c["kill"])
if c.get("remove"):
    assert c.get("emitters"), "say which emitters"
    R["removed"] = F.remove_emitters(p, pre)
R["modules"] = [str(x) for x in F.describe_modules(p)][:80]
if A["save"] and c: R["saved"] = unreal.EditorAssetLibrary.save_loaded_asset(p, False)
RESULT = R
''', p=path, c={k: v for k, v in change.items()}, save=save)


# ------------------------------------------------------------------------------------------------ menus / HUD, animations
@tool
def widget(wbp: str, name: str = '', get: list = [], set: dict = {}, save: bool = False):
    """A menu or HUD Blueprint: lists its parts, or reads / changes values of one part (name): {'text': 'Fire', 'render_opacity': 0.5, 'visibility': 'HIDDEN', 'slot.position': [x, y], 'slot.size': [w, h], 'color_and_opacity': [r,g,b,a]}. New parts are not possible from here; what it looks like: play_view."""
    if set:
        keep(wbp, 'widget')
    return ed('''
b = unreal.load_asset(A["b"]); assert b, "no such asset"; pre = b.get_path_name() + ":WidgetTree."
W = {}
for w in unreal.ObjectIterator(unreal.Widget):
    q = w.get_path_name()
    if q.startswith(pre): W[q[len(pre):]] = w
if not A["n"]:
    RESULT = {"ok": True, "parts": [{"name": k, "class": w.get_class().get_name(), "in": w.get_parent().get_name() if w.get_parent() else None} for k, w in W.items()]}
else:
    w = W[A["n"]]; R = {"ok": True}
    assert not (A["s"] and E.worlds()), "stop the play session first"
    for k, v in A["s"].items():
        o = w
        if k.startswith("slot."):
            o = w.get_editor_property("slot"); k = k[5:]; getattr(o, "set_" + k)(unreal.Vector2D(*v) if isinstance(v, list) and len(v) == 2 else v); continue
        old = o.get_editor_property(k)
        if isinstance(old, unreal.EnumBase): v = getattr(type(old), v)
        elif isinstance(old, unreal.SlateColor): v = unreal.SlateColor(unreal.LinearColor(*v))
        elif isinstance(old, unreal.LinearColor): v = unreal.LinearColor(*v)
        elif isinstance(old, unreal.Text): v = unreal.Text(v)
        o.set_editor_property(k, v)
    for k in list(A["g"]) + [k for k in A["s"] if not k.startswith("slot.")]: R[k] = E.simple(w.get_editor_property(k))
    if A["s"]:
        R["compile"] = json.loads(D.compile(b)); R["ok"] = R["compile"]["ok"]
        if A["save"] and R["ok"]: R["saved"] = unreal.EditorAssetLibrary.save_loaded_asset(b, False)
    RESULT = R
''', b=wbp, n=name, g=get, s=set, save=save)


@tool
def animation(path: str, bones: list = [], times: list = [], notify: dict = {}, rate: float = 0.0, save: bool = False):
    """An animation: length, frames, speed, notifies, bone names; with bones and times their place in each of these moments (cm and degrees, relative to the parent bone). notify: {name, time} adds one, rate changes its speed."""
    if notify or rate:
        keep(path, 'animation')
    return ed('''
L = unreal.AnimationLibrary; a = unreal.load_asset(A["p"]); assert isinstance(a, unreal.AnimSequence), "not an animation"
if A["r"]: L.set_rate_scale(a, A["r"])
if A["n"]:
    if not L.is_valid_anim_notify_track_name(a, "1"): L.add_animation_notify_track(a, "1")
    L.add_animation_notify_event(a, "1", A["n"]["time"], getattr(unreal, "AnimNotify"))
R = {"ok": True, "seconds": round(L.get_sequence_length(a), 3), "frames": L.get_num_frames(a), "speed": L.get_rate_scale(a), "root_motion": L.is_root_motion_enabled(a), "notifies": [[str(x.notify_name), round(L.get_anim_notify_event_trigger_time(x), 3)] for x in L.get_animation_notify_events(a)],
     "curves": [str(x) for x in L.get_animation_curve_names(a, unreal.RawCurveTrackTypes.RCT_FLOAT)]}
if not A["b"]: R["bones"] = [str(x) for x in L.get_animation_track_names(a)]
R["poses"] = {b: [[t, E.simple(L.get_bone_pose_for_time(a, b, t, False).translation), E.simple(L.get_bone_pose_for_time(a, b, t, False).rotation.rotator())] for t in A["t"]] for b in A["b"]}
if A["save"] and (A["n"] or A["r"]): R["saved"] = unreal.EditorAssetLibrary.save_loaded_asset(a, False)
RESULT = R
''', p=path, b=bones, t=times, n=notify, r=rate, save=save)


# ------------------------------------------------------------------------------------------------ own maps
@tool
def map_check(select: bool = False):
    """Looks over the open level for the usual mistakes: meshes missing, without collision, floating (nothing below within 3 m), two of the same in one place, far outside, spawn points inside something. select marks them in the editor. Changes nothing."""
    return ed('''
w = unreal.EditorLevelLibrary.get_editor_world(); out, bad, seen = {}, [], {}
def add(k, a):
    out.setdefault(k, []).append(a.get_actor_label()); bad.append(a)
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1; N = unreal.DrawDebugTrace.NONE
for a in unreal.EditorLevelLibrary.get_all_level_actors():
    if isinstance(a, unreal.StaticMeshActor):
        c = a.static_mesh_component; m = c.get_editor_property("static_mesh")
        if not m: add("no mesh", a); continue
        if c.get_collision_enabled() == unreal.CollisionEnabled.NO_COLLISION: add("no collision", a)
        o, e = a.get_actor_bounds(False); k = (m.get_name(),) + tuple(int(round(x)) for x in a.get_actor_location().to_tuple() + a.get_actor_rotation().to_tuple())
        if k in seen: add("twice in one place", a)
        seen[k] = 1
        if max(abs(o.x), abs(o.y), abs(o.z)) > 2000000: add("very far out", a)
        h = unreal.SystemLibrary.box_trace_single(w, o, o - unreal.Vector(0, 0, e.z + 300), unreal.Vector(max(1, e.x * .9), max(1, e.y * .9), 1), unreal.Rotator(), TQ, False, [a], N, True)
        if h is None and e.x < 50000: add("floating", a)
    elif isinstance(a, unreal.PlayerStart):
        p = a.get_actor_location()
        if unreal.SystemLibrary.sphere_trace_single(w, p, p + unreal.Vector(0, 0, 1), 30, TQ, False, [a], N, True) is not None: add("spawn point inside something", a)
if A["s"]: unreal.EditorLevelLibrary.set_selected_level_actors(bad)
RESULT = {"ok": True, "level": w.get_name(), "checked": len(seen), "found": {k: {"count": len(v), "first": v[:15]} for k, v in out.items()}}
''', 200, s=select)


# ------------------------------------------------------------------------------------------------ straight out of an open Blender
@tool
def from_blender(folder: str, name: str, objects: list = [], replace: bool = False, skeletal: bool = False, collision: bool = True):
    """Take objects out of the Blender window that is open now (its Blender MCP add-on must be on) into the editor. objects: names, else what is selected there. Writes a copy; the open Blender file is not saved or changed."""
    f = os.path.join(RUN, 'open_blender.blend').replace('\\', '/')
    if os.path.exists(f):
        os.remove(f)
    code = 'import bpy\nnames=%r\nobs=set(bpy.data.objects[n] for n in names) if names else set(bpy.context.selected_objects)\nobs|={c for o in list(obs) for c in o.children_recursive}\nassert obs, "nothing selected in Blender"\nif bpy.context.mode!="OBJECT": bpy.ops.object.mode_set(mode="OBJECT")\ns=bpy.data.scenes.new("brmk_out")\ntry:\n    for o in obs: s.collection.objects.link(o)\n    bpy.data.libraries.write(%r, {s}, fake_user=False, path_remap="ABSOLUTE")\nfinally:\n    bpy.data.scenes.remove(s)\nresult={"objects":[o.name for o in obs]}' % (list(objects), f)
    try:
        with socket.create_connection(('127.0.0.1', int(os.environ.get('BLENDER_MCP_PORT', 9876))), 5) as c:
            c.settimeout(120); c.sendall(json.dumps({'type': 'execute', 'code': code, 'strict_json': False}).encode() + b'\0'); buf = b''
            while b'\0' not in buf:
                part = c.recv(65536)
                if not part:
                    break
                buf += part
    except OSError:
        return {'ok': False, 'error': 'no open Blender answers: start Blender with its MCP add-on on, or give the saved .blend to import_file'}
    r = json.loads(buf.split(b'\0')[0].decode() or '{}')
    if r.get('status') != 'ok' or not os.path.exists(f):
        return {'ok': False, 'error': 'Blender: ' + str(r.get('message') or r)[-600:]}
    import assets
    return assets.import_file(f, folder, name, replace=replace, skeletal=skeletal, collision=collision)
