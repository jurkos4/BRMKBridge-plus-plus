"""brmk-dev: a swarm of simulated players for any mod. The players themselves are in swarm_play.py; a mod may add actions and rules in swarm/<mod>.py."""
import ast, json, os, re, shutil, time
import server as S
import ops
from server import tool, ed

HERE = S.HERE; RUN = S.RUN; LAST = os.path.join(RUN, 'swarm_last.json'); VEH = os.path.join(S.KIT, 'BrickRigs', 'Saved', 'Vehicles')

FIND = r'''
items, maybe = [], []; ar = unreal.AssetRegistryHelpers.get_asset_registry()
for m in A['mod']:
    for a in ar.get_assets_by_path(m, True):
        if str(a.asset_class) != 'Blueprint': continue
        p = str(a.get_tag_value('NativeParentClass') or ''); native = unreal.load_object(None, p.split("'")[1]) if "'" in p else None
        if not native or not unreal.MathLibrary.class_is_child_of(native, unreal.Actor): continue
        k = unreal.load_object(None, '%s.%s_C' % (a.package_name, a.asset_name))
        if not k or unreal.MathLibrary.class_is_child_of(k, unreal.Pawn) or unreal.MathLibrary.class_is_child_of(k, unreal.Info): continue
        c = k.get_path_name()
        if unreal.MathLibrary.class_is_child_of(k, unreal.InventoryItem):
            i = unreal.get_default_object(k).get_editor_property('static_info_class')
            if i and unreal.get_default_object(i).get_editor_property('can_be_equipped'): items.append(c)
        elif not unreal.MathLibrary.class_is_child_of(k, unreal.Controller): maybe.append(c)
RESULT = [items, maybe]
'''


def play(args, name='swarm'):
    """one session; what the players did and found, also after a crash"""
    j = os.path.join(RUN, name + '.jsonl'); args = dict({'items': [], 'things': [], 'maybe': [], 'vehicles': [], 'steps': [], 'do': [], 'who': [], 'seen': [], 'lag': 0}, **args, journal=j.replace('\\', '/'), log=S.LOG.replace('\\', '/'))
    for f in (j, j + '.end'):
        if os.path.exists(f): os.remove(f)
    code = open(os.path.join(HERE, 'swarm_play.py'), encoding='utf-8').read()
    for m in args['mod']:
        f = os.path.join(HERE, 'swarm', m.strip('/').split('/')[-1] + '.py')
        if os.path.exists(f): code += '\n' + open(f, encoding='utf-8').read()
    auto = os.path.join(VEH, 'AutoSave'); keep = os.path.join(RUN, 'swarm_autosave'); had = set(os.listdir(VEH)) if os.path.isdir(VEH) else set()          # building may save by itself: the kit's vehicles stay as they were
    if os.path.isdir(auto): shutil.rmtree(keep, True); shutil.copytree(auto, keep)
    try:
        r = S.run_test(name, code, {'players': args['players'], 'mode': args.get('mode', 'listen'), 'width': 480, 'height': 270}, args['seconds'] + 60, args)
    finally:
        if os.path.isdir(auto) and os.path.isdir(keep): shutil.copytree(keep, auto, dirs_exist_ok=True)
        new = (set(os.listdir(VEH)) if os.path.isdir(VEH) else set()) - had
    e = json.load(open(j + '.end')) if os.path.exists(j + '.end') else None
    if not e:          # crash or timeout: from what was on disk before each step
        L = [json.loads(l) for l in open(j, encoding='utf-8')] if os.path.exists(j) else []; done = {x['done'] for x in L if 'done' in x}; st = [x['step'] for x in L if 'step' in x]
        e = {'steps': st, 'found': [x['bug'] for x in L if 'bug' in x], 'did': {}, 'own': {}, 'things': next((x['start']['things'] for x in L if 'start' in x), []), 'who': next((['%s:%s' % tuple(w) for w in x['who']] for x in L if 'who' in x), []), 'seen': []}
        if r.get('crash') or 'went away' in str(r.get('error')):
            q = [x for x in st if x['i'] not in done] or st[-1:]
            e['found'] += [{'rule': 'the editor crashed', 'act': x['act'], 'class': x['x'], 'p': x['p'], 'step': x['i'], 'info': str(r.get('crash'))[:900]} for x in q[:1]]
    return dict(e, error=r.get('error'), frame_ms=r.get('frame_ms'), new_vehicles=sorted(new), pictures=[f['picture'] for f in e['found'] if f.get('picture') and os.path.exists(f['picture'])], args={k: args[k] for k in ('who', 'mod', 'players', 'seed', 'lag', 'items', 'things', 'vehicles')})


def merged(r):
    """equal findings as one, with every class it hit; stock classes among them mean: not the mod's fault, or a wrong rule"""
    out = {}
    for f in r['found']:
        k = (f['rule'], f['act'], re.sub(r'#.*', '', str(f['info'].get('text', '')))[:120] if isinstance(f['info'], dict) else ''); g = out.setdefault(k, dict(f, times=0, classes=[])); g['times'] += 1
        if f.get('class') and f['class'] not in g['classes']: g['classes'].append(f['class'])
    L = sorted(out.values(), key=lambda g: (g['rule'] == 'script error', -len(g['classes']), -g['times']))
    for i, g in enumerate(L):
        g['id'] = 'F%d' % (i + 1); mine = [c for c in g['classes'] if any(c.startswith(m) for m in r['args']['mod'])]; g['whose'] = 'mod' if mine and len(mine) == len(g['classes']) else 'also stock items: the game, or a rule that is too strict' if g['classes'] and not mine or mine else 'not tied to one item'
    return L


def text(q): return 'p%d %s %s' % (q['p'], q['act'], q['x'].split('.')[-1].replace('_C', '') if isinstance(q['x'], str) else q['x'])


def shown(g, steps):
    return {'id': g['id'], 'rule': g['rule'], 'while': g['act'], 'whose': g['whose'], 'times': g['times'], 'classes': [c.split('.')[-1].replace('_C', '') for c in g['classes']], 'info': g['info'], 'last_steps_of_that_player': [text(q) for q in steps if q['p'] == g['p'] and q['i'] <= (g['step'] or 0)][-6:], **({'shortest': g['shortest']} if g.get('shortest') else {})}


@tool
def swarm(mod: str = '', players: int = 3, seconds: int = 60, seed: int = 0, do: list = [], who: list = [], skip: list = [], vehicles: list = [], lag: int = 0, shrink: str = '', sessions: int = 6, keep: str = ''):
    """Simulated players who play with a mod until something breaks: they take out, stow, throw, drop and pick up its items, man and leave its things, shoot, walk, press keys at random, open the inventory and the mod's own windows and click and drag in them, drive, build, die, respawn, join late. After every step general rules are checked (what worked once works again, dropped things fall, host and players agree, one can always walk again, windows close, no new script errors, no crash), so it works for any mod.
    swarm(mod='/MyMod') = a mount or folder, several with commas: finds its items and usable things by itself. seed 0 = a new one each time. do = only these actions. who = who plays, each with a mood if you like: ['thief', 'crew:panicking']; left out = a pair that gets in each other's way plus others by lot. People: player hoarder gunner fiddler griefer masher quitter newbie afk looper thief shadow blocker traitor saboteur spammer crew medic pilot spotter builder driver quartermaster laggy rejoiner latecomer 'dead man' explorer turncoat inspector. Moods: calm normal rushed panicking. skip = Blueprint names to leave out. vehicles = saved vehicle folders in the kit. lag = ms. Result: findings F1, F2 ... each with the steps before it.
    swarm(shrink='F1') plays that finding again with fewer and fewer steps, at most `sessions` times, until the shortest list is left. swarm(keep='F1') saves it as a bug test that stays (see bug).
    A mod adds its own actions and rules in mcp/swarm/<last part of the mount>.py: classes with weight, can(me), do(me, x), and functions rule_xxx(t) that return True or the fault; swarm_play.py shows how."""
    if shrink or keep:
        if not os.path.exists(LAST): return {'ok': False, 'error': 'no swarm has run yet'}
        r = json.load(open(LAST)); g = next((g for g in r['merged'] if g['id'] == (shrink or keep)), None)
        if not g: return {'ok': False, 'error': 'no such finding', 'known': [x['id'] for x in r['merged']]}
        out = shorter(r, g, sessions) if shrink else {'ok': True}
        if keep:
            a = dict(session_args(r, g['steps'] if g.get('steps') else own_steps(r, g)), journal=os.path.join(RUN, 'swarm_bug.jsonl').replace('\\', '/'), log=S.LOG.replace('\\', '/')); n = 'swarm_' + re.sub(r'\W+', '_', g['rule'])[:50]
            out['bug'] = ops.bug(n, 'found by the swarm: %s (%s), %s' % (g['rule'], g['act'], ', '.join(c.split('.')[-1] for c in g['classes'][:6])), open(os.path.join(HERE, 'swarm_play.py'), encoding='utf-8').read(), a['players'], 'listen', a['seconds'] + 60, a)
        S_save(r); return out
    mods = [m.strip().rstrip('/') for m in mod.split(',') if m.strip()]
    if not mods: return {'ok': False, 'error': "which mod? for example mod='/MyMod' or '/Game/MyMod'"}
    items, maybe = ed(FIND, 90, mod=mods); skip = skip + [n for m in mods for n in extra(m, 'SKIP')]; items, maybe = [[c for c in L if c.split('.')[-1][:-2] not in skip] for L in (items, maybe)]; known = ops.load_json(os.path.join(RUN, 'swarm_known.json'), {}); key = ','.join(mods); seen = known.get(key, {}); players = max(1, min(8, players)); seed = seed or int(time.time()) % 100000
    new = [c for c in maybe if c not in seen.get('tried', [])][:40]
    r = play({'mod': mods, 'players': players, 'seconds': seconds, 'seed': seed, 'items': items, 'maybe': new, 'things': [c for c in seen.get('things', []) if c.split('.')[-1][:-2] not in skip], 'vehicles': vehicles, 'do': do, 'who': who, 'lag': lag, 'seen': seen.get('seen', [])})
    if r['seen']: known[key] = {'tried': sorted(set(seen.get('tried', []) + new)), 'things': sorted(set(seen.get('things', []) + r['things'])), 'seen': r['seen']}; ops.save_json(os.path.join(RUN, 'swarm_known.json'), known)
    r['merged'] = merged(r); S_save(r); used = {q['x'] for q in r['steps']}
    out = {'who': r.get('who'), 'ok': bool(r['steps']) and not r['merged'] and not r['error'], 'seed': seed, 'error': r['error'], 'findings': [shown(g, r['steps']) for g in r['merged'][:8]], 'steps': len(r['steps']), 'did': r['did'], 'usable_things': [c.split('.')[-1] for c in r['things']], 'never_touched': [c.split('.')[-1] for c in items + r['things'] if c not in used], 'frame_ms': r['frame_ms'],
           'swarm_own_faults': r['own'], 'journal': os.path.join(RUN, 'swarm.jsonl')}
    if r['new_vehicles']: out['saved_by_building'] = r['new_vehicles']
    return S.Picture(out, png=r['pictures'][:3]) if r['pictures'] else out


def extra(mod, name):
    """a list written in the mod's own swarm file"""
    f = os.path.join(HERE, 'swarm', mod.strip('/').split('/')[-1] + '.py'); t = ast.parse(open(f, encoding='utf-8').read()) if os.path.exists(f) else None
    return next((ast.literal_eval(q.value) for q in t.body if isinstance(q, ast.Assign) and q.targets[0].id == name), []) if t else []


def S_save(r): json.dump(r, open(LAST, 'w'), default=str)


def own_steps(r, g):
    """what the player it happened to had done with the same things"""
    L = [q for q in r['steps'] if q['p'] == g['p'] and q['i'] <= (g['step'] or 0)]; cut = max([i for i, q in enumerate(L) if q['act'] == 'back'] + [-1]); return L[cut + 1:] or L


def session_args(r, steps):
    ps = sorted({q['p'] for q in steps}); n = max(ps) + 1 if ps else 1
    return dict(r['args'], who=r.get('who', [])[:max(n, 1)], steps=steps, players=max(n, 1), seconds=min(60, 12 + 6 * len(steps)), maybe=[], do=[], seen=[], lag=r['args']['lag'])


def shorter(r, g, sessions):
    hit = lambda steps: any(f['rule'] == g['rule'] and f['act'] == g['act'] for f in play(session_args(r, steps), 'swarm_again')['found']); all_ = own_steps(r, g); last = all_[-1]; same = [q for q in all_ if q['x'] == last['x']]; log = []
    # small guesses first: each costs a session. An item comes into the bag with 'get'
    got = lambda L: ([dict(last, act='get', i=-1)] if last['act'] in ('take', 'stow', 'throw', 'drop') and isinstance(last['x'], str) and '/' in last['x'] and not any(q['act'] == 'get' and q['x'] == last['x'] for q in L) else []) + L
    tries = []
    for L in (got([last]), got(same[-3:]), got(all_[-4:]), got(same), got(all_[-10:]), all_):
        if L not in tries: tries.append(L)
    best = None
    for L in tries[:sessions]:
        ok = hit(L); log.append(['%d steps' % len(L), 'happens again' if ok else 'no']); sessions -= 1
        if ok: best = L; break
    while best and sessions > 0 and len(best) > 1:          # leave out one after the other, the oldest first
        for i in range(len(best) - 1):
            L = best[:i] + best[i + 1:]; ok = hit(L); sessions -= 1; log.append(['%d steps' % len(L), 'happens again' if ok else 'no'])
            if ok: best = L; break
            if sessions <= 0: break
        else: break
    if best: g['steps'] = best; g['shortest'] = [text(q) for q in best]
    return {'ok': bool(best), 'rule': g['rule'], 'shortest': g.get('shortest'), 'tries': log, **({} if best else {'note': 'did not happen again in %d tries: timing, or it needs another player. All steps are in the journal.' % len(log)})}
