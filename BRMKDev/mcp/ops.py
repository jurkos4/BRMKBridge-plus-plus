"""brmk-dev: game update check, bot players, Blender live link, bug replay, releases."""
import glob, hashlib, json, os, re, shutil, subprocess, sys, time
import server as S
from server import tool, ed, RUN, TESTS
from assets import GAME, NOWIN, mod_paks, pak_files

BRMK = os.path.dirname(S.KIT)
BASE = os.path.join(S.HERE, '..', 'game_baseline.json')
RELEASES = os.path.join(BRMK, 'releases')
APPS = os.path.abspath(os.path.join(GAME, '..', '..', '..'))


def load_json(p, other):
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else other


def save_json(p, v):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(v, f, indent=1, ensure_ascii=False)
    os.replace(p + '.tmp', p)


def sha(p):
    h = hashlib.sha1()
    with open(p, 'rb') as f:
        for c in iter(lambda: f.read(1 << 22), b''):
            h.update(c)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------------ 2: after a game update
def stamp():
    acf = next((t for t in (open(p, encoding='utf-8', errors='replace').read() for p in glob.glob(os.path.join(APPS, 'appmanifest_*.acf'))) if '"Brick Rigs"' in t), '')
    w = os.path.join(GAME, 'Binaries', 'Win64'); f = [os.path.join(w, 'BrickRigsSteam-Win64-Shipping.exe'), os.path.join(GAME, 'Content', 'Paks', 'BrickRigs-WindowsNoEditor.pak')]
    return {'build': (re.search(r'"buildid"\s+"(\d+)"', acf) or [0, '?'])[1], 'files': {os.path.basename(p): [os.path.getsize(p), int(os.path.getmtime(p))] for p in f}, 'paths': f}


@tool
def update_check(accept: bool = False, new_kit: str = ''):
    """Has Brick Rigs been updated since my mods last worked, and which mods need a look? Compares the game with the remembered one, lists the installed DLL mods and paks by risk. new_kit: folder of the ModKit for the new version: then it names exactly which stock files changed that a mod replaces. accept=true remembers the game as it is now (do that once the mods work again)."""
    now = stamp(); old = load_json(BASE, None)
    if accept or not old:
        now['sha'] = {os.path.basename(p): sha(p) for p in now['paths']}
        now['when'] = time.strftime('%Y-%m-%d %H:%M'); save_json(BASE, now)
        return {'ok': True, 'remembered': now['build'], 'note': 'from now on updates are measured against this'}
    changed = [os.path.basename(p) for p in now['paths'] if now['files'][os.path.basename(p)] != old['files'].get(os.path.basename(p)) and sha(p) != old['sha'].get(os.path.basename(p))]
    exe = any(c.endswith('.exe') for c in changed); pak = any(c.endswith('.pak') for c in changed)
    stock = load_json(os.path.join(BRMK, 'tools', 'vanilla_manifest_%s.json' % os.path.basename(S.KIT).replace('BRMK-Windows-', '')), {'files': {}})['files']
    names = {'BrickRigs/Content/' + os.path.splitext(k)[0] for k in stock}; moved = None
    if new_kit:
        c = os.path.join(new_kit, 'BrickRigs', 'Content')
        if not os.path.isdir(c):
            return {'ok': False, 'error': 'no BrickRigs/Content in ' + new_kit}
        moved = {}
        for k, h in stock.items():
            p = os.path.join(c, k)
            if not os.path.exists(p) or sha(p) != h:
                moved['BrickRigs/Content/' + os.path.splitext(k)[0]] = 'gone' if not os.path.exists(p) else 'changed'
    paks = []
    for p in mod_paks():
        f = pak_files(p); over = sorted(set(f) & names); hit = [k for k in over if moved and k in moved]
        paks.append({'pak': os.path.basename(p), 'files': len(f), 'replaces_stock': len(over), **({'must_be_redone': ['%s (%s)' % (k.replace('BrickRigs/Content/', ''), moved[k]) for k in hit]} if moved is not None else {'examples': [k.split('/')[-1] for k in over[:6]]})})
    paks.sort(key=lambda x: -len(x['must_be_redone']) if moved is not None else -x['replaces_stock'])
    w = os.path.join(GAME, 'Binaries', 'Win64')
    dll = sorted(x for x in os.listdir(w) if x.lower().endswith('.dll')) + sorted(d for d in os.listdir(w) if os.path.isdir(os.path.join(w, d)) and glob.glob(os.path.join(w, d, '*.dll')))
    return {'ok': True, 'updated': bool(changed), 'build': [old['build'], now['build']], 'changed': changed, 'remembered': old['when'],
            'advice': 'nothing changed: nothing to do' if not changed else ' '.join(filter(None, ['The program changed: every DLL mod may miss its places in it, try these first, one at a time.' if exe else '', 'The content changed: paks that replace stock files may bring back old versions of them%s.' % ('' if moved is not None else '; get the ModKit of the new version and give it as new_kit for the exact list') if pak else ''])),
            'dll_mods': dll, 'paks': paks}


# ------------------------------------------------------------------------------------------------ 3: bot players
BOTS = r'''
import random, collections, time, math
def test(t):
    n, rnd = ARGS['players'], random.Random(ARGS['seed']); I = '/Game/BrickRigs/Items/'; do = ARGS['do']; end = time.time() + ARGS['seconds']
    frames, marks, base = [], [], t.on_server(t.pawn(0)).get_actor_location(); last = [time.time()]
    def meter():
        now = time.time(); frames.append(now - last[0]); last[0] = now; return False
    # apart from each other, each with a gun, grenades and (if asked) a vehicle
    cars = {}
    for p in range(n):
        s = t.on_server(t.pawn(p)); a = 6.283 * p / n; at = base + V(math.cos(a), math.sin(a), 0) * 900 + V(0, 0, 60); t.put(s, at)
        if 'shoot' in do: t.give(I + 'MK18/BP_MK18.BP_MK18_C', p)
        if 'throw' in do: t.give(I + 'Grenade/BP_Grenade.BP_Grenade_C', p, 5, False); t.give(I + 'Grenade/BP_IncendiaryGrenade.BP_IncendiaryGrenade_C', p, 5, False)
        for c in ARGS['items']: t.give(c, p, 3, False)
        if 'drive' in do and ARGS['vehicles']: cars[p] = t.vehicle(rnd.choice(ARGS['vehicles']), at + V(math.cos(a), math.sin(a), 0) * 900 + V(0, 0, 120), math.degrees(a))
    yield t.wait(4)
    did, doing, slow, far, stuck = collections.Counter(), {}, [], [], collections.Counter()
    def stop(p):
        for k in doing.pop(p, [0, []])[1]: t.key(k, p, False)
    second = time.time(); last[0] = second; count0 = None
    while time.time() < end:
        meter(); now = time.time()
        for p in range(n):
            if p in doing and now < doing[p][0]: continue
            stop(p); pw = t.pawn(p)
            if not pw or (hasattr(pw, 'is_alive') and not pw.is_alive()):
                t.tap(rnd.choice(['Enter', 'SpaceBar', 'LeftMouseButton']), p); did['waits to respawn'] += 1; doing[p] = [now + 2, []]; continue
            ch = pw if isinstance(pw, unreal.BrickCharacter) else None; what = rnd.choice(do + ['walk']); keys = []
            if ch and ch.get_vehicle_seat() is None:
                others = [t.pawn(q) for q in range(n) if q != p]; o = rnd.choice([x for x in others if x] or [None])
                if what == 'drive' and p in cars:
                    s = t.on_server(pw); seat = s.can_enter_vehicle(cars[p]) or (list(cars[p].get_seats()) or [None])[0]
                    did['gets into a vehicle' if seat and s.enter_vehicle(cars[p], seat) else 'could not get in'] += 1
                elif what == 'shoot':
                    guns = [i for i in unreal.GameplayStatics.get_all_actors_of_class(t.world(p), t.cls(I + 'MK18/BP_MK18.BP_MK18_C')) if i.get_owner() == pw]
                    if guns and ch.get_current_item() != guns[0]: ch.equip_item(guns[0], True)
                    if o: t.look_at(o, p)
                    keys = ['LeftMouseButton']; did['shoots'] += 1
                elif what == 'throw':
                    g = [i for i in unreal.GameplayStatics.get_all_actors_of_class(t.world(p), t.cls(I + 'Grenade/' + rnd.choice(['BP_Grenade.BP_Grenade_C', 'BP_IncendiaryGrenade.BP_IncendiaryGrenade_C']))) if i.get_owner() == pw]
                    if g: ch.equip_item(g[0], True); t.pc(p).set_control_rotation(R(roll=0, pitch=rnd.uniform(5, 35), yaw=rnd.uniform(-180, 180))); ch.throw_explosive(); did['throws'] += 1
                else:
                    t.pc(p).set_control_rotation(R(roll=0, pitch=0, yaw=rnd.uniform(-180, 180))); keys = rnd.choice([['W'], ['W', 'LeftShift'], ['W', 'D'], ['S']]); did['walks'] += 1
                    if rnd.random() < .3: t.tap('SpaceBar', p)
            elif rnd.random() < .12 and ch: t.on_server(pw).exit_vehicle(); did['gets out'] += 1
            else: keys = rnd.choice([['W'], ['W', 'A'], ['W', 'D'], ['W'], ['S'], ['W', 'SpaceBar']]); did['drives'] += 1
            for k in keys: t.key(k, p)
            doing[p] = [now + rnd.uniform(.8, 2.5), keys]
        if now - second >= 5:
            f = sorted(frames); w = t.server; al = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor); c = collections.Counter(a.get_class().get_name() for a in al)
            mark = {'s': round(now - t.t0), 'ms': round(1000 * sum(f) / len(f), 1), 'worst_ms': round(1000 * f[-1]), 'actors': len(al)}
            if count0 is None: count0 = c
            marks.append(mark); grow = c - count0; mark['more'] = dict(grow.most_common(3))
            # does everyone see everyone where the server has them?
            for p in range(n):
                s = t.on_server(t.pawn(p)) if t.pawn(p) and isinstance(t.pawn(p), unreal.BrickCharacter) else None
                if s:
                    for q in range(n):
                        if q == p: continue
                        # by player id: a twin found by place could never be far away
                        o = [x for x in unreal.GameplayStatics.get_all_actors_of_class(t.world(q), s.get_class()) if x.get_editor_property('player_state') and x.get_editor_property('player_state').get_editor_property('player_id') == s.get_editor_property('player_state').get_editor_property('player_id')]
                        d = (o[0].get_actor_location() - s.get_actor_location()).length() if o else None
                        if d is None or d > 300: far.append([mark['s'], p, q, None if d is None else round(d)])
            frames[:] = []; second = time.time(); last[0] = second
        yield t.wait(.01)
    for p in range(n): stop(p)
    t.camera('end', base + V(-2200, -2200, 1500), base)
    t.note('did', dict(did)); t.note('every_5s', marks); t.note('seen_elsewhere', far[:20])
    ms = [m['ms'] for m in marks]; t.check('kept a playable speed', ms and max(ms) < ARGS['limit_ms'], ms); k = max(1, len(ms) // 3)
    t.check('did not get slower and slower', len(ms) < 3 or sum(ms[-k:]) < 1.6 * sum(ms[:k]) + 5 * k, ms[:k], ms[-k:])
    t.check('players are where the server has them', len(far) <= len(marks), len(far))
'''


def log_problems(start):
    """errors and script warnings in the editor's log since that byte, equal ones counted"""
    c = {}
    with open(S.LOG, 'rb') as f:
        f.seek(start); t = f.read().decode('utf-8', 'replace')
    for l in t.splitlines():
        if re.search(r'Error:|Accessed None|LogScript: Warning|Ensure condition|LogNetPlayerMovement|ReliableBuffer|overflow', l):
            k = re.sub(r'^\[[^\]]*\]\[[^\]]*\]', '', l); k = re.sub(r'_\d+|0x\w+|\d+\.\d+', '#', k)[:220]; c[k] = c.get(k, 0) + 1
    return [{'times': n, 'text': k} for k, n in sorted(c.items(), key=lambda x: -x[1])[:30]]


@tool
def bots(players: int = 4, seconds: int = 60, do: list = ['walk', 'drive', 'shoot', 'throw'], vehicles: list = [], items: list = [], seed: int = 1, mode: str = 'listen', limit_ms: float = 100):
    """Let 2 to 8 fake players loose in one multiplayer session to find lag, script errors, crashes and things players see in different places. The same seed gives the same choices again. do: walk, drive, shoot, throw. vehicles: saved vehicle folders in the kit for drive. items: class paths each one gets too. Eight players in one editor are far heavier than on a real server: compare runs, do not read the speed as the game's."""
    players = max(2, min(8, players)); start = os.path.getsize(S.LOG) if os.path.exists(S.LOG) else 0
    r = S.run_test('bots', BOTS, {'players': players, 'mode': mode, 'width': 320, 'height': 180}, seconds + 60, {'players': players, 'seconds': seconds, 'do': do, 'vehicles': vehicles, 'items': items, 'seed': seed, 'limit_ms': limit_ms})
    r['log_problems'] = log_problems(start)
    return r


# ------------------------------------------------------------------------------------------------ 4: Blender live link
WATCH = os.path.join(RUN, 'watch.json')


@tool
def live_link(blend: str = '', folder: str = '', name: str = '', objects: str = '', scale: float = 1.0, stop: bool = False):
    """Keep a model in the editor up to date with its .blend file: every save in Blender is imported again within seconds (waits while a play session runs; materials set in the editor stay). Give blend and folder (/Game/...) to start; objects = only these names. Without arguments: what is linked and how the last import went. stop=true ends it (for blend, or all)."""
    w = load_json(WATCH, {'pid': 0, 'links': {}})
    if stop:
        for k in ([os.path.abspath(blend)] if blend else list(w['links'])):
            w['links'].pop(k, None)
        save_json(WATCH, w)
    elif blend:
        blend = os.path.abspath(blend)
        if not os.path.isfile(blend) or not folder.startswith('/Game/') or re.match(r'/Game/BrickRigs(/|$)', folder):
            return {'ok': False, 'error': 'blend must be a file and folder a /Game/... mod folder'}
        w['links'][blend] = {'folder': folder, 'name': name or os.path.splitext(os.path.basename(blend))[0], 'objects': objects, 'scale': scale, 'seen': 0}
        save_json(WATCH, w)
        if not alive(w['pid']):
            w['pid'] = subprocess.Popen([sys.executable, os.path.join(S.HERE, 'watch.py')], creationflags=NOWIN).pid; save_json(WATCH, w)
    return {'ok': True, 'running': alive(w['pid']) and bool(w['links']), 'links': w['links'], 'last': load_json(os.path.join(RUN, 'watch_last.json'), {})}


def alive(pid):
    return bool(pid) and str(pid) in subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/FI', 'IMAGENAME eq python.exe', '/NH'], capture_output=True, text=True, creationflags=NOWIN).stdout


# ------------------------------------------------------------------------------------------------ 5: bugs that stay fixed
BUGS = os.path.join(TESTS, 'bugs.json')


@tool
def bug(name: str = '', says: str = '', code: str = '', players: int = 1, mode: str = 'standalone', timeout: int = 90, args: dict = {}):
    """A reported bug as a test that stays. New: name, says = the bug in the user's words, code = def test(t) as in test_run whose checks describe how it SHOULD be. Runs it: checks fail = bug seen (open), checks pass later = fixed, fails again after that = back. name alone runs it again; no arguments lists all bugs. test_all runs them too."""
    b = load_json(BUGS, {})
    if not name:
        return {'ok': True, 'bugs': {k: '%s: %s' % (v['state'], v['says'][:120]) for k, v in b.items()}}
    k = 'bug_' + re.sub(r'\W+', '_', name.replace('bug_', '', 1))
    if not code and k not in b:
        return {'ok': False, 'error': 'no such bug; known: ' + ', '.join(b)}
    if code and not says and k not in b:
        return {'ok': False, 'error': 'says is missing: the bug in the words of whoever saw it'}
    r = S.test_run(k, code, players, mode, timeout, args); ran = bool(r.get('checks')); good = ran and r.get('ok')
    e = b.setdefault(k, {'says': says, 'state': 'new', 'runs': []}); e['says'] = says or e['says']; was = e['state']
    if ran:
        e['state'] = ('fixed' if was in ('open', 'fixed', 'back') else 'not seen') if good else ('back' if was in ('fixed', 'back') else 'open')
    e['runs'] = (e['runs'] + [[time.strftime('%Y-%m-%d %H:%M'), 'pass' if good else 'fail' if ran else 'did not run']])[-20:]; save_json(BUGS, b)
    out = S.Picture(r); out.update(ok=ran, bug=k, state=e['state'], test_passed=bool(good))
    return out


# ------------------------------------------------------------------------------------------------ 6: releases
NEVER = re.compile((S.CFG['never_share'] + '|' if S.CFG['never_share'] else '') + r'[\w.+-]+@[\w-]+\.\w+|[A-Z]:\\', re.I)          # not in anything that gets shared


@tool
def release(mod: str, change: str = '', version: str = '', build: bool = False, title: str = '', intro: str = '', install: str = ''):
    """Version, change list and Discord text of a mod in one go. While working: release('MyMod', change='Doors can be locked') notes a line, in words for players. build=true: takes BRMK/pak/<mod>_P.pak, compares it with the last released one, and writes releases/<mod>_<version>/ with the pak, CHANGES.md and discord.txt (parts under 2000 characters). version empty = last one + 1. Nothing is posted anywhere. Without change and build: what is noted so far."""
    f = os.path.join(RELEASES, mod + '.json'); d = load_json(f, {'version': '', 'open': [], 'released': []})
    if NEVER.search(' '.join((change, title, intro, install))):
        return {'ok': False, 'error': 'this holds a private or internal name (%s)' % NEVER.search(' '.join((change, title, intro, install))).group(0)}
    if change:
        if change not in d['open']:
            d['open'].append(change)
        save_json(f, d)
    if not build:
        return {'ok': True, 'version': d['version'], 'noted': d['open']}
    pak = os.path.join(BRMK, 'pak', mod if mod.endswith('.pak') else mod + '_P.pak')
    if not os.path.exists(pak):
        return {'ok': False, 'error': 'no ' + pak}
    if not d['open']:
        return {'ok': False, 'error': 'no changes noted yet; add them with change='}
    v = version or (re.sub(r'\d+$', lambda m: str(int(m.group()) + 1), d['version']) if d['version'] else '1.0')
    if not re.fullmatch(r'[\w.\-]+', v) or any(x['version'] == v for x in d['released']):
        return {'ok': False, 'error': 'version %s is taken or not a version' % v}
    now = pak_files(pak); old = d['released'][-1]['files'] if d['released'] else None; diff = None
    if old is not None:
        diff = {'new': sorted(set(now) - set(old)), 'changed': sorted(k for k in now if k in old and now[k] != old[k]), 'gone': sorted(set(old) - set(now))}
        if not any(diff.values()):
            return {'ok': False, 'error': 'this pak is the same as release %s; cook and pack it first (cook_help)' % d['released'][-1]['version']}
    out = os.path.join(RELEASES, '%s_%s' % (mod, v)); os.makedirs(out, exist_ok=True); shutil.copy2(pak, out)
    lines = ['- ' + c for c in d['open']]; head = '# %s %s' % (title or mod, v)
    how = install or 'Close Brick Rigs, put `%s` into `Brick Rigs/BrickRigs/Content/Paks` and replace the old one. Servers need it too.' % os.path.basename(pak)
    parts = [head + ('\n' + intro if intro else '') + '\n\n**What is new**']
    for l in lines + ['\n**Install**\n' + how]:
        if len(parts[-1]) + len(l) > 1900:
            parts.append('')
        parts[-1] += '\n' + l
    open(os.path.join(out, 'discord.txt'), 'w', encoding='utf-8').write('\n\n----- next message -----\n\n'.join(p.strip() for p in parts))
    log = os.path.join(RELEASES, mod + '_CHANGES.md'); before = open(log, encoding='utf-8').read() if os.path.exists(log) else ''
    text = '## %s (%s)\n\n%s\n\n' % (v, time.strftime('%Y-%m-%d'), '\n'.join(lines)) + before
    for p in (log, os.path.join(out, 'CHANGES.md')):
        open(p, 'w', encoding='utf-8').write(text)
    d['released'].append({'version': v, 'when': time.strftime('%Y-%m-%d'), 'files': now}); d['version'] = v; d['open'] = []; save_json(f, d)
    n = {k: len(x) for k, x in diff.items()} if diff else None
    return {'ok': True, 'version': v, 'folder': out, 'messages': len(parts), 'text': '\n---\n'.join(parts), 'assets': n, 'touched': sorted({k.split('/')[-1] for k in diff['new'] + diff['changed']})[:40] if diff else 'first release: nothing to compare with'}
