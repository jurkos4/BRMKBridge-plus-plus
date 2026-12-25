"""brmk-dev's window for the user: what Claude is doing in the editor, Pause / Stop."""
import json, os, quiet, socket, time, tkinter as tk
RUN = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_run'); STOP, PAUSE, STATUS = (os.path.join(RUN, x) for x in ('STOP', 'PAUSE', 'status.json'))
lock = socket.socket()
try:
    lock.bind(('127.0.0.1', 47811))          # one panel only
except OSError:
    raise SystemExit
w = tk.Tk(); w.title('Claude in the editor'); w.attributes('-topmost', True); w.geometry('340x92'); w.resizable(False, False)
text = tk.Label(w, text='idle', anchor='w', width=46); text.pack(padx=8, pady=8)
bar = tk.Frame(w); bar.pack()


def flip(path):
    os.remove(path) if os.path.exists(path) else open(path, 'w').close()


def stop():
    if os.path.exists(STOP):
        for p in (STOP, PAUSE):
            if os.path.exists(p):
                os.remove(p)
    else:
        open(STOP, 'w').close()


bp = tk.Button(bar, text='Pause', width=14, command=lambda: flip(PAUSE)); bp.pack(side='left', padx=6)
bs = tk.Button(bar, text='Stop', width=14, command=stop); bs.pack(side='left', padx=6)


def tick():
    try:
        s = json.load(open(STATUS)); t = s['text'] if s['text'] == 'idle' else '%s  (%d s)' % (s['text'], time.time() - s['time'])
    except Exception:
        t = 'idle'
    n = sum(x['waits'] for x in quiet.people()); t += '   +%d waiting' % n if n else ''
    st, pa = os.path.exists(STOP), os.path.exists(PAUSE)
    text['text'] = 'STOPPED - press Continue to let Claude go on' if st else 'PAUSED before the next step' if pa else t
    bp['text'], bs['text'], bs['bg'] = 'Resume' if pa else 'Pause', 'Continue' if st else 'Stop', '#8c8' if st else '#e88'
    w.after(400, tick)


tick(); w.mainloop()
