"""brmk-dev: MCP server on stdin/stdout for working in the Brick Rigs ModKit editor. Sits beside the brmk plugin, changes nothing of it.
Register:  claude mcp add -s user brmk-dev -- python <this folder>\\server.py      Where things are on this computer: config.json (see config.example.json)
A tool is a function under @tool: its signature is the schema, its docstring the description."""
import base64, ctypes, inspect, json, os, re, shutil, subprocess, sys, time, traceback
from ctypes import wintypes
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ue_live, quiet
CFG = os.path.join(HERE, 'config.json'); CFG = json.load(open(CFG if os.path.exists(CFG) else os.path.join(HERE, 'config.example.json'), encoding='utf-8'))
KIT = os.environ.get('BRMK_KIT', CFG['kit'])
ROOT = os.path.join(KIT, 'BrickRigs'); LOG = os.path.join(ROOT, 'Saved', 'Logs', 'BrickRigs.log'); CONTENT = os.path.join(ROOT, 'Content')
RUN, TESTS, HIST = os.path.join(HERE, '_run'), os.path.join(HERE, 'tests'), os.path.join(HERE, '..', 'history')
STOP = os.path.join(RUN, 'STOP'); STATUS = os.path.join(RUN, 'status.json')
for d in (RUN, TESTS, HIST):
    os.makedirs(d, exist_ok=True)
free = False          # an answer that needs no turn is being worked out
SESSION = ue_live.Session(project='BrickRigs', timeout=600)
TOOLS = {}
RARE = ('real_check', 'speed_check', 'build_point', 'bp_rewrite', 'test_film', 'line', 'bp_guard', 'bp_read', 'bp_edit', 'bp_history', 'convert', 'export_asset', 'mod_conflicts', 'sounds', 'live', 'map_check', 'test_compare', 'effect', 'animation', 'widget', 'from_blender', 'panel', 'play_view', 'build_status', 'perf', 'scene')          # not in the list, to keep it short: help shows them, do runs them
TYPES = {str: 'string', int: 'integer', float: 'number', bool: 'boolean', list: 'array', dict: 'object'}


def tool(f):
    TOOLS[f.__name__] = f
    return f


class Picture(dict):
    """a result with images: keys + 'png': [paths]"""


def ed(body, timeout=120, **v):
    """run code in the editor with ed.py loaded as E and the variables given; the code sets RESULT"""
    head = ('import sys, json, unreal\nif %r not in sys.path: sys.path.insert(0, %r)\nimport importlib, ed as E\n'
            'import os as _o\nif _o.path.normcase(_o.path.dirname(_o.path.abspath(E.__file__))) != _o.path.normcase(%r) and not E.Run.now:          # another copy of these tools was here before: its results would go to its folder\n    sys.path.remove(%r); sys.path.insert(0, %r); del sys.modules["ed"]; import ed as E\n'
            'import os as _o\n_m = _o.path.getmtime(E.__file__)\nif getattr(E, "_m", None) != _m and not E.Run.now: importlib.reload(E); E._m = _m\n'
            'A = json.loads(%r)\nD = E.D\n' % (HERE, HERE, HERE, HERE, HERE, json.dumps(v)))
    if not quiet.held and not free:          # a script of its own: it keeps its turn until it ends
        quiet.take(os.path.basename(sys.argv[0]) or 'script')
    r = SESSION.py(head + body, timeout)
    if not r.get('ok'):
        out = [str(x.get('output', x)) if isinstance(x, dict) else str(x) for x in r.get('output') or []]
        last = '\n'.join(out).strip().rsplit('\n', 1)[-1]
        if re.match(r'(RuntimeError|AssertionError): .', last):          # said on purpose by ed.py: the way there does not matter
            raise RuntimeError(last.split(': ', 1)[1])
        raise RuntimeError(('\n'.join(out)[-1500:] or r.get('error') or 'no answer from the editor') + ('' if ue_live.editor_running() else '\n(the editor is not running: editor_start)'))
    return r.get('py_result')


# ------------------------------------------------------------------------------------------------ Blueprints
def load(bp):
    return 'bp = unreal.load_asset(A["bp"])\nassert isinstance(bp, unreal.Blueprint), "not a Blueprint: " + A["bp"]\n'


def disk(pkg):
    pkg = pkg.split('.')[0]
    if pkg.startswith('/Game/'):
        return os.path.join(CONTENT, pkg[6:].replace('/', os.sep) + '.uasset')
    m = re.match(r'/(\w[\w-]*)/(.*)', pkg)
    return os.path.join(ROOT, 'Mods', m.group(1), 'Content', m.group(2).replace('/', os.sep) + '.uasset')


def keep(pkg, why):
    """copy of the asset as it is on disk now, before it is changed"""
    src = disk(pkg)
    if not os.path.exists(src):
        return None
    d = os.path.join(HIST, pkg.split('.')[0].strip('/').replace('/', '__')); os.makedirs(d, exist_ok=True)
    data = open(src, 'rb').read(); old = sorted(x for x in os.listdir(d) if x.endswith('.uasset'))
    if old and open(os.path.join(d, old[-1]), 'rb').read() == data:
        return old[-1]
    n = time.strftime('%Y%m%d_%H%M%S') + '_' + re.sub(r'\W+', '-', why)[:40] + '.uasset'
    shutil.copy2(src, os.path.join(d, n))
    return n


@tool
def bp_read(bp: str, graph: str = 'EventGraph', filter: str = '', near: str = '', depth: int = 1, full: bool = False):
    """Nodes of a Blueprint graph with ids, pins, values and links. bp: /Game/... path. filter: text in the node's title or class. near: a node id, with everything up to depth links around it. Without filter or near only a short list comes back. graph '?' lists the graphs."""
    if graph == '?':
        return ed(load(bp) + 'RESULT = {"graphs": list(unreal.BRMKBlueprintTools.list_graphs(bp)), "variables": list(unreal.BRMKBlueprintTools.list_variables(bp))}', bp=bp)
    r = json.loads(ed(load(bp) + 'RESULT = D.read_graph(bp, A["g"], A["f"], A["n"], A["d"])', bp=bp, g=graph, f=filter, n=near, d=depth))
    if r['ok'] and not (filter or near or full):
        r['nodes'] = ['%s  %s  (%s)' % (n['id'], n['title'], n['class']) for n in r['nodes']]
    elif r['ok']:
        for n in r['nodes']:
            n['pins'] = [p for p in n['pins'] if not (p.get('hidden') and not p.get('links'))]
    return r


def ref(owner, name):
    return '(MemberName="%s",bSelfContext=True)' % name if not owner else '(MemberParent=Class\'"%s"\',MemberName="%s")' % (owner, name)


def spell(op):
    """the short forms of an 'add' into node class + properties"""
    o = dict(op); k = o.pop('kind', None)
    if o.get('op') != 'add' or not k:
        return [o]
    more = []
    P = o.setdefault('props', {}); cls = o.pop('class', ''); name = o.pop('name', '')
    if k == 'call':
        o['node'] = o.get('node', 'K2Node_CallArrayFunction' if cls.endswith('KismetArrayLibrary') else 'K2Node_CallFunction'); P['FunctionReference'] = ref(cls, name)
        if name == 'Array_Get' and cls.endswith('KismetArrayLibrary'):          # pins: Array, Dimension 1, Output
            o['node'] = 'K2Node_GetArrayItem'; del P['FunctionReference']
    elif k == 'event':
        o['node'] = 'K2Node_Event'; P['EventReference'] = ref(cls, name); P['bOverrideFunction'] = 'True'
    elif k == 'custom_event':
        o['node'] = 'K2Node_CustomEvent'; P['CustomFunctionName'] = name
        net = {'multicast': 0x4040, 'server': 0x200040, 'client': 0x1000040}.get(o.pop('net', ''), 0)
        if net:
            P['FunctionFlags'] = str(net | (0x80 if o.pop('reliable', False) else 0))
    elif k in ('get', 'set'):
        o['node'] = 'K2Node_Variable' + k.capitalize(); P['VariableReference'] = ref(cls, name)
    elif k == 'cast':
        o['node'] = 'K2Node_DynamicCast'; P['TargetType'] = 'Class\'"%s"\'' % cls
    elif k == 'macro':
        lib = cls or '/Engine/EditorBlueprintResources/StandardMacros.StandardMacros'
        o['node'] = 'K2Node_MacroInstance'; P['MacroGraphReference'] = '(MacroGraph=EdGraph\'"%s:%s"\',GraphBlueprint=Blueprint\'"%s"\')' % (lib, name, lib)
    elif k in ('make', 'break'):
        o['node'] = 'K2Node_%sStruct' % k.capitalize(); P['StructType'] = 'ScriptStruct\'"%s"\'' % cls
    elif k in ('branch', 'sequence', 'self', 'make_array', 'spawn', 'widget', 'component', 'reroute', 'comment', 'select'):
        o['node'] = {'branch': 'K2Node_IfThenElse', 'sequence': 'K2Node_ExecutionSequence', 'self': 'K2Node_Self', 'make_array': 'K2Node_MakeArray', 'spawn': 'K2Node_SpawnActorFromClass', 'widget': 'K2Node_CreateWidget', 'component': 'K2Node_AddComponentByClass', 'reroute': 'K2Node_Knot',
                     'comment': 'EdGraphNode_Comment', 'select': 'K2Node_Select'}[k]
        if k == 'comment':
            P['NodeComment'] = name; P['NodeWidth'] = str(o.pop('w', 400)); P['NodeHeight'] = str(o.pop('h', 200))
        if k in ('spawn', 'widget', 'component') and cls:
            more.append({'op': 'set', 'id': o['id'], 'pin': 'Class', 'value': cls})
    else:
        raise ValueError('unknown kind: ' + k)
    vals = o.pop('values', {})
    return [o] + more + [{'op': 'set', 'id': o['id'], 'pin': p, 'value': str(v)} for p, v in vals.items()]


@tool
def bp_edit(bp: str, ops: list, graph: str = 'EventGraph', compile: bool = True, save: bool = False):
    """Edit single nodes of a Blueprint graph; all ops together are one undo step, and if one fails nothing is changed. The file is backed up first (bp_history). Ids of new nodes are names you choose, usable in later ops; existing nodes by the id bp_read gives.
    {op:add, id, kind, x, y, values:{pin: value}} with kind: call (class '/Script/Engine.Actor', name; class '' = own function), event (class, name), custom_event (name, params:[{name,type,of?,array?}], net: multicast|server|client, reliable), get / set (name, class ''=own), branch, sequence, self, cast (class), macro (name, e.g. ForEachLoop), make / break (class = struct path), make_array, spawn / component (class), select, reroute, comment (name, w, h). Or any node: {op:add, id, node:'K2Node_...', props:{property: text}}.
    {op:connect, from:'id.pin', to:'id.pin'} (output to input; exec pins are 'then' and 'execute'), {op:break, id, pin}, {op:set, id, pin, value}, {op:delete, id}, {op:move, id, x, y}, {op:add_pin, id}, {op:refresh, id}."""
    flat = [x for o in ops for x in spell(o)]; kept = keep(bp, 'edit')
    r = json.loads(ed(load(bp) + 'RESULT = D.edit_graph(bp, A["g"], A["o"])', bp=bp, g=graph, o=json.dumps(flat))); r['backup'] = kept
    if not r['ok']:
        r['op'] = flat[r['failed_op']] if 'failed_op' in r else None
        return r
    if compile:
        r['compile'] = bp_compile(bp, save); r['ok'] = r['compile']['ok']
    return r


@tool
def bp_compile(bp: str, save: bool = False):
    """Compile a Blueprint: errors and warnings with the node they belong to. save writes it to disk if it compiled (stop play first)."""
    if save:
        keep(bp, 'save')
    r = json.loads(ed(load(bp) + 'RESULT = D.compile(bp)', bp=bp))
    if save and r['ok']:
        r['saved'] = ed(load(bp) + 'RESULT = unreal.EditorAssetLibrary.save_loaded_asset(bp, False)', bp=bp)
    return r


@tool
def bp_trace(bp: str = '', action: str = 'read', watch: list = [], samples: int = 40):
    """Which nodes of a Blueprint really ran, how often, for each object ('1:BP_X_C_0' = play world 1), and pin values. action: start (with bp; watch = node ids whose pin values to keep), read, stop."""
    if action == 'start':
        return {'ok': ed(load(bp) + 'RESULT = D.trace_start(bp, A["w"], A["s"])', bp=bp, w=watch, s=samples)}
    return json.loads(ed('RESULT = D.trace_read(A["stop"])', stop=action == 'stop'))


@tool
def bp_history(asset: str, restore: str = ''):
    """Backups of an asset, oldest first. restore: a name from the list, puts that file back (the current one is backed up first; stop play first)."""
    d = os.path.join(HIST, asset.split('.')[0].strip('/').replace('/', '__')); names = sorted(os.listdir(d)) if os.path.isdir(d) else []
    if not restore:
        return {'ok': True, 'versions': names}
    if restore not in names:
        return {'ok': False, 'error': 'no such version', 'versions': names}
    keep(asset, 'before-restore'); shutil.copy2(os.path.join(d, restore), disk(asset))
    r = ed('p = unreal.load_package(A["p"])\nRESULT = bool(unreal.EditorLoadingAndSavingUtils.reload_packages([p])[0])' , p=asset.split('.')[0])
    return {'ok': True, 'restored': restore, 'reloaded_in_editor': r}


# ------------------------------------------------------------------------------------------------ play sessions and players
@tool
def play_start(players: int = 1, mode: str = 'standalone', width: int = 960, height: int = 540):
    """Start a play session in the editor with 1 to 8 players. mode: standalone, listen (player 0 hosts) or dedicated. The user's own play settings stay untouched. Refuses if a session already runs."""
    ok = ed('RESULT = bool(D.play_start(A["n"], A["m"], A["w"], A["h"]))', n=players, m={'standalone': 0, 'listen': 1, 'dedicated': 2}[mode], w=width, h=height)
    if not ok:
        return {'ok': False, 'error': 'a play session is already running (maybe the user\'s)'}
    t = time.time() + 90
    while time.time() < t:
        time.sleep(1)
        w = ed('RESULT = E.info()')
        if sum(x['pawn'] is not None for x in w) >= players:
            return {'ok': True, 'worlds': w}
    return {'ok': False, 'error': 'not every player got a character in 90 s', 'worlds': w}


@tool
def play_status():
    """The running play worlds: which is the server, each player's character and place, how many characters and vehicles each one sees."""
    return {'ok': True, 'worlds': ed('RESULT = E.info()'), 'test_running': ed('RESULT = E.Run.now.t.name if E.Run.now else None')}


@tool
def play_control(action: str, lag: int = 0, jitter: int = 0, loss: int = 0, dup: int = 0, player: int = -1, speed: float = 1.0):
    """action: stop, pause, resume, step (one frame), speed (slow motion: speed 0.1 = ten times slower), join (one more player joins late), net (bad connection: lag and jitter in ms per direction, loss and dup in %; player -1 = everyone, 0s = normal again)."""
    if action == 'net':
        return {'ok': True, 'set': ed('ws = E.worlds() if A["p"] < 0 else [E.players()[A["p"]][0]]\nRESULT = [bool(D.net_conditions(w, A["l"], A["j"], A["s"], A["d"])) for w in ws]', p=player, l=lag, j=jitter, s=loss, d=dup)}
    if action == 'speed':
        ed('E.speed(A["x"])\nRESULT = True', x=max(speed, .0001)); return {'ok': True}
    ed({'stop': 'unreal.EditorLevelLibrary.editor_end_play()', 'join': 'D.play_late_join()', 'pause': 'E.pause(True)', 'resume': 'E.pause(False)', 'step': 'E.pause(False); E.after_frames(1, lambda: E.pause(True))'}[action] + '\nRESULT = True')
    return {'ok': True}


@tool
def play_act(steps: list, player: int = 0):
    """Act as one of the players, as if at their keyboard (no window focus needed). Steps, in order: {tap: 'SpaceBar'}, {hold: 'W', seconds: 2}, {down: key}, {up: key}, {mouse: [dx, dy]}, {look_at: [x, y, z]}, {wait: s}, {shot: name}. Keys are Unreal names: W, LeftShift, LeftMouseButton, One, Enter, Escape."""
    code = '''def test(t):
    for s in ARGS['steps']:
        p = ARGS['player']
        if 'tap' in s: t.tap(s['tap'], p); yield t.wait(.25)
        elif 'hold' in s: t.key(s['hold'], p); yield t.wait(s.get('seconds', 1)); t.key(s['hold'], p, False)
        elif 'down' in s: t.check('key ' + s['down'], t.key(s['down'], p))
        elif 'up' in s: t.key(s['up'], p, False)
        elif 'mouse' in s: t.mouse(s['mouse'][0], s['mouse'][1], p)
        elif 'look_at' in s: t.look_at(V(*s['look_at']), p)
        elif 'wait' in s: yield t.wait(s['wait'])
        elif 'shot' in s: t.shot(s['shot'], p)
        yield t.wait(.05)
    a = t.pawn(p); t.note('at', a.get_actor_location() if a else None)
'''
    return run_test('act', code, None, 60, {'steps': steps, 'player': player})


# ------------------------------------------------------------------------------------------------ tests
def process_alive():
    return 'BrickRigsModKitSteam.exe' in subprocess.run(['tasklist', '/FI', 'IMAGENAME eq BrickRigsModKitSteam.exe', '/NH'], capture_output=True, text=True, creationflags=0x08000000).stdout


def run_test(name, code, play, timeout, args):
    if play:
        quiet.room(3 if play.get('players', 1) == 1 else 4, 'a play session')
    quiet.polite(ue_live.editor_pids(0))
    out = os.path.join(RUN, name + '.json')
    if os.path.exists(out): os.remove(out)          # never the result of an earlier run
    ed('E.Run(A["n"], A["c"], A["p"], A["t"], A["a"])\nRESULT = True', n=name, c=code, p=play, t=timeout, a=args)
    end = time.time() + timeout + (170 if play else 20)
    while time.time() < end:
        time.sleep(.3)
        if os.path.exists(out):
            r = json.load(open(out)); pics = [x[2] for x in r['log'] if len(x) > 2 and x[1] in ('shot', 'camera') and str(x[2]).endswith('.png')]
            return Picture(r, png=pics[:6]) if pics else r
        bad = [w['handle'] for w in windows() if w['title'] == 'Blueprint Compilation Errors'] if play else []
        if bad:          # the editor asks whether to play all the same, and waits for ever
            U.PostMessageW(bad[0], 0x10, 0, 0); time.sleep(1); ed('RESULT = E.Run.now and E.Run.now.done()')
            return {'ok': False, 'error': 'not started: a Blueprint does not compile', 'log': [l for l in ed('RESULT = [l.strip()[-300:] for l in open(unreal.Paths.project_log_dir() + "BrickRigs.log", encoding="utf-8", errors="replace") if "[Compiler]" in l and "Error" in l][-5:]')]}
        if not ue_live.editor_running() and not process_alive():          # a busy editor (first load) does not answer either
            return {'ok': False, 'error': 'the editor went away during the test', 'crash': crash()}
    return {'ok': False, 'error': 'no result'}


@tool
def test_run(name: str, code: str = '', players: int = 1, mode: str = 'standalone', timeout: int = 90, args: dict = {}, in_running_session: bool = False, more: dict = {}):
    """Run a test and get checks, log and pictures back. With code it is saved under name (tests/name.py) and can be run again by name alone. The code defines def test(t): and yields to wait: yield t.wait(1), yield t.until(lambda: ..., 10). It starts its own play session and always ends it.
    t has: check(what, ok, ...), note(...), players: pc(p), pawn(p), world(p), server, on_server(pawn), twin(actor, world) = the same actor seen by another player; acting: key(k, p, down), tap(k, p), mouse(dx, dy, p), look_at(point, p), give(item class path, p); vehicle(saved folder, V(x,y,z), yaw), spawn(class path, V, yaw), push(vehicle, V), bodies(vehicle), put(actor, V), speed(0.1) = slow motion, all(world, class path); net(lag, jitter, loss, dup, player); shot(name, p), camera(name, from V, to V). V and R are Vector and Rotator, ARGS = args."""
    p = os.path.join(TESTS, re.sub(r'\W+', '_', name) + '.py')
    if code:
        open(p, 'w', encoding='utf-8').write('# play: %s\n' % json.dumps({'players': players, 'mode': mode, 'timeout': timeout, 'args': args}) + code)
    elif not os.path.exists(p):
        return {'ok': False, 'error': 'no such test', 'tests': [x[:-3] for x in os.listdir(TESTS)]}
    else:
        h = json.loads(open(p, encoding='utf-8').readline().split('play:')[1]); players, mode, timeout, args = h['players'], h['mode'], h['timeout'], dict(h['args'], **args)
    r = run_test(name, open(p, encoding='utf-8').read(), None if in_running_session else dict({'players': players, 'mode': mode}, **more), timeout, args); q = r.get('flight') or {}; d = os.path.join(RUN, name + '_flight'); shots = [x[2] for x in r.get('log', []) if len(x) > 2 and x[1] in ('shot', 'camera') and str(x[2]).endswith('.png')]
    quiet.result(name + (' (%s)' % more['side'] if more.get('side') else ''), r['ok'], r.get('error') or '; '.join(str(c['check']) for c in r.get('checks', []) if not c['ok']), r.get('seconds'), d if q.get('file') else shots[-1] if shots else p)
    return r


def head(n):
    return json.loads(open(os.path.join(TESTS, n + '.py'), encoding='utf-8').readline().split('play:')[1])


def brief(n, r, **k):
    return dict({'test': n, 'ok': r['ok'], 'failed': [c for c in r.get('checks', []) if not c['ok']], 'error': r.get('error'), 'seconds': r.get('seconds'), 'frame_ms': r.get('frame_ms')}, **k)


@tool
def test_all(names: list = [], shared: bool = False):
    """Run saved tests one after the other (all of them without names): a short table of what passed. shared: tests with the same players and mode use one play session, much faster; whatever fails there is run once more alone, and only that result counts."""
    todo = names or sorted(x[:-3] for x in os.listdir(TESTS) if x.endswith('.py')); out = []
    if shared:
        todo = sorted(todo, key=lambda n: (head(n)['mode'], head(n)['players']))
    for i, n in enumerate(todo):
        kind = lambda x: (head(x)['mode'], head(x)['players']); keep = shared and i + 1 < len(todo) and kind(todo[i + 1]) == kind(n)
        r = test_run(n, more={'keep': True} if keep else {}); first = r['ok']
        if shared and not first:
            ed('E.Run.kept = None\nif E.worlds(): unreal.EditorLevelLibrary.editor_end_play()\nRESULT = True'); time.sleep(2); r = test_run(n)
        out.append(brief(n, r, **({} if first or not shared else {'note': 'failed in the shared session first'})))
        time.sleep(.5 if keep else 2)
    return {'ok': all(x['ok'] for x in out), 'tests': out}


@tool
def test_sides(name: str, sides: list = ['host', 'joined', 'late']):
    """The same saved test with the acting player as the host, as one who joined, and as one who joined late (after the others were in). For things that must already stand when somebody joins, use n = yield from t.late() inside a test."""
    n = max(2, head(name)['players']); out = []
    for s in sides:
        out.append(brief(name, test_run(name, players=n, more={'side': s, 'mode': 'listen', 'players': n}), side=s)); time.sleep(2)
    return {'ok': all(x['ok'] for x in out), 'sides': out}


@tool
def test_film(name: str, step: str = '', args: dict = {}):
    """A saved test filmed from the player's eyes and from the side, with what looks wrong: view jumps, a view that snaps round, items that float, hands that miss what he holds. step 'before' keeps the film; 'after' puts the new one under it for comparison."""
    r = test_run(name, args=args, more={'film': True}); f = r.get('flight') or {}
    if not f.get('frames'):
        return dict(r, ok=False, error=r.get('error') or 'nothing filmed')
    d = os.path.join(RUN, 'films'); os.makedirs(d, exist_ok=True); out = os.path.join(d, '%s%s.mp4' % (name, '_' + step if step else '')); old = os.path.join(d, name + '_before.mp4')
    x = ['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-framerate', '10', '-i', f['dir'] + '/eye_%04d.png', '-framerate', '10', '-i', f['dir'] + '/side_%04d.png']; g = '[0:v]scale=960:540[a];[1:v]scale=960:540[b];[a][b]hstack'
    if step == 'after' and os.path.exists(old):
        x += ['-i', old]; g += '[n];[2:v][n]vstack=shortest=0'
    q = subprocess.run(x + ['-filter_complex', g, '-pix_fmt', 'yuv420p', '-crf', '21', out], capture_output=True, text=True, creationflags=0x08000000)
    return {'ok': r['ok'] and not q.returncode, 'passed': r['ok'], 'film': out, 'looks_wrong': f['found'], 'failed': [c for c in r.get('checks', []) if not c['ok']], 'error': r.get('error') or q.stderr[-300:] or None}


# ------------------------------------------------------------------------------------------------ the editor itself
U = ctypes.windll.user32


def windows():
    pids, out = set(ue_live.editor_pids(0)), []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        p = wintypes.DWORD(); U.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value in pids and U.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(300); U.GetWindowTextW(h, b, 300)
            if b.value:
                out.append({'handle': h, 'title': b.value, 'minimized': bool(U.IsIconic(h))})
        return True
    U.EnumWindows(cb, 0)
    return out


def crash():
    t = open(LOG, encoding='utf-8', errors='replace').read() if os.path.exists(LOG) else ''
    i = max(t.find('=== Critical error'), t.find('Assertion failed'))
    if i < 0:
        return None
    lines = [re.sub(r'^\[[^\]]*\]\[[^\]]*\]', '', x) for x in t[:i].splitlines()[-6:]] + [re.sub(r'^\[[^\]]*\]\[[^\]]*\]', '', x) for x in t[i:].splitlines()[:14] if x.strip()]
    own = [x for x in lines if x.strip() and not re.search(r'Error:\s*$|UnknownFunction', x)]          # what happened, then which module it was in
    return [x[:300] for x in own] + ['in: ' + ' < '.join(dict.fromkeys(re.findall(r'(\S+?\.(?:dll|exe))!', t[i:]))) [:400]]


@tool
def editor_status():
    """Is the editor running and answering, its windows (a second window with a question can block it), and why it crashed if it did."""
    w, run = windows(), ue_live.editor_running(); r = {'ok': True, 'running': run, 'windows': w}
    if run:
        try:
            r['answers'] = ed('RESULT = {"level": unreal.EditorLevelLibrary.get_editor_world().get_name() if unreal.EditorLevelLibrary.get_editor_world() else None, "playing": bool(E.worlds()), '
                              '"unsaved": [str(p.get_name()) for p in list(unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()) + list(unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages())]}', timeout=20)
        except Exception as e:
            r['answers'] = False; r['why'] = str(e)[:300]
    else:
        r['last_crash'] = crash()
    return r


@tool
def editor_start(wait: int = 170):
    """Start the editor if it is not running and wait until it answers. A leftover 'Restore Packages' question after a crash is reported, never answered: that is the user's choice."""
    mark = os.path.join(RUN, 'launched')          # Launch.bat copies the vehicles first, for a minute or two: do not start a second editor meanwhile
    log = os.path.join(KIT, 'BrickRigs', 'Saved', 'Logs', 'BrickRigs.log'); gone = os.path.exists(mark) and os.path.exists(log) and os.path.getmtime(log) > os.path.getmtime(mark) and b'Log file closed' in open(log, 'rb').read()[-300:]      # that one has ended or crashed since
    if not ue_live.editor_running():
        quiet.room(7, 'the editor')
    if not ue_live.editor_running() and (gone or not (os.path.exists(mark) and time.time() - os.path.getmtime(mark) < 240)):
        open(mark, 'w').close()
        subprocess.run(['powershell', '-NoProfile', '-Command', "Start-Process -FilePath '%s' -WorkingDirectory '%s' -WindowStyle Minimized" % (os.path.join(KIT, 'Launch.bat'), KIT)])
    end = time.time() + wait
    while time.time() < end:
        time.sleep(3)
        q = [w for w in windows() if re.search(r'Restore|Crash|^Message$|^Save Content|^Question', w['title'])]
        if q:
            quiet.needs('The ModKit is asking something: ' + q[0]['title'])
            return {'ok': False, 'error': 'a window is waiting for an answer', 'windows': q}
        try:
            return {'ok': True, 'level': ed('RESULT = unreal.EditorLevelLibrary.get_editor_world().get_name()', timeout=15)}
        except Exception:
            pass
    return {'ok': False, 'error': 'still starting; call again', 'windows': windows()}


@tool
def editor_stop(drop_level: bool = False):
    """Close the editor. Refuses while something is unsaved or a play session runs. drop_level: throw away unsaved changes of the open level (for test objects); unsaved assets are never thrown away."""
    r = ed("""L = unreal.EditorLoadingAndSavingUtils
c, m, play = [str(p.get_name()) for p in L.get_dirty_content_packages()], [str(p.get_name()) for p in L.get_dirty_map_packages()], bool(E.worlds())
go = not c and not play and (not m or A["d"])
if go and m: L.new_blank_map(False)
if go: unreal.SystemLibrary.quit_editor()
RESULT = {"ok": go, "unsaved_assets": c, "unsaved_levels": m, "playing": play}""", 60, d=drop_level)
    if r['ok'] and os.path.exists(os.path.join(RUN, 'launched')):
        os.remove(os.path.join(RUN, 'launched'))
    t = time.time() + 60
    while r['ok'] and ue_live.editor_running():
        time.sleep(1)
        if time.time() > t:
            return {'ok': False, 'error': 'it is still open', 'windows': windows()}
    return r


@tool
def editor_shot(at: list, look: list, fov: float = 70.0, width: int = 1280, height: int = 720):
    """Picture of the level or the running play session from any place (at) towards a point (look), in cm. Works with the window in the background."""
    p = os.path.join(RUN, 'shot.png')
    ok = ed('ps = E.players()\nRESULT = bool(E.camera(ps[0][0] if ps else None, unreal.Vector(*A["a"]), unreal.Vector(*A["l"]), A["p"], A["f"], (A["w"], A["h"])))', a=at, l=look, p=p, f=fov, w=width, h=height)
    return Picture(ok=ok, png=[p] if ok else [])


@tool
def play_view(player: int = 0, ui: bool = True):
    """What one player sees, with menus and HUD (ui) or the 3D picture alone. No focus needed."""
    p = os.path.join(RUN, 'view%d.png' % player)
    ok = ed('RESULT = bool(D.save_view(E.players()[A["n"]][0], A["p"], A["u"]))', n=player, p=p, u=ui)
    return Picture(ok=ok, png=[p] if ok else [])


@tool
def play_camera(player: int = 0, at: list = [], rot: list = [], look_at: list = [], look_at_actor: str = '', follow: str = '', offset: list = [], orbit: str = '', orbit_point: list = [], distance: float = 600.0, height: float = 200.0, seconds: float = 12.0, keys: list = [], loop: bool = False, fov: float = 70.0, release: bool = False, picture: bool = True, width: int = 1280, size: int = 720):
    """Free camera in the running play session, through one player's window: fixed (at with rot [pitch, yaw, roll], look_at or look_at_actor), follow an actor (offset turns with it), circle an actor or a point (one round in `seconds`), or fly along keys [[seconds, x, y, z, pitch, yaw, roll], ...] (without angles they look at look_at). Actors by name; vehicles also by their saved name. Comes back with a picture (width x size) exactly as the game draws it. It stays until release. With nothing given: a picture of what is seen now."""
    p = os.path.join(RUN, 'camera%d.png' % player); move = bool(at or follow or orbit or orbit_point or keys or release)
    k = dict(at=at or None, rot=rot or None, look=look_at_actor or look_at or None, follow=follow or None, offset=offset or None, orbit=orbit or orbit_point or None, distance=distance, height=height, seconds=seconds, keys=keys or None, loop=loop, fov=fov, release=release)
    if move:
        ed('E.cam(A["n"], **A["k"])\nRESULT = True', n=player, k=k)
    r = {'ok': True, 'camera': 'given back' if release else 'taken' if move else 'as it is'}
    if not picture:
        return r
    time.sleep(.5 if move else 0)
    ed('E.high_shot(A["n"], A["p"], (A["w"], A["h"]))\nRESULT = True', n=player, p=p, w=max(64, min(width, 3840)), h=max(64, min(size, 2160)))
    for _ in range(40):
        if os.path.exists(p) and os.path.getsize(p) > 1000:
            time.sleep(.2); return Picture(r, png=[p])
        time.sleep(.15)
    return dict(r, ok=False, error='the picture was not written')


# ------------------------------------------------------------------------------------------------ the Stop button
def open_panel():
    subprocess.Popen([sys.executable.replace('python.exe', 'pythonw.exe'), os.path.join(HERE, 'panel.py')], creationflags=0x08000008)


@tool
def panel(show: bool = True):
    """Small window for the user: what is being done, Pause and Stop. Stop ends the running test and blocks every tool until the user presses Continue."""
    if show:
        open_panel()
    return {'ok': True}


@tool
def line():
    """Who is working in the editor and who waits for a turn (several Claude sessions share it), and the free memory in GB."""
    return {'ok': True, 'line': [dict(x, since=round(time.time() - x['since'])) for x in quiet.people()], 'free_gb': quiet.memory()}


def status(text):
    try:
        json.dump({'text': text, 'time': time.time()}, open(STATUS, 'w'))
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ protocol
def schema(f):
    ps = inspect.signature(f).parameters.values()
    return {'name': f.__name__, 'description': inspect.cleandoc(f.__doc__), 'inputSchema': {'type': 'object', 'properties': {p.name: {'type': TYPES[p.annotation]} for p in ps}, 'required': [p.name for p in ps if p.default is p.empty]}}


def call(name, args):
    global free
    f = TOOLS[name]; free = name in quiet.FREE; turn = False
    try:
        while os.path.exists(os.path.join(RUN, 'PAUSE')) and not os.path.exists(STOP):
            time.sleep(.5)
        if os.path.exists(STOP):
            open_panel()          # they may have closed it: Continue must be on their screen
            raise RuntimeError('the user pressed Stop in the brmk-dev panel: ask them before going on (they press Continue)')
        if not free:
            quiet.take(name + ' ' + str(next(iter(args.values()), ''))[:60]); turn = True
        status(name + ' ' + str(next(iter(args.values()), ''))[:80]); r = f(**args)
    except Exception as e:
        r = {'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}
        if not isinstance(e, (RuntimeError, ue_live.ChannelError)):
            r['trace'] = traceback.format_exc()[-900:]
    finally:
        if turn:
            quiet.give()
        free = False
    status('idle'); png = r.pop('png', []) if isinstance(r, Picture) else []; new = r.get('film') or (png or [None])[-1]
    if isinstance(new, str) and os.path.exists(new): quiet.made(os.path.abspath(new))
    c = [{'type': 'text', 'text': json.dumps(r, ensure_ascii=False, default=str)}]
    for p in png:
        if os.path.exists(p):
            c.append({'type': 'image', 'mimeType': 'image/png', 'data': base64.b64encode(open(p, 'rb').read()).decode()})
    return {'content': c, 'isError': not r.get('ok', True)}


def main():
    out = sys.stdout; sys.stdout = sys.stderr          # stray prints must not reach the protocol
    for s in (sys.stdin, out):
        s.reconfigure(encoding='utf-8', newline='\n')
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        i, k, p = m.get('id'), m.get('method'), m.get('params') or {}
        if i is None:
            continue
        a = {'jsonrpc': '2.0', 'id': i}
        if k == 'initialize':
            a['result'] = {'protocolVersion': p.get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'brmk-dev', 'version': '0.1'}}
        elif k == 'tools/list':
            a['result'] = {'tools': [schema(f) for n, f in TOOLS.items() if n not in RARE]}
        elif k == 'tools/call' and p.get('name') in TOOLS:
            a['result'] = call(p['name'], p.get('arguments') or {})
        elif k == 'ping':
            a['result'] = {}
        else:
            a['error'] = {'code': -32601, 'message': 'unknown: %s' % (p.get('name') or k)}
        out.write(json.dumps(a, ensure_ascii=False) + '\n'); out.flush()


if __name__ == '__main__':
    sys.modules['server'] = sys.modules['__main__']          # assets.py adds its tools to this very module
    import assets, more, anything, ops, guard, swarm, speed  # noqa: F401
    try: import real  # noqa: F401
    except ImportError: pass          # only where swktool is
    main()
