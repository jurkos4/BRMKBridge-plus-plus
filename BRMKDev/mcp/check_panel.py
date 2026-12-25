"""presses the panel's buttons on an empty folder of its own.  python check_panel.py"""
import os, runpy, sys, tempfile, tkinter as tk
d = tempfile.mkdtemp(); [os.makedirs(os.path.join(d, x)) for x in ('line', 'sessions')]; there = lambda n: os.path.exists(os.path.join(d, n)); sys.argv = ['panel.py', d]; done = []


def run(w, *_):
    a, b = [x for f in w.winfo_children() if isinstance(f, tk.Frame) for x in f.winfo_children()]
    a.invoke(); assert there('PAUSE') and 'Resume' in a['text']; a.invoke(); assert not there('PAUSE') and 'Pause' in a['text']
    a.invoke(); b.invoke(); assert there('STOP') and 'Continue' in b['text']; b.invoke(); assert not there('STOP') and not there('PAUSE') and 'Stop' in b['text']; done.append(1); w.destroy(); raise SystemExit


tk.Tk.mainloop = run; 
try: runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'panel.py'))
except SystemExit: pass
assert done; print('ok')
