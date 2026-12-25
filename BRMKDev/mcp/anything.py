"""brmk-dev, the short way: one address for everything, graphs as text, many steps in one call."""
import hashlib, json, os, re, shutil, time
import server as S
from server import tool, ed, keep, RUN

ADDR = '''address: '/Game/X/BP_Foo' (asset), '/Game/X/BP_Foo:defaults' (class defaults), '/Game/X/BP_Foo:Mesh' (component or menu part), 'level:Label' and 'level:Label:Component' (open level), 'play:Name' (server), 'play1:Name' (player 1's world), 'play1:me' (their character), 'play1:me:Component', 'class:KismetMathLibrary' (functions of a class), or any full object path'''


@tool
def look(what: str, get: list = [], find: str = '', all: bool = False, functions: bool = False, longest: int = 160):
    """Read anything. what = ADDRESS. Without more: only the properties that differ from the default. get: exact values by path, e.g. ['Mesh.RelativeLocation.X', 'Items[2].Name']. find: text in the property's name. functions: what can be called on it (with find). A name with * or a class after 'level:' / 'play:' ('level:*Tank*', 'play:BrickCharacter') lists the matching objects."""
    r = ed('RESULT = E.look(A["w"], A["g"], A["f"], A["a"], A["fn"], A["l"])', w=what, g=get, f=find, a=all, fn=functions, l=longest)
    return dict({'ok': 'error' not in r}, **r)


@tool
def change(what: str, set: dict = {}, call: str = '', args: dict = {}, save: bool = False):
    """Change anything. what = ADDRESS. set: {property path: value}: numbers, text, true, [x,y,z] for vectors and colours, asset paths, or Unreal's own text '(X=1,Y=2)'. call: name of any function on it, with args {name: value}; its results come back. A Blueprint is compiled afterwards; save writes the asset to disk. Files are backed up first (bp_history)."""
    pkg = what.split(':')[0]
    if pkg.startswith('/Game/') and set:
        keep(pkg, 'change')
    r = ed('RESULT = E.change(A["w"], A["s"], A["c"], A["a"], A["sv"])', w=what, s=set, c=call, a=args, sv=save)
    return dict({'ok': not r.get('problems')}, **r)


for f in (look, change):
    f.__doc__ = f.__doc__.replace('what = ADDRESS', ADDR if f is look else 'what = address as in look')


@tool
def do(steps: list, show: str = 'last'):
    """Many steps in one call, in order, stopping at the first that fails. steps: [{tool: 'change', what: ..., set: ...}, {tool: 'bp_edit', ...}, {tool: 'wait', seconds: 1}]: any tool of this server, also those in help, with its arguments. '$1.imported.0.asset' as a value takes it from the answer of step 1. show: last | all | errors = whose answers come back."""
    import time
    out, pics = [], []

    def fill(v):
        if isinstance(v, str) and re.match(r'\$\d+(\.|$)', v):
            k = v[1:].split('.'); x = out[int(k[0]) - 1]
            for p in k[1:]:
                x = x[int(p)] if isinstance(x, list) else x[p]
            return x
        return [fill(x) for x in v] if isinstance(v, list) else {a: fill(b) for a, b in v.items()} if isinstance(v, dict) else v
    for i, s in enumerate(steps):
        s = dict(s); n = s.pop('tool', None)
        if os.path.exists(S.STOP):
            return {'ok': False, 'error': 'stopped by the user before step %d' % (i + 1)}
        try:
            if n == 'wait':
                time.sleep(min(float(s['seconds']), 60)); r = {'ok': True}
            elif n not in S.TOOLS or n == 'do':
                r = {'ok': False, 'error': 'no such tool: %s' % n}
            else:
                S.status('%d/%d %s' % (i + 1, len(steps), n)); r = S.TOOLS[n](**fill(s))
        except Exception as e:
            r = {'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}
        r = dict(r); pics += r.pop('png', []); out.append(r)
        if not r.get('ok', True):
            return S.Picture(ok=False, failed_step=i + 1, tool=n, answer=r, done=i, png=pics[:4])
    return S.Picture(ok=True, steps=len(steps), png=pics[:6], **({'answers': out} if show == 'all' else {'answer': out[-1]} if show == 'last' and out else {}))


@tool
def help(tools: list = []):
    """More tools, not listed to keep the list short; run them with do. Without names: one line each. With names: their arguments and what they do."""
    if tools:
        return {'ok': True, 'tools': [S.schema(S.TOOLS[n]) if n in S.TOOLS else n + ': no such tool' for n in tools]}
    return {'ok': True, 'tools': {n: re.split(r'(?<=[.:]) ', S.TOOLS[n].__doc__)[0][:150] for n in S.RARE}}


# ------------------------------------------------------------------------------------------------ graphs as text
def short(nodes):
    """the nodes as lines: id Title {in-values} <- data links, -> exec links. Exec order from the events on"""
    ids = {n['id'] for n in nodes}; w = 6
    while len({i[:w] for i in ids}) < len(ids):
        w += 2
    cut = lambda link: '%s.%s' % (link.split('.')[0][:w], link.split('.', 1)[1])
    by, order, seen = {n['id']: n for n in nodes}, [], set()
    ex = lambda n, d: [p for p in n['pins'] if p['type'] == 'Exec' and p['dir'] == d]

    def go(i):
        todo = [i]
        while todo:
            i = todo.pop()
            if i in seen or i not in by:
                continue
            seen.add(i); order.append(by[i])
            todo += [l.split('.')[0] for p in reversed(ex(by[i], 'out')) for l in p.get('links', [])]
    for n in sorted(nodes, key=lambda n: (n['y'], n['x'])):
        if not ex(n, 'in') and ex(n, 'out'):
            go(n['id'])
    for n in sorted(nodes, key=lambda n: (n['x'], n['y'])):
        go(n['id'])
    out = []
    for n in order:
        a = []
        for p in n['pins']:
            if p['dir'] == 'in' and p['type'] != 'Exec':
                if p.get('links'):
                    a.append('%s<-%s' % (p['name'], ','.join(cut(l) for l in p['links'])))
                elif p.get('value') and not p.get('hidden'):
                    a.append('%s=%s' % (p['name'], p['value'][:60]))
        e = [('' if p['name'] == 'then' else p['name']) + '>' + ','.join(cut(l).replace('.execute', '') for l in p['links']) for p in ex(n, 'out') if p.get('links')]
        out.append('%s %s%s%s%s' % (n['id'][:w], n['title'].replace('\n', ' '), ' {%s}' % ', '.join(a) if a else '', '  ' + ' '.join(e) if e else '', '  ERROR ' + n['error'] if n.get('error') else ''))
    return out


@tool
def graph(bp: str, graph: str = 'EventGraph', find: str = '', near: str = '', depth: int = 2):
    """Read a Blueprint graph as short text, about a fifth of bp_read: one line per node in the order it runs: 'id Title {input=value, input<-node.pin}  >next  else>other'. find: text in the title; near: a node id, with what is within depth links."""
    r = json.loads(ed(S.load(bp) + 'RESULT = D.read_graph(bp, A["g"], A["f"], A["n"], A["d"])', bp=bp, g=graph, f=find, n=near, d=depth))
    return {'ok': True, 'nodes': r['nodes_in_graph'], 'text': '\n'.join(short(r['nodes']))} if r['ok'] else r


KINDS = ('call', 'event', 'custom_event', 'get', 'set', 'branch', 'sequence', 'self', 'cast', 'macro', 'make', 'break', 'make_array', 'spawn', 'widget', 'component', 'select', 'reroute', 'comment')
WORD = r'''"(?:[^"\\]|\\.)*"|\([^)]*\)|[^\s=]+'''


def parse(text):
    """bp_write's text -> the operations of bp_edit"""
    adds, links, sets, own = [], [], [], {}
    lines = [l.split(' //')[0].strip() for l in text.splitlines()]
    for no, l in enumerate(lines, 1):
        if not l or l.startswith('//'):
            continue
        m = re.match(r'(\w+)\s*:\s*(\w+)\s*(.*)$', l)
        if m:
            i, k, rest = m.groups()
            if k not in KINDS:
                raise ValueError('line %d: unknown kind %s (%s)' % (no, k, ', '.join(KINDS)))
            o = {'op': 'add', 'id': i, 'kind': k}; pairs = re.findall(r'(\w+(?:\.\w+)*)=(%s)' % WORD, rest); head = re.sub(r'(\w+(?:\.\w+)*)=(%s)' % WORD, '', rest).split()
            assert not (k == 'make_array' and head), 'make_array takes no values on its own line: write  %s.[0] = @node' % i      # these used to vanish without a word
            if k in ('call', 'event', 'macro', 'get', 'set') and head:
                c, _, n = head[0].rpartition('.'); o['name'] = n; o['class'] = c
            elif k == 'custom_event':
                o['name'] = head[0]; o['net'] = next((x for x in head if x in ('multicast', 'server', 'client')), ''); o['reliable'] = 'reliable' in head
                o['params'] = [dict(name=a, **({'type': 'object', 'of': '@' + b.split(':')[1]} if b.startswith('object:') else {'type': 'struct', 'of': '@' + b.split(':')[1]} if b.startswith('struct:') else {'type': b})) for a, b in pairs]; pairs = []
            elif k in ('cast', 'spawn', 'widget', 'component', 'make', 'break') and head:
                o['class'] = head[0]
            elif k == 'comment':
                o['name'] = rest.strip('" '); pairs = []
            adds.append(o); own[i] = o
            for a, b in pairs:
                b = b[1:-1].replace('\\"', '"') if b.startswith('"') else b
                n = b.split('.')[0]
                (links.append((b, i + '.' + a, no)) if n.startswith('@') else sets.append({'op': 'set', 'id': i, 'pin': a, 'value': b}))
            continue
        if re.match(r'(delete|break|refresh|add_pin)\s', l):
            k, *w = l.split()
            for x in w:
                n, _, p = x.partition('.'); links.append(({'op': k, 'id': n, **({'pin': p} if k == 'break' else {})}, None, no))
            continue
        if '>' in l:
            c = [x.strip() for x in l.split('>')]
            for n, (a, b) in enumerate(zip(c, c[1:])):          # in the middle of a chain a pin is where it goes on, at the end where it arrives
                links.append(((a if '.' in a else a + '.then'), (b if '.' in b and n == len(c) - 2 else b.split('.')[0] + '.execute'), no))
            continue
        m = re.match(r'(\w+)\.([^=]*[^=\s])\s*=\s*(.+)$', l)
        if m:
            n, p, b = m.groups(); b = b.strip()
            links.append((b, n + '.' + p, no) if b.startswith('@') else ({'op': 'set', 'id': n, 'pin': p, 'value': b.strip('"')}, None, no)); continue
        raise ValueError('line %d not understood: %s' % (no, l))
    # places: a column per step of the exec chain, values left below their user
    col = {}
    for a, b, _ in links:
        if b and isinstance(a, str) and not a.startswith('@') and b.split('.')[0] in own:
            col[b.split('.')[0]] = max(col.get(b.split('.')[0], 0), col.get(a.split('.')[0], 0) + 1)
    rows = {}
    for o in adds:
        flow = o['id'] in col or o['kind'] in ('event', 'custom_event'); c = col.get(o['id'], 0) if flow else next((col.get(b.split('.')[0], 1) - .5 for a, b, _ in links if b and isinstance(a, str) and a.lstrip('@').split('.')[0] == o['id']), 0)
        rows[c] = rows.get(c, -1) + 1; o['x'] = int(c * 320); o['dy'] = rows[c] * 180 + (0 if flow else 160)
    return adds, sets, links


@tool
def bp_write(bp: str, text: str, graph: str = 'EventGraph', save: bool = False):
    """Write into a Blueprint graph as text; everything is one undo step, nothing changes if one line fails, then it is compiled. New nodes get free space below. One line each:
    a: event Actor.ReceiveBeginPlay | c: custom_event Boom multicast reliable Power=float Who=object:Actor
    b: branch Condition=@h | h: call Actor.HasAuthority | d: call KismetSystemLibrary.Delay Duration=1.0 | v: get Count | s: set Count Count=@v | m: macro ForEachLoop Array=@v
    x: cast BrickCharacter Object=@v | n: spawn /Game/X/BP_Y.BP_Y_C | k: call MyFunction | ac: component /Script/Engine.CameraComponent self=@actor | t: comment some words
    Values: pin=value, pin=@node (its result) or pin=@node.pin. Runs: a > b.then > d > k ; b.else > s. Existing nodes by the id from graph: 3fa91c.then > d ; 3fa91c.Duration = 2 ; delete 3fa91c ; break 3fa91c.then"""
    adds, sets, links = parse(text)
    r = ed(S.load(bp) + 'RESULT = E.names(bp, A["g"], A["o"])', bp=bp, g=graph, o=[[o.get('class', ''), [p['of'] for p in o.get('params', []) if p.get('of')], o['kind']] for o in adds])
    if r.get('error'):
        return {'ok': False, 'error': r['error']}
    for o, (c, of) in zip(adds, r['classes']):
        if o.get('class'):
            o['class'] = c
        for p in o.get('params', []):
            if p.get('of'):
                p['of'] = of.pop(0)
        o['y'] = r['bottom'] + 300 + o.pop('dy')
    gone = [a for a, b, _ in links if isinstance(a, dict) and a['op'] == 'delete']          # first: an event can only be there once
    ops = gone + [x for o in adds for x in S.spell(o)] + sets
    for a, b, no in links:
        if isinstance(a, dict):
            ops += [a] if a['op'] != 'delete' else []
        else:
            a = a.lstrip('@'); ops.append({'op': 'connect', 'from': a if '.' in a else a + '.*', 'to': b, 'line': no})
    kept = keep(bp, 'write'); r = json.loads(ed(S.load(bp) + 'RESULT = D.edit_graph(bp, A["g"], A["o"])', bp=bp, g=graph, o=json.dumps(ops)))
    if not r['ok']:
        o = ops[r['failed_op']] if 'failed_op' in r else {}
        return {'ok': False, 'error': r['error'], 'at': {k: v for k, v in o.items() if k in ('id', 'pin', 'value', 'from', 'to', 'op', 'line', 'node')}, 'note': 'nothing was changed'}
    c = S.bp_compile(bp, save); out = {'ok': c['ok'], 'ids': {k: v[:8] for k, v in r['made'].items()}}
    if c.get('messages') or not c['ok']:
        out['compile'] = c
    if save:
        out['saved'] = c.get('saved', False)
    return out


@tool
def bp_rewrite(bp: str, texts: list, graph: str = 'EventGraph', force: bool = False):
    """Empty a graph and write it anew from texts (each as in bp_write, called events first), then compile and save. Does nothing when these very texts were written last and nobody has touched the graph since: a build script can always send everything. force writes all the same. The state before is in bp_history."""
    f = os.path.join(S.RUN, 'written.json'); k = bp + ':' + graph; sha = lambda b: hashlib.sha1(b.encode()).hexdigest(); text = sha('\n\n'.join(texts))
    def now():
        g = ed(S.load(bp) + 'RESULT = D.read_graph(bp, A["g"], "", "", 0)', bp=bp, g=graph); return [n['id'] for n in json.loads(g)['nodes']], sha(g)
    try:
        seen = json.load(open(f))
    except (OSError, ValueError):
        seen = {}
    ids, is_ = now()
    if not force and seen.get(k) == [text, is_]:
        return {'ok': True, 'same': True}
    for i, t in enumerate(texts):
        r = bp_write(bp, (''.join('delete %s\n' % x for x in ids) if i == 0 else '') + t, graph, i == len(texts) - 1)
        if not r['ok']:
            return dict(r, part=i, begins=t.strip().split('\n')[0][:80], note='the graph is now half written: fix the text and run it again')
    seen[k] = [text, now()[1]]; json.dump(seen, open(f, 'w'))
    return {'ok': True, 'parts': len(texts)}


@tool
def build_point(name: str, folder: str = '', restore: bool = False):
    """Undo for a whole build. Before it: build_point('turret', '/MyMod/Core') copies every asset under that folder as it is on disk. After it, with restore=true: everything that differs goes back at once and is reloaded in the editor (what is there now goes to bp_history first; stop play first). Assets that are new since then are named, never deleted. Without folder or restore: what differs now."""
    p = os.path.join(S.HIST, '_points', re.sub(r'\W+', '_', name)); m = os.path.join(p, 'point.json')
    if folder:
        src = os.path.dirname(S.disk(folder.rstrip('/') + '/x')); assert os.path.isdir(src), 'no such folder: ' + folder
        if os.path.isdir(p):
            old = p + '_' + time.strftime('%Y%m%d_%H%M%S'); os.rename(p, old)
        shutil.copytree(src, os.path.join(p, 'files')); json.dump({'folder': folder.rstrip('/'), 'src': src, 'when': time.strftime('%Y-%m-%d %H:%M')}, open(m, 'w'))
        return {'ok': True, 'kept': sum(len(x[2]) for x in os.walk(src))}
    if not os.path.exists(m):
        return {'ok': False, 'error': 'no such point', 'points': os.listdir(os.path.join(S.HIST, '_points')) if os.path.isdir(os.path.join(S.HIST, '_points')) else []}
    j = json.load(open(m)); F = os.path.join(p, 'files'); L = lambda d: {os.path.relpath(os.path.join(a, x), d) for a, _, fs in os.walk(d) for x in fs}; was, now = L(F), L(j['src'])
    same = lambda x: open(os.path.join(F, x), 'rb').read() == open(os.path.join(j['src'], x), 'rb').read(); diff = sorted(x for x in was if x not in now or not same(x)); pk = lambda x: j['folder'] + '/' + os.path.splitext(x)[0].replace('\\', '/')
    out = {'ok': True, 'from': j['when'], 'differs': [pk(x) for x in diff], 'new_since': sorted(pk(x) for x in now - was)}
    if restore and diff:
        if ed('RESULT = bool(E.worlds())'):
            return {'ok': False, 'error': 'a play session is running'}
        for x in diff:
            keep(pk(x), 'before-undo'); os.makedirs(os.path.dirname(os.path.join(j['src'], x)), exist_ok=True); shutil.copy2(os.path.join(F, x), os.path.join(j['src'], x))
        out['reloaded'] = ed('RESULT = bool(unreal.EditorLoadingAndSavingUtils.reload_packages([unreal.load_package(p) for p in A["p"]])[0])', 110, p=out['differs']); out['restored'] = len(diff)
    return out


@tool
def structure(what: str, add: dict = {}, remove: list = [], move: dict = {}, save: bool = False):
    """Parts of a Blueprint or menu. Alone: its parts, variables, functions and graphs. add: {variable: {Name: 'float'}, component: {Name: 'StaticMeshComponent'} or {Name: ['PointLightComponent', 'Parent']}, function: {Name: {in: {A: 'float'}, out: {B: 'bool'}}}, widget: {Name: ['TextBlock', 'ParentPanel']}}. Types: bool int float string name text, object:Class, struct:Vector, '[]' at the end = list. move (menus): {Part: ['ParentPanel', place]}. remove: names of variables, components or menu parts. Then set values with change '/Game/X/BP:Name'."""
    if add or remove or move:
        keep(what, 'structure')
    r = ed('RESULT = E.structure(A["w"], A["a"], A["r"], A["m"], A["s"])', w=what, a=add, r=remove, m=move, s=save)
    return dict({'ok': not r.get('problems')}, **r)
