"""brmk-dev's window for the user: which Claude sessions work in the editor, what they do, Pause and Stop.  panel.py [folder] shows another _run folder (for pictures and tests)"""
import ctypes, json, os, quiet, socket, subprocess, sys, threading, time, tkinter as tk, urllib.request
from ctypes import wintypes
from tkinter import font as fonts
from clawd import pixels
OTHER = len(sys.argv) > 1; RUN = sys.argv[1] if OTHER else quiet.RUN; STOP, PAUSE = (os.path.join(RUN, x) for x in ('STOP', 'PAUSE')); LATELY = 15 * 60
if OTHER:
    quiet.LINE, quiet.SEEN = os.path.join(RUN, 'line'), os.path.join(RUN, 'sessions')
else:
    lock = socket.socket()
    try:
        lock.bind(('127.0.0.1', 47811))          # one panel only
    except OSError:
        raise SystemExit
BACK, CARD, LINE, FG, MUTE, ORANGE, RED, GREEN, SAY = '#0d1117', '#151b23', '#3d444d', '#f0f6fc', '#9198a1', '#d97757', '#f85149', '#3fb950', '#2a1d18'
W, P = 400, 4
DOES = {'test_run': 'Testing', 'test_all': 'Running all tests', 'test_sides': 'Testing from three sides', 'test_film': 'Filming', 'swarm': 'Sending in the swarm', 'bp_write': 'Writing a Blueprint', 'bp_rewrite': 'Writing a Blueprint', 'bp_read': 'Reading a Blueprint',
        'graph': 'Reading a Blueprint', 'bp_compile': 'Compiling', 'look': 'Looking at', 'change': 'Changing', 'do': 'Working on', 'play_start': 'Starting a play session', 'play_control': 'Running a play session', 'play_act': 'Playing', 'play_view': 'Watching', 'play_camera': 'Moving the camera',
        'editor_start': 'Starting the ModKit', 'editor_stop': 'Closing the ModKit', 'editor_shot': 'Taking a picture', 'import_file': 'Importing', 'from_blender': 'Fetching from Blender', 'cook_help': 'Reading how to cook', 'build_point': 'Keeping a safe copy', 'material': 'Working on a material', 'structure': 'Building parts'}
MOOD = {'test_film': 'film', 'play_camera': 'film', 'editor_shot': 'camera', 'swarm': 'swarm', 'test_sides': 'sides', 'test_run': 'players', 'test_all': 'players', 'play_start': 'players', 'play_act': 'players', 'import_file': 'import', 'from_blender': 'import'}

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('brmk.dev.panel')          # its own place in the taskbar, not Python's
front = ctypes.windll.user32.GetForegroundWindow()
w = tk.Tk(); w.withdraw(); w.title('Claude in the ModKit'); w.configure(bg=BACK); w.resizable(False, False); w.attributes('-topmost', True)


def square(n):
    """Clawd's face as an icon of n x n"""
    k = n // 16; m = tk.PhotoImage(width=n, height=n); off = (n - 15 * k) // 2
    for (x, y), c in pixels('idle').items():
        x, y = off + (x - 4) * k, off + (y - 6 + 3) * k; m.put(c, to=(x, y, x + k, y + k))
    return m


def sign(rows, c, k=3):
    m = tk.PhotoImage(width=len(rows[0]) * k, height=len(rows) * k)
    for y, r in enumerate(rows):
        for x, v in enumerate(r):
            if v != '.': m.put(c, to=(x * k, y * k, x * k + k, y * k + k))
    return m


icons = [square(n) for n in (64, 48, 32, 16)]; w.iconphoto(True, *icons)
PAUSED, PLAY, HALT = ['oo.oo'] * 6, ['o....', 'ooo..', 'ooooo', 'ooooo', 'ooo..', 'o....'], ['.....', 'ooooo', 'ooooo', 'ooooo', 'ooooo', 'ooooo']
S = {k: sign(r, c) for k, (r, c) in {'pause': (PAUSED, FG), 'play': (PLAY, BACK), 'stop': (HALT, RED), 'go': (PLAY, BACK)}.items()}
big, small, bold = fonts.Font(family='Segoe UI Semibold', size=11), fonts.Font(family='Segoe UI', size=9), fonts.Font(family='Segoe UI Semibold', size=9)
top = tk.Canvas(w, width=W, height=92, bg=BACK, highlightthickness=0); top.pack()
rows = tk.Canvas(w, width=W, height=10, bg=BACK, highlightthickness=0); rows.pack()
bar = tk.Frame(w, bg=BACK); bar.pack(fill='x', padx=12, pady=(4, 12))


def flip(path):
    os.remove(path) if os.path.exists(path) else open(path, 'w').close()
    draw()


def stop():
    if os.path.exists(STOP):
        for p in (STOP, PAUSE):
            if os.path.exists(p): os.remove(p)
    else:
        open(STOP, 'w').close()
    draw()


def button(cmd):
    b = tk.Button(bar, command=cmd, compound='left', font=bold, relief='flat', bd=0, padx=10, pady=7, width=150, cursor='hand2', highlightthickness=2, highlightbackground=BACK, highlightcolor=ORANGE, anchor='center'); b.pack(side='left', expand=True, fill='x', padx=3); return b


bp, bs = button(lambda: flip(PAUSE)), button(stop)


def cut(t, f, width):
    while f.measure(t) > width: t = t[:-2].rstrip() + '…' if not t.endswith('…') else t[:-2].rstrip() + '…'
    return t


def ago(s):
    return '%d s' % s if s < 100 else '%d min' % (s / 60)


def words(what):
    a, _, b = what.partition(' '); return (DOES[a] + (': ' + b.replace('_', ' ') if b and a not in ('play_start', 'editor_start') else '')) if a in DOES else 'Running ' + a if a.endswith('.py') else what.replace('_', ' ')


def sessions():
    """one row for each session: at work, waiting, or here lately"""
    now, out = time.time(), {}
    for x in quiet.people(): out.setdefault(x['who'], dict(x, state='waits' if x['waits'] else 'works', t=now - x['since']))
    for f in os.listdir(quiet.SEEN):
        p = os.path.join(quiet.SEEN, f)
        try:
            t = now - os.path.getmtime(p); x = json.load(open(p))
        except (OSError, ValueError):
            continue
        if t < LATELY: out.setdefault(x['who'], dict(x, state='rests', t=t))
    k = {'works': 0, 'waits': 1, 'rests': 2}; return sorted(out.values(), key=lambda x: (k[x['state']], x['t'] if x['state'] == 'rests' else -x['t']))[:6]


def results():
    try: return [x for x in json.load(open(os.path.join(RUN, 'results.json'))) if time.time() - x['time'] < 24 * 3600][:-5:-1]
    except (OSError, ValueError): return []


def show(path):
    if path and os.path.exists(path): os.startfile(path)


# ---- a Windows message when a long job is done or somebody must act
class NOTE(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('wnd', wintypes.HWND), ('id', wintypes.UINT), ('flags', wintypes.UINT), ('msg', wintypes.UINT), ('icon', wintypes.HANDLE), ('tip', wintypes.WCHAR * 128), ('state', wintypes.DWORD), ('mask', wintypes.DWORD),
                ('info', wintypes.WCHAR * 256), ('version', wintypes.UINT), ('title', wintypes.WCHAR * 64), ('kind', wintypes.DWORD), ('guid', ctypes.c_byte * 16), ('balloon', wintypes.HANDLE)]


sh = ctypes.windll.shell32; sh.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTE)]; note = NOTE(); note.size = ctypes.sizeof(note); told = [False]


def tell(title, text):
    """Windows' own message; nothing while a game or a film fills the screen"""
    q = ctypes.c_int(); sh.SHQueryUserNotificationState(ctypes.byref(q))
    if q.value in (2, 3, 4) or OTHER: return False
    if not told[0]:
        u = ctypes.windll.user32; u.LoadImageW.restype = wintypes.HANDLE; u.LoadImageW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        note.wnd = ctypes.windll.user32.GetParent(w.winfo_id()); note.id = 1; note.icon = note.balloon = u.LoadImageW(None, ico(), 1, 64, 64, 0x10); note.tip = 'Claude in the ModKit'; note.flags = 2 | 4; told[0] = bool(sh.Shell_NotifyIconW(0, ctypes.byref(note)))
    note.flags, note.title, note.info, note.kind = 2 | 4 | 16, title[:63], text[:255], 4 | 0x20 | 0x10; return bool(sh.Shell_NotifyIconW(1, ctypes.byref(note)))          # own icon, no sound


def ico():
    """the same face as a file, which Windows wants for its messages: a PNG in an ICO"""
    p = os.path.join(quiet.RUN, 'clawd.ico'); png = os.path.join(quiet.RUN, 'clawd.png'); icons[0].write(png, format='png'); d = open(png, 'rb').read(); open(p, 'wb').write(b'\0\0\1\0\1\0' + bytes([64, 64, 0, 0, 1, 0, 32, 0]) + len(d).to_bytes(4, 'little') + (22).to_bytes(4, 'little') + d); return p


busy = {}; asked = [time.time()]


def watch(L):
    """who worked for more than a minute and is done now"""
    for x in L:
        if x['state'] == 'works': busy[x['who']] = (x['since'], x['what'], x.get('name'))
        elif x['who'] in busy:
            since, what, n = busy.pop(x['who'])
            if time.time() - since > 60: tell('Done: ' + words(what), n or 'Claude session')
    p = os.path.join(RUN, 'needs.json')
    if os.path.exists(p) and os.path.getmtime(p) > asked[0]:
        asked[0] = os.path.getmtime(p)
        try: q = json.load(open(p, encoding='utf-8')); tell('Claude needs you', q['text'])
        except (OSError, ValueError, KeyError): asked[0] = 0          # half written: next time


# ---- a newer version on GitHub. Only a copy that was downloaded asks (it has version.txt), once a day at most
TOP = os.path.dirname(os.path.dirname(quiet.HERE)); FROM = 'https://raw.githubusercontent.com/jurkos4/BRMKBridge-plus-plus/main/version.txt'; newer = ['']


def ask():
    v = os.path.join(TOP, 'version.txt')
    if OTHER or not os.path.exists(v): return
    try:
        n = urllib.request.urlopen(urllib.request.Request(FROM, headers={'User-Agent': 'BRMKBridge'}), timeout=8).read(40).decode().strip(); k = lambda t: [int(a) for a in t.split('.')]
        if k(n) > k(open(v).read().strip()): newer[0] = n
    except (OSError, ValueError): pass          # no network, or the page is private
    threading.Timer(24 * 3600, ask).start()


beat = [0]


def link(a, b, to):
    """a click between these two heights shows a picture, film or folder, or does something"""
    LINKS.append((a, b, to))


LINKS = []


def under(e): return next((to for a, b, to in LINKS if a <= e.y <= b), None)


def click(e):
    to = under(e); to() if callable(to) else show(to)


rows.bind('<Button-1>', click); rows.bind('<Motion>', lambda e: rows.configure(cursor='hand2' if under(e) else ''))


def draw():
    del LINKS[:]; L = sessions(); st, pa = os.path.exists(STOP), os.path.exists(PAUSE); at = next((x for x in L if x['state'] == 'works'), None); n = beat[0]
    if st: mood, head, sub = 'stop', 'Stopped', 'Claude does nothing until you press Continue.'
    elif pa: mood, head, sub = 'pause', 'Paused', 'The running step still ends, then Claude waits.' if at else 'Claude waits for you.'
    elif at: mood, head, sub = MOOD.get(at['what'].split(' ')[0], 'work'), words(at['what']), '%d s' % at['t']
    else: mood, head, sub = 'blink' if n % 9 == 0 else 'idle', 'Nothing to do', 'Claude is not using the ModKit right now.'
    top.delete('all'); x0, y0 = 104, 14
    for (x, y), c in pixels(mood, MUTE, swing=n % 2 if at and not st and not pa else 0).items():
        x, y = 4 + x * P, 14 + y * P + (P // 2 if at and not st and not pa and n % 2 else 0); top.create_rectangle(x, y, x + P, y + P, fill=c, width=0)
    for g, c in ((0, ORANGE), (3, SAY)):          # the bubble, with stairs for corners
        for a, b in ((0, 6), (3, 3), (6, 0)): top.create_rectangle(x0 + a + g, y0 + b + g, W - 12 - a - g, y0 + 62 - b - g, fill=c, width=0)
    top.create_rectangle(x0 - 3, y0 + 34, x0 + 3, y0 + 46, fill=ORANGE, width=0); top.create_rectangle(x0 - 6, y0 + 37, x0 - 3, y0 + 43, fill=ORANGE, width=0); top.create_rectangle(x0 - 3, y0 + 37, x0 + 6, y0 + 43, fill=SAY, width=0)
    top.create_text(x0 + 16, y0 + 21, text=cut(head, big, W - x0 - 44), fill=FG, font=big, anchor='w'); top.create_text(x0 + 16, y0 + 42, text=cut(sub, small, W - x0 - 44), fill=MUTE, font=small, anchor='w')
    rows.delete('all'); y = 4; rows.create_text(14, y + 8, text='SESSIONS' if L else 'NO SESSION HAS WORKED LATELY', fill=MUTE, font=(small.actual('family'), 8), anchor='w'); rows.create_text(W - 14, y + 8, text='%.0f GB memory free' % quiet.memory(), fill=MUTE, font=(small.actual('family'), 8), anchor='e'); y += 22
    for x in L:
        c = {'works': ORANGE, 'waits': '#d29922', 'rests': LINE}[x['state']]; rows.create_rectangle(12, y, W - 12, y + 42, fill=CARD, outline=LINE); rows.create_rectangle(12, y, 16, y + 43, fill=c, width=0)
        t = {'works': 'works · ' + ago(x['t']), 'waits': 'waits · ' + ago(x['t']), 'rests': ago(x['t']) + ' ago'}[x['state']]; rows.create_text(W - 22, y + 13, text=t, fill=c if x['state'] != 'rests' else MUTE, font=small, anchor='e')
        rows.create_text(26, y + 13, text=cut(x.get('name') or 'Claude session ' + x['who'], bold, W - 60 - small.measure(t)), fill=FG, font=bold, anchor='w'); rows.create_text(26, y + 30, text=cut(('Last: ' if x['state'] == 'rests' else 'Next: ' if x['state'] == 'waits' else '') + words(x['what']), small, W - 56), fill=MUTE, font=small, anchor='w'); link(y, y + 42, x.get('made')) if x.get('made') else None; y += 48
    R = results()
    if R: rows.create_text(14, y + 10, text='LAST TESTS', fill=MUTE, font=(small.actual('family'), 8), anchor='w'); y += 24
    for x in R:
        t = ago(time.time() - x['time']) + ' ago'; rows.create_text(26, y + 8, text='✓' if x['ok'] else '✕', fill=GREEN if x['ok'] else RED, font=bold); rows.create_text(W - 22, y + 8, text=t, fill=MUTE, font=small, anchor='e')
        rows.create_text(40, y + 8, text=cut(x['test'].replace('_', ' ') + ('' if x['ok'] else ': ' + (x['why'] or 'failed')), small, W - 80 - small.measure(t)), fill=FG, font=small, anchor='w'); link(y - 3, y + 19, x.get('show')); y += 22
    if newer[0]: rows.create_rectangle(12, y + 4, W - 12, y + 34, fill=SAY, outline=ORANGE); rows.create_text(W // 2, y + 19, text='Version %s is there. Click to install it' % newer[0], fill=ORANGE, font=bold); link(y + 4, y + 34, lambda: subprocess.Popen(['cmd', '/c', 'start', '', os.path.join(TOP, 'install.bat'), '--update'])); y += 40
    rows.configure(height=y)
    bp.configure(text='  Resume' if pa else '  Pause', image=S['play' if pa else 'pause'], bg=GREEN if pa else '#212830', fg=BACK if pa else FG, activebackground='#56d364' if pa else '#2f3742', activeforeground=BACK if pa else FG)
    bs.configure(text='  Continue' if st else '  Stop', image=S['go' if st else 'stop'], bg=GREEN if st else '#212830', fg=BACK if st else FG, activebackground='#56d364' if st else '#3a1d1d', activeforeground=BACK if st else FG)


def tick():
    beat[0] += 1; watch(sessions())
    try:
        draw()
    except OSError: pass          # a file went while it was read
    w.after(400, tick)


threading.Thread(target=ask, daemon=True).start(); tick(); w.update_idletasks(); h = ctypes.windll.user32.GetParent(w.winfo_id()); ctypes.windll.dwmapi.DwmSetWindowAttribute(h, 20, ctypes.byref(ctypes.c_int(1)), 4)          # dark title bar
w.deiconify(); w.update()
if front and ctypes.windll.user32.GetForegroundWindow() != front: ctypes.windll.user32.SetForegroundWindow(front)          # never takes the keyboard from a game
w.mainloop()
if told[0]: sh.Shell_NotifyIconW(2, ctypes.byref(note))
os._exit(0)          # not waiting for the daily question
