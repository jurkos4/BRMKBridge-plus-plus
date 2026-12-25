"""brmk-dev: 'exists AND its value ...' in one Branch reads from what does not exist (Blueprints work out both halves): split into Branches in a row."""
import json
import server as S
from server import tool, ed, keep

OPS = {'AND Boolean': 'and', 'OR Boolean': 'or', 'NOT Boolean': 'not'}
RANDOM = ('Random', 'Rand')


def plan(nodes):
    """operations for edit_graph, how many Branches are split, and why some are not"""
    by = {n['id']: n for n in nodes}; ups = {}
    pin = lambda n, name: next((p for p in n['pins'] if p['name'].lower() == name), {})
    src = lambda n, name: (pin(n, name).get('links') or [None])[0]

    def up(i, busy=()):
        """all pure nodes a value is worked out from"""
        if i in ups:
            return ups[i]
        n = by[i]; r = {i}
        if not any(p['type'] == 'Exec' for p in n['pins']) and i not in busy:
            for p in n['pins']:
                if p['dir'] == 'in':
                    for l in p.get('links', []):
                        r |= up(l.split('.')[0], busy + (i,))
        ups[i] = r
        return r

    def tree(link, const=None):
        n = by[link.split('.')[0]] if link else None; k = OPS.get(n['title'].replace('\n', ' ')) if n else None
        if k == 'not':
            return ('not', [tree(src(n, 'a'), pin(n, 'a').get('value'))])
        if k:
            out = []
            for p in n['pins']:
                if p['dir'] == 'in' and p['type'] == 'Boolean' and p['name'] != 'self':
                    t = tree((p.get('links') or [None])[0], p.get('value', 'false')); out += t[1] if t[0] == k else [t]
            return (k, out)
        return ('leaf', link, const)

    leaves = lambda t: [t] if t[0] == 'leaf' else [l for x in t[1] for l in leaves(x)]
    size = lambda t: sum(len(up(l[1].split('.')[0])) for l in leaves(t) if l[1])
    title = lambda i: by[i]['title']
    risky = lambda t: any(title(i) in ('Is Valid', 'Is Valid Class', 'Is Valid Index', 'Length') or title(i).startswith('Is Valid') for l in leaves(t) if l[1] for i in up(l[1].split('.')[0]))
    ops, done, kept, num = [], 0, 0, [0]
    for n in nodes:
        if n['class'] != 'K2Node_IfThenElse' or not src(n, 'condition') or not pin(n, 'execute').get('links'):
            continue
        t = tree(src(n, 'condition'))
        if t[0] == 'leaf' or t[0] == 'not' and t[1][0][0] == 'leaf' or not risky(t):
            continue
        ls = leaves(t); seen, shared = set(), False
        for l in ls:          # a random number is drawn anew per Branch: two halves about the same draw stay together
            r = {i for i in (up(l[1].split('.')[0]) if l[1] else ()) if title(i).startswith(RANDOM)}; shared |= bool(r & seen); seen |= r
        if shared:
            kept += 1; continue
        T, F = pin(n, 'then').get('links', []), pin(n, 'else').get('links', []); done += 1; first = [True]
        for p in ('then', 'else', 'condition'):
            if pin(n, p).get('links'):
                ops.append({'op': 'break', 'id': n['id'], 'pin': p})

        def build(t, yes, no):
            """returns the exec inputs that start this check"""
            if t[0] == 'not':
                return build(t[1][0], no, yes)
            if t[0] == 'leaf':
                num[0] += 1; i = 'gd%d' % num[0]; ops.append((i, t, yes, no)); return [i + '.execute']
            c = sorted(t[1], key=size)          # what only asks whether X exists is smaller than what reads from X
            for x in reversed(c):
                yes, no = (build(x, yes, no), no) if t[0] == 'and' else (yes, build(x, yes, no))
            return yes if t[0] == 'and' else no
        a = len(ops); start = build(t, T, F)[0].split('.')[0]; mine = ops[a:]; del ops[a:]
        ren = {start: n['id']}; k = 0
        for i, l, y, no in mine:
            if i != start:
                k += 1; ops.append({'op': 'add', 'id': i, 'node': 'K2Node_IfThenElse', 'x': n['x'] + 40 * k, 'y': n['y'] + 60 * k})
        fix = lambda s: ren.get(s.split('.')[0], s.split('.')[0]) + '.' + s.split('.', 1)[1]
        for i, l, y, no in mine:
            b = ren.get(i, i)
            ops.append({'op': 'connect', 'from': l[1], 'to': b + '.Condition'} if l[1] else {'op': 'set', 'id': b, 'pin': 'Condition', 'value': (l[2] or 'false').lower()})
            ops += [{'op': 'connect', 'from': b + '.then', 'to': fix(x)} for x in y] + [{'op': 'connect', 'from': b + '.else', 'to': fix(x)} for x in no]
    return ops, done, kept


@tool
def bp_guard(bp: str, graph: str = 'EventGraph', apply: bool = False, save: bool = False):
    """Finds Branches that ask 'is X valid AND something of X' at once: the usual cause of 'Accessed None' errors, as Blueprints work out both halves. apply=true splits them into Branches in a row, validity first; what happens stays the same. Undo: bp_history."""
    r = json.loads(ed(S.load(bp) + 'RESULT = D.read_graph(bp, A["g"], "", "", 0)', 300, bp=bp, g=graph))
    if not r['ok']:
        return r
    ops, done, kept = plan(r['nodes']); out = {'ok': True, 'nodes': len(r['nodes']), 'branches_to_split': done, 'left_because_of_random': kept, 'new_branches': sum(o['op'] == 'add' for o in ops)}
    if apply and ops:
        out['backup'] = keep(bp, 'guard'); e = json.loads(ed(S.load(bp) + 'RESULT = D.edit_graph(bp, A["g"], A["o"])', 600, bp=bp, g=graph, o=json.dumps(ops)))
        if not e['ok']:
            return {'ok': False, 'error': e['error'], 'at': ops[e['failed_op']] if 'failed_op' in e else None}
        c = S.bp_compile(bp, save); out.update(ok=c['ok'], compile=c.get('messages'), nodes_with_errors=c.get('nodes'), saved=c.get('saved'))
    return out
