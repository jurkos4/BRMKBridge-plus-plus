"""self-check of look / change / graph / bp_write / structure / do in the open editor. Uses only its own assets in /Game/BRMKDevTest:  python check_control.py"""
import sys, server as S
sys.modules['server'] = S
import assets, more, anything as T, ops  # noqa: F401
F = '/Game/BRMKDevTest/'; bad = 0


def ck(what, ok, *info):
    global bad
    bad += not ok; print('ok  ' if ok else 'BAD ', what, *([str(i)[:700] for i in info] if not ok else []))


S.ed('''
import time
n = str(int(time.time()))
for k, c, f in (("BP_Ctl", unreal.Actor, unreal.BlueprintFactory), ("WBP_Ctl", unreal.UserWidget, unreal.WidgetBlueprintFactory)):
    if not unreal.EditorAssetLibrary.does_asset_exist(A["f"] + k):
        x = f(); x.set_editor_property("parent_class", c); assert unreal.AssetToolsHelpers.get_asset_tools().create_asset(k, A["f"][:-1], None, x)
RESULT = 1''', f=F)
B, W = F + 'BP_Ctl', F + 'WBP_Ctl'
r = T.structure(B)
T.structure(B, remove=[v.split()[0].split(':')[0] for v in r['variables']])
if not any(c.startswith('Lamp ') for c in r['components']):
    ck('add components', T.structure(B, add={'component': {'Box': 'StaticMeshComponent', 'Lamp': ['PointLightComponent', 'Box']}})['ok'])
r = T.structure(B, add={'variable': {'Speed': 'float', 'Names': 'string[]', 'Spot': 'struct:Vector', 'Who': 'object:Actor'}}); ck('add variables', r['ok'], r)
r = T.structure(B); ck('parts read back', len(r['variables']) >= 4 and len([c for c in r['components'] if c.split()[0] in ('Box', 'Lamp')]) == 2, r)
if 'Twice' not in r['graphs']:
    r = T.structure(B, add={'function': {'Twice': {'in': {'A': 'float'}, 'out': {'B': 'float'}}}}); ck('add function', r['ok'], r)
r = T.change(B, {'Speed': 12.5, 'Spot': [1, 2, 3], 'Names': ['a', 'b c'], 'bReplicates': True}); ck('class defaults', r['ok'], r)
r = T.look(B, ['Speed', 'Spot.Y', 'Names[1]', 'bReplicates']); ck('defaults read back', r['ok'] and [r['values'][k] for k in ('Spot.Y', 'Names[1]', 'bReplicates')] == ['2.000000', 'b c', 'True'], r)
r = T.change(B + ':Lamp', {'Intensity': 777, 'LightColor': [10, 20, 30], 'RelativeLocation': [0, 0, 50]}); ck('component values', r['ok'], r)
r = T.change(B + ':Box', {'StaticMesh': '/Engine/BasicShapes/Cube'}); ck('asset into a slot', r['ok'] and 'Cube' in r['now']['StaticMesh'], r)
r = T.look(B + ':Lamp'); ck('only differences shown', r['values'].get('Intensity', '').startswith('777') and len(r['values']) < 15, r)
r = T.change(B, {'Speed': 'fast'}); ck('bad value refused', not r['ok'] and 'float' in str(r), r)
r = T.change(B, {'Sped': 1}); ck('unknown name refused', not r['ok'], r)
old = [l.split()[0] for l in T.graph(B)['text'].splitlines() if l]
r = T.bp_write(B, ('delete ' + ' '.join(old) + '\n' if old else '') + '''a: event Actor.ReceiveBeginPlay
h: call Actor.HasAuthority
b: branch Condition=@h
d: call KismetSystemLibrary.Delay Duration=0.5
g: get Speed
m: call KismetMathLibrary.Multiply_FloatFloat A=@g B=2.0
s: set Speed Speed=@m
c: custom_event Boom multicast reliable Power=float
p: call KismetSystemLibrary.PrintString InString="hello there" bPrintToLog=true
a > b.then > d > s
c > p'''); ck('write a graph', r['ok'], r); ids = r.get('ids', {})
g = T.graph(B); ck('graph reads as text', 'Duration=0.5' in g['text'] and g['nodes'] == 9, g); print(g['text'])
if ids:
    r = T.bp_write(B, '%s.Duration = 0.25' % ids['d'][:6]); ck('change one pin by short id', r['ok'] and 'Duration=0.25' in T.graph(B)['text'], r)
    r = T.bp_write(B, 'x: call KismetSystemLibrary.Delay Duration=1\n%s.nonsense > x' % ids['d'][:6]); ck('a wrong line changes nothing', not r['ok'] and T.graph(B)['nodes'] == 9 and r['at'].get('line') == 2, r)
r = T.look('class:KismetMathLibrary', find='Multiply_Float'); ck('functions of a class', any('Multiply_FloatFloat' in x for x in r['list']), r)
r = T.change('class:KismetMathLibrary', call='Multiply_FloatFloat', args={'A': 6, 'B': 7}); ck('call a function', r['ok'] and r['result']['value'].startswith('42'), r)
# menu
m = T.structure(W); have = m.get('menu', '')
root = have.split()[0] if have else None
if root is None:
    root = 'Root'; ck('menu root', T.structure(W, add={'widget': {'Root': ['CanvasPanel']}})['ok'])
gone = [n for n in ('Row', 'Title', 'Go') if n in have.split()]
if gone:
    T.structure(W, remove=gone[:1]); T.structure(W, remove=[n for n in gone if n in T.structure(W)['menu'].split()])
r = T.structure(W, add={'widget': {'Row': ['VerticalBox', root], 'Title': ['TextBlock', 'Row'], 'Go': ['Button', 'Row']}}); ck('add menu parts', r['ok'], r)
r = T.structure(W, move={'Go': ['Row', 0]}); t = T.structure(W)['menu']; ck('move a menu part', r['ok'] and t.index('Go') < t.index('Title'), r, t); print(t)
r = T.change(W + ':Title', {'Text': 'Hello', 'Slot.Padding': '(Left=4,Top=8,Right=4,Bottom=8)', 'ColorAndOpacity.SpecifiedColor': [1, .5, 0, 1]}); ck('menu part values', r['ok'], r)
r = T.structure(W, add={'widget': {'Bad': ['TextBlock', 'Title']}}); ck('text cannot hold parts', not r['ok'], r)
r = T.structure(W, remove=['Row']); ck('remove with children', r['ok'] and 'Title' not in T.structure(W)['menu'], r)
# level and many steps
r = T.do([{'tool': 'structure', 'what': B}, {'tool': 'change', 'what': B, 'set': {'Speed': 3}}, {'tool': 'look', 'what': B, 'get': ['Speed']}]); ck('three steps, one answer', r['ok'] and r['answer']['values']['Speed'].startswith('3'), r)
r = T.do([{'tool': 'look', 'what': B}, {'tool': 'look', 'what': B, 'get': ['Nope']}, {'tool': 'change', 'what': B, 'set': {'Speed': 99}}]); ck('stops at the step that fails', not r['ok'] and r['failed_step'] == 2 and T.look(B, ['Speed'])['values']['Speed'].startswith('3'), r)
r = T.look('level:*'); ck('actors of the level', r.get('found', 0) > 0, r)
r = S.ed('RESULT = [D.stock_levels_locked(), bool(unreal.EditorAssetLibrary.does_asset_exist("/Game/BrickRigs/Maps/TestLevel/TestLevel"))]'); ck('stock levels locked', r[0], r)
print('ALL OK' if not bad else '%d BAD' % bad)
S.SESSION.close()
