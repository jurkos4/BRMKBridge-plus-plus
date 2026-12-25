"""presses the panel's buttons on an empty folder of its own.  python check_panel.py"""
import json, os, runpy, sys, tempfile, time, tkinter as tk
d = tempfile.mkdtemp(); [os.makedirs(os.path.join(d, x)) for x in ('line', 'sessions')]; there = lambda n: os.path.exists(os.path.join(d, n)); sys.argv = ['panel.py', d]; done = []


def run(w, *_):
    a, b = [x for f in w.winfo_children() if isinstance(f, tk.Frame) for x in f.winfo_children()]
    a.invoke(); assert there('PAUSE') and 'Resume' in a['text']; a.invoke(); assert not there('PAUSE') and 'Pause' in a['text']
    a.invoke(); b.invoke(); assert there('STOP') and 'Continue' in b['text']; b.invoke(); assert not there('STOP') and not there('PAUSE') and 'Stop' in b['text']; clicks(sys._getframe(1).f_globals); done.append(1); w.destroy(); raise SystemExit


def clicks(g):
    """a click opens the newest picture; a long job and a question are told once, a short job not"""
    pic = os.path.join(d, 'a.png'); open(pic, 'w').close(); now = time.time(); opened, said = [], []; os.startfile = opened.append; g['tell'] = lambda *a: said.append(a[0])
    json.dump({'who': 'x', 'name': 'n', 'what': 'test_run', 'waits': False, 'since': now, 'made': pic}, open(os.path.join(d, 'sessions', 'x.json'), 'w')); json.dump([{'test': 't', 'ok': True, 'why': '', 'show': pic, 'time': now}], open(os.path.join(d, 'results.json'), 'w'))
    g['draw'](); L = [x for x in g['LINKS'] if x[2] == pic or callable(x[2])]; assert len(L) == 2, g['LINKS']
    for a, b, _ in L: g['click'](type('E', (), {'y': (a + b) / 2}))
    assert opened == [pic, pic], opened
    x = lambda who, state, ago: {'who': who, 'state': state, 'since': now - ago, 'what': 'swarm M', 'name': 'n'}
    g['busy'].clear(); g['watch']([x('a', 'works', 90), x('b', 'works', 5)]); g['watch']([x('a', 'was', 90), x('b', 'was', 5)]); assert len(said) == 1 and said[0].startswith('Done'), said
    json.dump({'text': 'Restore?'}, open(os.path.join(d, 'needs.json'), 'w')); os.utime(os.path.join(d, 'needs.json'), (now + 5, now + 5)); g['watch']([]); g['watch']([]); assert said[1:] == ['Claude needs you'], said


tk.Tk.mainloop = run; 
try: runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'panel.py'))
except SystemExit: pass
assert done; print('ok')
