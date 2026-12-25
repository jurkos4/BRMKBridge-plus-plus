"""self-check of bp_write's text form, needs no editor:  python check_text.py"""
import server, anything as T, json
T_ = '''a: event Actor.ReceiveBeginPlay
c: custom_event Boom multicast reliable Power=float Who=object:Actor
h: call Actor.HasAuthority
b: branch Condition=@h        // only the server
d: call KismetSystemLibrary.Delay Duration=1.5
v: get Count
p: call KismetSystemLibrary.PrintString InString="two words" TextColor=(R=1,G=0,B=0,A=1)
a > b.then > d > p
b.else > 3fa91c
3fa91c.Duration = 2
p.Duration = @c.Power
delete 77aa11 88bb22
break 3fa91c.then'''
adds, sets, links = T.parse(T_)
assert [o['id'] for o in adds] == list('achbdvp') and adds[1]['net'] == 'multicast' and adds[1]['reliable'] and adds[1]['params'][1] == {'name': 'Who', 'type': 'object', 'of': '@Actor'}
assert {'op': 'set', 'id': 'p', 'pin': 'InString', 'value': 'two words'} in sets and {'op': 'set', 'id': 'p', 'pin': 'TextColor', 'value': '(R=1,G=0,B=0,A=1)'} in sets
w = [(a, b) for a, b, _ in links if b]
assert ('@h', 'b.Condition') in w and ('a.then', 'b.execute') in w and ('b.then', 'd.execute') in w and ('d.then', 'p.execute') in w and ('b.else', '3fa91c.execute') in w and ('@c.Power', 'p.Duration') in w, w
assert [a for a, b, _ in links if not b] == [{'op': 'set', 'id': '3fa91c', 'pin': 'Duration', 'value': '2'}, {'op': 'delete', 'id': '77aa11'}, {'op': 'delete', 'id': '88bb22'}, {'op': 'break', 'id': '3fa91c', 'pin': 'then'}]
for bad in ('x: nonsense A', 'what is this'):
    try:
        T.parse(bad); raise SystemExit('accepted: ' + bad)
    except ValueError:
        pass
print('ok')
