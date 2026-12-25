"""brmk-dev, second part: files in and out (Blender, pictures, sound), cooking and installing, conflicts between paks, live values, speed."""
import glob, json, os, re, shutil, subprocess, sys, time
import server as S
from server import tool, ed, keep, ROOT, RUN, KIT, Picture
BLENDER = os.environ.get('BRMK_BLENDER', r'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe')
GAME = os.environ.get('BRMK_GAME', r'C:\Program Files (x86)\Steam\steamapps\common\Brick Rigs\BrickRigs')
TOOLS_DIR = S.CFG['tools']
NOWIN = 0x08000000
MESH = ('blend', 'fbx', 'glb', 'gltf', 'obj', 'stl', 'ply', 'usd', 'usdz', 'usdc', 'abc')
PIC = ('png', 'jpg', 'jpeg', 'webp', 'tif', 'tiff', 'bmp', 'psd', 'gif', 'tga', 'dds')
SND = ('wav', 'mp3', 'ogg', 'flac', 'm4a', 'aac', 'opus', 'wma', 'mp4', 'mkv', 'webm', 'mov')


def ext(p):
    return os.path.splitext(p)[1][1:].lower()


def blender(src, dst, names=''):
    r = subprocess.run([BLENDER, '-b', '--factory-startup', '-P', os.path.join(S.HERE, 'blend.py'), '--', src, dst, names], capture_output=True, text=True, errors='replace', timeout=300, creationflags=NOWIN)
    m = re.search(r'BLEND_OK (\d+) (\d+) (.*)', r.stdout)
    if not m or not os.path.exists(dst):
        raise RuntimeError('Blender: ' + (r.stderr or r.stdout)[-600:])
    return {'objects': int(m.group(1)), 'faces': int(m.group(2)), 'first_object_size_m': m.group(3)}


@tool
def convert(src: str, dst: str, objects: str = ''):
    """Convert a file on disk. 3D: blend, fbx, glb, gltf, obj, stl, ply, usd, abc -> fbx, glb, obj, blend (objects = comma list of names, else all visible). Pictures: png, jpg, webp, tif, psd, tga, dds, bmp to each other. Sound (also out of a video): anything ffmpeg reads -> wav (16 bit), ogg, flac, mp3. The source is never changed."""
    a, b = ext(src), ext(dst); info = {}
    if not os.path.isfile(src):
        return {'ok': False, 'error': 'no such file: ' + src}
    if os.path.exists(dst):
        return {'ok': False, 'error': 'already there: ' + dst}
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    if a in MESH and b in ('fbx', 'glb', 'obj', 'blend'):
        info = blender(src, dst, objects)
    elif a in PIC and b in PIC:
        from PIL import Image
        im = Image.open(src); im = im.convert('RGB' if b in ('jpg', 'jpeg') or im.mode in ('RGB', 'CMYK', 'YCbCr') else 'RGBA'); im.save(dst); info = {'size': im.size}
    elif a in SND and b in ('wav', 'ogg', 'flac', 'mp3'):
        r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', src, '-vn'] + (['-c:a', 'pcm_s16le'] if b == 'wav' else []) + [dst], capture_output=True, text=True, creationflags=NOWIN)
        if r.returncode:
            return {'ok': False, 'error': r.stderr[-500:]}
    else:
        return {'ok': False, 'error': 'cannot turn .%s into .%s' % (a, b)}
    return dict(ok=True, file=dst, bytes=os.path.getsize(dst), **info)


@tool
def import_file(src: str, folder: str, name: str = '', objects: str = '', replace: bool = False, skeletal: bool = False, scale: float = 1.0, collision: bool = True, normal_map: bool = False):
    """Bring a file from Blender or any other app into the editor and save it, converting it first if needed: 3D (blend, fbx, glb, obj, stl, usd ...), pictures, sound. folder is /Game/...; objects = only these from a .blend. The mesh keeps its real size (1 m = 100 cm); scale multiplies it. An asset of that name is only replaced with replace=true (backed up first). For something open in Blender, save a copy with the Blender tools first and give that file."""
    a = ext(src); name = re.sub(r'\W+', '_', name or os.path.splitext(os.path.basename(src))[0]); dst = folder.rstrip('/') + '/' + name
    if not folder.startswith('/') or not os.path.isfile(src):
        return {'ok': False, 'error': 'folder must be a /Game/... path and src an existing file'}
    if re.match(r'/Game/BrickRigs(/|$)', folder) and not replace:
        return {'ok': False, 'error': 'that is the stock game folder; use a mod folder, or replace=true if you really mean to override a stock asset'}
    old = ed('RESULT = unreal.EditorAssetLibrary.does_asset_exist(A["p"])', p=dst)
    if old:
        if not replace:
            return {'ok': False, 'error': dst + ' exists; replace=true to overwrite it'}
        keep(dst, 'import')
    tmp = os.path.join(RUN, 'in'); shutil.rmtree(tmp, True); os.makedirs(tmp)
    kind, want = ('mesh', 'fbx') if a in MESH else ('texture', 'png') if a in PIC else ('sound', 'wav') if a in SND else (None, None)
    if not kind:
        return {'ok': False, 'error': 'unknown file type .' + a}
    f = os.path.join(tmp, name + '.' + want); info = {}
    if a == want and not objects:
        shutil.copy2(src, f)
        if kind == 'sound':
            os.remove(f); info = convert(src, f)
    else:
        info = convert(src, f, objects)
    if info and not info['ok']:
        return info
    r = ed('''
assert not E.worlds(), "stop the play session first"
t = unreal.AssetImportTask()
for k, v in (("filename", A["f"]), ("destination_path", A["d"]), ("destination_name", A["n"]), ("automated", True), ("replace_existing", True), ("save", True)): t.set_editor_property(k, v)
if A["kind"] == "mesh":
    u = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", A["sk"]), ("import_materials", not A["old"]), ("import_textures", not A["old"]), ("import_animations", A["sk"]), ("automated_import_should_detect_type", False),
                 ("mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH if A["sk"] else unreal.FBXImportType.FBXIT_STATIC_MESH)): u.set_editor_property(k, v)
    s = u.skeletal_mesh_import_data if A["sk"] else u.static_mesh_import_data
    s.set_editor_property("import_uniform_scale", A["scale"])
    if not A["sk"]:
        s.set_editor_property("combine_meshes", True); s.set_editor_property("auto_generate_collision", A["col"])
    t.set_editor_property("options", u)
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
out = []
for p in list(t.get_editor_property("imported_object_paths")):
    o = unreal.load_asset(p); i = {"asset": p, "class": o.get_class().get_name()}
    if isinstance(o, unreal.StaticMesh):
        b = o.get_bounding_box(); i["size_cm"] = [round(q, 1) for q in (b.max - b.min).to_tuple()]; i["materials"] = [str(m.material_interface.get_name()) if m.material_interface else None for m in o.static_materials]
    if isinstance(o, unreal.Texture2D):
        i["size"] = [o.blueprint_get_size_x(), o.blueprint_get_size_y()]
        if A["nm"]:
            o.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP); o.set_editor_property("srgb", False); unreal.EditorAssetLibrary.save_loaded_asset(o)
    if isinstance(o, unreal.SoundWave): i["seconds"] = round(o.get_editor_property("duration"), 2)
    out.append(i)
RESULT = out
''', 300, f=f, d=folder.rstrip('/'), n=name, kind=kind, sk=skeletal, scale=scale, col=collision, nm=normal_map, old=old)
    return {'ok': bool(r), 'imported': r, 'converted': info or None, 'error': None if r else 'the editor imported nothing, see its log'}


@tool
def export_asset(asset: str, dst: str):
    """Take a mesh, texture or sound out of the editor into a file for another app. Mesh (static or skeletal): fbx, blend, glb, obj. Texture: png, tga, jpg. Sound: wav, ogg, mp3."""
    if os.path.exists(dst):
        return {'ok': False, 'error': 'already there: ' + dst}
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True); tmp = os.path.join(RUN, 'out'); shutil.rmtree(tmp, True); os.makedirs(tmp)
    r = ed('''
o = unreal.load_asset(A["a"]); assert o, "no such asset"
c = {"StaticMesh": ("fbx", unreal.StaticMeshExporterFBX), "SkeletalMesh": ("fbx", unreal.SkeletalMeshExporterFBX), "Texture2D": ("tga", unreal.TextureExporterTGA), "SoundWave": ("wav", unreal.SoundExporterWAV)}.get(o.get_class().get_name())
assert c, "cannot export a " + o.get_class().get_name()
fo = unreal.FbxExportOption(); fo.set_editor_property("collision", False); t = unreal.AssetExportTask(); f = A["t"] + "/x." + c[0]
for k, v in (("object", o), ("filename", f), ("automated", True), ("prompt", False), ("replace_identical", True)) + ((("options", fo),) if c[0] == "fbx" else (("exporter", c[1]()),)): t.set_editor_property(k, v)
RESULT = f if unreal.Exporter.run_asset_export_task(t) else None
''', 200, a=asset, t=tmp.replace('\\', '/'))
    if not r or not os.path.exists(r):
        return {'ok': False, 'error': 'the editor could not export it'}
    if ext(r) == ext(dst):
        shutil.copy2(r, dst); return {'ok': True, 'file': dst, 'bytes': os.path.getsize(dst)}
    return convert(r, dst)


# ------------------------------------------------------------------------------------------------ cook, pack, install
def running(exe):
    return exe.lower() in subprocess.run(['tasklist', '/fi', 'imagename eq ' + exe], capture_output=True, text=True, creationflags=NOWIN).stdout.lower()


def same_ini():
    """the game writes LastPIEUGCFile at every play session; the cooker then throws its whole cache away. Put the value of the last cook back"""
    ini = os.path.join(ROOT, 'Saved', 'Config', 'Windows', 'Game.ini'); old = os.path.join(ROOT, 'Saved', 'Cooked', 'WindowsNoEditor', 'BrickRigs', 'Metadata', 'CookedIniVersion.txt')
    if not (os.path.exists(ini) and os.path.exists(old)):
        return None
    m = re.search(r'LastPIEUGCFile:0=(.*)', open(old, encoding='utf-8', errors='replace').read()) or re.search(r'LastPIEUGCFile[^=\n]*=(.*)', open(old, encoding='utf-8', errors='replace').read())
    raw = open(ini, 'rb').read(); enc = 'utf-16' if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8'; t = raw.decode(enc)
    n = re.search(r'(?m)^LastPIEUGCFile=(.*?)\r?$', t)
    if not m or not n or n.group(1).strip() == m.group(1).strip():
        return False
    open(ini, 'wb').write((t[:n.start(1)] + m.group(1).strip() + t[n.end(1):]).encode(enc))
    return True


@tool
def build_mod(script: str = S.CFG['build_mod'][0], cook: str = S.CFG['build_mod'][1], pak: str = S.CFG['build_mod'][2], install: bool = False):
    """Cook, pack and (install=true) put a mod's pak into the game: only when the game is closed, with the old pak kept next to the new one in BRMK/pak. script is in BRMK/tools, cook a .sh that cooks its packages. Runs in the background: call build_status for the result."""
    if S.ue_live.editor_running() and ed('RESULT = bool(E.worlds())'):
        return {'ok': False, 'error': 'a play session is running; cooking next to it has crashed the editor'}
    S.quiet.room(8, 'cooking')
    log = os.path.join(RUN, 'build.json')
    if os.path.exists(log) and json.load(open(log)).get('state') == 'running' and time.time() - os.path.getmtime(log) < 1800:
        return {'ok': False, 'error': 'a build is already running'}
    json.dump({'state': 'running', 'since': time.time()}, open(log, 'w'))
    subprocess.Popen([sys.executable, os.path.join(S.HERE, 'build.py'), script, cook, pak, '1' if install else '0'], creationflags=NOWIN)
    return {'ok': True, 'started': True}


@tool
def build_status():
    """How the last build_mod went or how far it is."""
    p = os.path.join(RUN, 'build.json')
    return dict(json.load(open(p)), ok=True) if os.path.exists(p) else {'ok': True, 'state': 'none yet'}


def mod_paks():
    return [p for p in sorted(glob.glob(os.path.join(GAME, 'Content', 'Paks', '**', '*.pak'), recursive=True)) if not os.path.basename(p).lower().startswith(('brickrigs-', 'pakchunk'))]


def pak_files(p):
    """{BrickRigs/Content/X/Y: fingerprint} of the assets in a pak, without their extension"""
    exe = next(x for x in S.CFG['unrealpak'] if os.path.exists(x))
    r = subprocess.run([exe, p, '-List'], capture_output=True, text=True, errors='replace', creationflags=NOWIN).stdout
    root = (re.search(r'Mount point (\S+)', r) or [0, ''])[1]; out = {}
    for f, sha in re.findall(r'"([^"]+)\.(?:uasset|umap|uexp|ubulk)".*?sha1: (\w+)', r):
        k = (root + f).replace('../', ''); out[k] = out.get(k, '') + sha[:12]
    return out


@tool
def mod_conflicts(asset: str = ''):
    """Which installed paks replace the same game file (the one later in the alphabet with _P normally wins), or with asset (/Game/... or part of a name) who ships it, and what in the editor uses it."""
    who = {}; paks = []
    for p in mod_paks():
        paks.append(os.path.basename(p))
        for f in pak_files(p):
            who.setdefault(f, []).append(os.path.basename(p))
    if asset:
        q = asset.replace('/Game/', '').lower(); out = {'shipped_by': {k: v for k, v in who.items() if q in k.lower()}}
        if asset.startswith('/') and S.ue_live.editor_running():
            out['used_by'] = ed('RESULT = [str(x) for x in unreal.EditorAssetLibrary.find_package_referencers_for_asset(A["a"], False)][:80]', a=asset)
        return dict(ok=True, paks=paks, **out)
    return {'ok': True, 'paks': paks, 'shared': {k: v for k, v in who.items() if len(v) > 1}}


# ------------------------------------------------------------------------------------------------ while it runs
@tool
def live(target: str, set: dict = {}, get: list = [], player: int = -1):
    """Read or change values on objects of the running play session, to tune things while they run. target: class path (all of them) or a part of an actor's name. set: {property: value}. player: only that player's world, -1 = the server's. Nothing is saved: write what you like back into the Blueprint afterwards."""
    return {'ok': True, 'objects': ed('''
w = E.server() if A["p"] < 0 else E.players()[A["p"]][0]
assert w, "no play session"
o = list(unreal.GameplayStatics.get_all_actors_of_class(w, unreal.load_class(None, A["t"]))) if A["t"].startswith("/") else [a for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor) if A["t"].lower() in a.get_name().lower()]
def fit(a, k, v):
    old = a.get_editor_property(k)
    if isinstance(old, (unreal.Vector, unreal.LinearColor)): return type(old)(*v)
    if isinstance(old, unreal.Rotator): return unreal.Rotator(roll=v[0], pitch=v[1], yaw=v[2])
    if isinstance(old, unreal.Object) or (isinstance(v, str) and v.startswith("/")): return unreal.load_asset(v)
    return v
out = []
for a in o[:60]:
    for k, v in A["s"].items(): a.set_editor_property(k, fit(a, k, v))
    out.append(dict({"name": a.get_name(), "at": E.simple(a.get_actor_location())}, **{k: E.simple(a.get_editor_property(k)) for k in list(A["g"]) + list(A["s"])}))
RESULT = out
''', t=target, s=set, g=get, p=player)}


@tool
def sounds(player: int = 0):
    """Which sounds of a play session are playing now: the sound, what it hangs on, how far it is from that player, its volume."""
    return {'ok': True, 'playing': ed('''
w, pc = E.players()[A["p"]]; me = pc.get_controlled_pawn().get_actor_location(); out = []
for c in unreal.ObjectIterator(unreal.AudioComponent):
    if c.get_world() == w and c.is_playing():
        s = c.get_editor_property("sound"); o = c.get_owner()
        out.append({"sound": s.get_name() if s else None, "on": o.get_name() if o else None, "meters": round((c.get_world_location() - me).length() / 100, 1), "volume": round(c.get_editor_property("volume_multiplier"), 2)})
RESULT = sorted(out, key=lambda x: x["meters"])[:60]
''', p=player), 'note': 'sounds played with Play Sound at Location have no component and are not listed'}
