"""brmk-dev: every item of a folder mod tried once in the real Brick Rigs, on the user's own map, through swktool's link to the running game."""
import os, sys, time
import server as S
from server import tool, RUN
sys.path.insert(0, S.CFG['swktool'])          # its link to the running game
LOGS = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'BrickRigs', 'Saved', 'Logs', 'BrickRigs.log')


def names(mod):
    """item classes (they have a StaticInfo beside them) and what stands on the ground (a prompt lets one sit down at it)"""
    top = os.path.join(S.ROOT, 'Mods', mod, 'Content'); f = {x[:-7]: os.path.join(a, x) for a, _, fs in os.walk(top) for x in fs if x.endswith('.uasset')}
    path = lambda n: '/%s/%s.%s_C' % (mod, os.path.relpath(f[n], top)[:-7].replace(os.sep, '/'), n)
    return [path(n) for n in sorted(f) if n + '_StaticInfo' in f], [path(n) for n in sorted(f) if n.startswith('BP_') and n != 'BP_FOBR_Hand' and b'BPC_FOBR_Prompt' in open(f[n], 'rb').read()]


@tool
def real_check(mod: str = 'FOBR', start: bool = False):
    """After an install the user agreed to: every item of a folder mod once in the real game. Each is put into the inventory, taken in hand and photographed; each gun with a prompt is set up, sat down at and left again. Reports what does not load, what stays empty and new errors in the game's log. Only offline or on the user's own server, never as a guest. start: start the game if it is closed. The keyboard itself is not tested."""
    from swk import gamelink as g
    if not g.process() and not start:
        return {'ok': False, 'error': 'Brick Rigs is closed (start=true starts it)'}
    if not g.process():
        S.quiet.room(6, 'Brick Rigs')
    g.start()
    i = g.info(); call = lambda o, f, **a: g.call(o, f, **a).get('result')
    if not call('KismetSystemLibrary', 'IsServer'):
        return {'ok': False, 'error': 'this is somebody else\'s server: not here'}
    me = i.get('pawn') and i['pawn']['id']
    if not me:
        return {'ok': False, 'error': 'no character yet: spawn on a map first', 'world': i['world']}
    size = os.path.getsize(LOGS) if os.path.exists(LOGS) else 0; items, guns = names(mod); out = []; d = os.path.join(RUN, 'real'); os.makedirs(d, exist_ok=True)
    inv = call(me, 'GetComponentByClass', ComponentClass='InventoryComponent'); get = lambda o, p: g.ask({'op': 'get', 'obj': o, 'props': [p]})[p]

    def one(kind, path, fn):
        n = path.rsplit('.', 1)[1]; r = {'what': n, 'as': kind}
        try:
            r['wrong'] = fn(path, n)
        except g.GameError as e:
            r['wrong'] = [str(e)[:200]]
            if not g.process():
                r['wrong'].append('THE GAME IS GONE'); out.append(r); raise
        out.append(r)

    def item(path, n):
        if not call(inv, 'SpawnItems', ItemClass=path, Amount=1):
            return ['not accepted by the inventory']
        time.sleep(.4); a = [x for x in g.ask({'op': 'find', 'class': path, 'limit': 5, 'in_world': True})]
        if a:
            call(me, 'EquipItem', InItem=a[0]['id'], bSkipUnequip=True); time.sleep(1.2); g.screenshot(os.path.join(d, n + '.png'))
        call(inv, 'EmptyInventory', bCallDelegates=True); time.sleep(.3)
        return [] if a else ['gone right after it was given']

    def gun(path, n):
        bad = []; m = g.ask({'op': 'spawn', 'class': path, 'at': g.place([], 250)})['id']
        try:
            time.sleep(1.5); g.screenshot(os.path.join(d, n + '.png')); p = g.ask({'op': 'find', 'class': '/%s/Core/BPC_FOBR_Prompt.BPC_FOBR_Prompt_C' % mod, 'limit': 5, 'in_world': True}); it = get(m, 'Owner')
            if not it or not p:
                return ['no item or no prompt at it']
            call(p[0]['id'], 'Ask', It=it, Arm=False); time.sleep(2.5)
            if not get(m, 'Man'):
                bad.append('did not sit down')
            else:
                g.screenshot(os.path.join(d, n + '_seated.png')); call(it, 'SrvLeave'); time.sleep(2.5)
                if get(m, 'Man'):
                    bad.append('did not get up')
        finally:
            g.delete(m); time.sleep(.5)
        return bad
    try:
        for p in items: one('item', p, item)
        for p in guns: one('gun', p, gun)
    except g.GameError:
        pass
    log = open(LOGS, encoding='utf-8', errors='replace').read()[size:] if os.path.exists(LOGS) else ''
    err = sorted({l.split(']', 2)[-1].strip()[:240] for l in log.splitlines() if 'Error:' in l and mod in l})
    return {'ok': not err and all(not x['wrong'] for x in out), 'tried': len(out), 'wrong': [x for x in out if x['wrong']], 'log': err[:15], 'pictures': d}
