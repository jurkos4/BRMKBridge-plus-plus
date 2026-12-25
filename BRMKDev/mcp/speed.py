"""brmk-dev: did a mod get slower than its last version, and which part of it?"""
import json, os, re, time
import server as S
import swarm
from server import tool, ed, RUN

CODE = r'''
import time
def test(t):
    b = t.open_ground(); t.put(t.on_server(t.pawn(0)), b + V(-700, 0, 90), 0); N = ARGS['n']; out = {}; base = []
    def ms(k):          # the quicker frames: hiccups come from outside
        f = sorted(k)[len(k) // 10:len(k) // 2 + 1]; return 1000 * sum(f) / len(f) if f else 0
    def look(sec):
        n = len(E.Run.now.ft); yield t.wait(sec); base_or.append(ms(E.Run.now.ft[n + 3:]))
    base_or = []; yield t.wait(2)
    yield from look(ARGS['s']); base.append(base_or[-1])
    for c in ARGS['classes']:
        had = []
        try:
            for i in range(N): had.append(t.spawn(c, b + V(i % 4 * 150, i // 4 * 150 - 150, 20)))
        except Exception as e: t.note('not put down', c, str(e)[:100])
        yield t.wait(.5); yield from look(ARGS['s']); m = base_or[-1]; live = [a for a in had if a and unreal.SystemLibrary.is_valid(a)]
        for a in live:
            for k in a.get_attached_actors(): k.destroy_actor()
            a.destroy_actor()
        yield t.wait(.4); yield from look(ARGS['s']); base.append(base_or[-1])
        if live: out[c.split('.')[-1][:-2]] = round((m - (base[-1] + base[-2]) / 2) / len(live), 4)          # against the empty place just before and after
    d = [abs(b - (a + c) / 2) for a, b, c in zip(base, base[1:], base[2:])]          # how wrong the same method is where nothing was put down
    t.log.append(['speed', out, round(sorted(base)[len(base) // 2], 2), round((sorted(d)[len(d) // 2] if d else 0) / N, 4)]); t.check('measured', bool(out))
'''


@tool
def speed_check(mod: str, version: str = '', skip: list = [], save: bool = True):
    """Did the mod get slower? Puts twelve of each of its items and things into an empty play session, one kind after the other, and measures how much longer a frame takes (milliseconds each, against the empty place before and after). Compared with the last saved measurement of that mod: what got slower, faster, is new. version = a name for this one. mod='/MyMod' or '/Game/MyMod'. Editor numbers: higher than in the game, only good for comparing on the same computer. Leave the editor alone meanwhile."""
    m = mod.rstrip('/'); f = os.path.join(RUN, 'speed_%s.json' % re.sub(r'\W+', '_', m).strip('_')); items, maybe = ed(swarm.FIND, 90, mod=[m]); L = [c for c in items + maybe if c.split('.')[-1][:-2] not in skip]
    if not L:
        return {'ok': False, 'error': 'nothing found under ' + m}
    a, b = {}, None
    for k in range(0, len(L), 16):          # parts of a minute each
        r = S.run_test('speed', 'import ed as E\n' + CODE, {'players': 1, 'mode': 'standalone', 'width': 640, 'height': 360}, 100, {'classes': L[k:k + 16], 'n': 12, 's': .8}); q = next((x for x in r.get('log', []) if x[1:2] == ['speed'] or x[0] == 'speed'), None)
        if not q:
            return {'ok': False, 'error': r.get('error') or 'not measured', 'log': r.get('log')}
        q = q[q.index('speed') + 1:]; a.update(q[0]); b = b or [q[1], 0]; b[1] = max(b[1], q[2])
    old = (json.load(open(f)) if os.path.exists(f) else []); was = old[-1] if old else None; now = {'version': version or time.strftime('%Y-%m-%d %H:%M'), 'each_ms': a, 'empty_ms': b[0], 'noise_ms': b[1]}
    if save:
        json.dump((old + [now])[-20:], open(f, 'w'), indent=1)
    r = {'ok': True, 'mod': m, 'measured': len(a), 'noise_ms_each': b[1], 'heaviest': dict(sorted(a.items(), key=lambda x: -x[1])[:8])}
    if was:
        r.update(compare(was, now), compared_with=was['version'])
    return r


def compare(was, now):
    """worse only when it is more than the measuring itself wobbles, and more than a quarter"""
    w, a = was['each_ms'], now['each_ms']; least = max(.06, 3 * max(was['noise_ms'], now['noise_ms'])); d = {k: [w[k], a[k]] for k in a if k in w}
    return {'slower': {k: v for k, v in d.items() if v[1] - v[0] > max(least, .25 * abs(v[0]))}, 'faster': {k: v for k, v in d.items() if v[0] - v[1] > max(least, .25 * abs(v[0]))}, 'new': {k: v for k, v in a.items() if k not in w}}


if __name__ == '__main__':
    q = lambda e, n=.01: {'each_ms': e, 'noise_ms': n}
    c = compare(q({'a': .1, 'b': .1, 'c': .5}), q({'a': .11, 'b': .3, 'c': .1, 'd': .2})); assert list(c['slower']) == ['b'] and list(c['faster']) == ['c'] and list(c['new']) == ['d']
    assert not compare(q({'a': .1}, .1), q({'a': .3}, .1))['slower']; print('ok')
