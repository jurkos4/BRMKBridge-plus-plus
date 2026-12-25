"""brmk-dev: one job at a time in the editor whoever asks, enough memory before anything big, and manners while the user is in another program."""
import atexit, ctypes, glob, json, os, re, subprocess, time
from ctypes import wintypes
HERE = os.path.dirname(os.path.abspath(__file__)); RUN = os.path.join(HERE, '_run'); LINE = os.path.join(RUN, 'line'); SEEN = os.path.join(RUN, 'sessions'); os.makedirs(LINE, exist_ok=True); os.makedirs(SEEN, exist_ok=True)
K, U = ctypes.WinDLL('kernel32', use_last_error=True), ctypes.windll.user32
K.CreateMutexW.restype = K.OpenProcess.restype = wintypes.HANDLE; K.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
K.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]; K.ReleaseMutex.argtypes = K.CloseHandle.argtypes = [wintypes.HANDLE]; K.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
FREE = ('help', 'panel', 'editor_status', 'build_status', 'line')          # answer at once, also while somebody else works
MINE = os.path.join(LINE, '%d.json' % os.getpid()); held = 0; mutex = None; name = ('', 0)


def alive(pid):
    h = K.OpenProcess(0x100000, False, pid)
    if not h:
        return False
    r = K.WaitForSingleObject(h, 0) == 258; K.CloseHandle(h)
    return r


def people():
    """who works and who waits, the one at work first"""
    out = []
    for f in os.listdir(LINE):
        p = os.path.join(LINE, f)
        try:
            if not alive(int(f.split('.')[0])):
                os.remove(p); continue
            out.append(json.load(open(p)))
        except (OSError, ValueError):
            pass
    return sorted(out, key=lambda x: (x['waits'], x['since']))


def title():
    """what the session is called in Claude, from its own record on this computer; only for the window (panel.py)"""
    s = os.environ.get('CLAUDE_CODE_SESSION_ID', '')
    for f in glob.glob(os.path.join(os.path.expanduser('~'), '.claude', 'projects', '*', s + '.jsonl')) if s else []:
        with open(f, 'rb') as h:
            h.seek(max(0, os.path.getsize(f) - 3 * 2 ** 20)); n = re.findall(rb'"(?:customTitle|aiTitle)":"((?:[^"\\\\]|\\\\.)*)"', h.read())
        if n: return json.loads(b'"%s"' % n[-1])
    return ''


def say(what, waits):
    global name
    if time.time() - name[1] > 60: name = (title(), time.time())          # it may be renamed
    me = {'who': os.environ.get('CLAUDE_CODE_SESSION_ID', '')[:8] or 'pid %d' % os.getpid(), 'name': name[0], 'what': what, 'waits': waits, 'since': time.time()}; json.dump(me, open(MINE, 'w'))
    if not waits:          # stays: who was here lately, with the last thing made
        try: me['made'] = json.load(open(os.path.join(SEEN, who() + '.json'))).get('made')
        except (OSError, ValueError): pass
        json.dump(me, open(os.path.join(SEEN, who() + '.json'), 'w'))


def who():
    return re.sub(r'\W', '_', os.environ.get('CLAUDE_CODE_SESSION_ID', '')[:8] or 'pid %d' % os.getpid())


def made(path):
    """the newest picture or film of this session: a click on its row in the window opens it"""
    p = os.path.join(SEEN, who() + '.json')
    try:
        d = json.load(open(p)); d['made'] = path; json.dump(d, open(p, 'w'))
    except (OSError, ValueError): pass


def result(test, ok, why, seconds, show):
    """a finished test for the window; the last 20 stay"""
    p = os.path.join(RUN, 'results.json')
    try: L = json.load(open(p))
    except (OSError, ValueError): L = []
    L.append({'test': test, 'ok': ok, 'why': why, 'seconds': seconds, 'show': show, 'time': time.time(), 'by': name[0]}); json.dump(L[-20:], open(p + '.tmp', 'w')); os.replace(p + '.tmp', p)


def needs(text):
    """something only the user can answer: the window tells them (panel.py)"""
    with open(os.path.join(RUN, 'needs.json'), 'w', encoding='utf-8') as f: json.dump({'text': text, 'by': name[0]}, f)


def take(what, wait=900):
    """our turn. A Windows mutex: it frees itself when the program that holds it ends or crashes"""
    global held, mutex
    if held:
        held += 1; return
    mutex = mutex or K.CreateMutexW(None, False, 'Local\\brmk-dev-editor')
    say(what, True); end = time.time() + wait
    while K.WaitForSingleObject(mutex, 1000) not in (0, 0x80):          # got it, or its owner died
        if os.path.exists(os.path.join(RUN, 'STOP')) or time.time() > end:
            busy = [x for x in people() if not x['waits']]; os.remove(MINE)
            raise RuntimeError('not our turn: the editor is in use by %s' % (busy or 'somebody'))
    held = 1; say(what, False)


def give():
    global held
    if held == 1:
        try:
            os.remove(MINE); os.utime(os.path.join(SEEN, who() + '.json'))          # worked until now
        except OSError:
            pass
        K.ReleaseMutex(mutex)
    held = max(0, held - 1)


@atexit.register
def leave():
    global held
    if held:
        held = 1; give()


class MEM(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('load', wintypes.DWORD)] + [(n, ctypes.c_ulonglong) for n in ('phys', 'phys_free', 'commit', 'commit_free', 'virt', 'virt_free', 'ext')]


def memory():
    m = MEM(); m.size = ctypes.sizeof(m); K.GlobalMemoryStatusEx(ctypes.byref(m))
    return round(min(m.commit_free, m.phys_free + 4 * 2 ** 30) / 2 ** 30, 1)          # Windows can swap a few GB away without everything crawling


def room(gb, what, wait=45):
    """waits for that much free memory, or says who has it. Running out has killed the editor in the middle of a build"""
    end = time.time() + wait
    while memory() < gb:
        if time.time() > end:
            top = subprocess.run(['powershell', '-NoProfile', '-Command', 'Get-Process | Sort-Object PrivateMemorySize64 -Descending | Select-Object -First 4 | ForEach-Object { "$($_.Name) $([math]::Round($_.PrivateMemorySize64/1GB)) GB" }'], capture_output=True, text=True, creationflags=0x08000000).stdout.split('\n')
            raise RuntimeError('not started: %s needs about %s GB of free memory, there are %s. Biggest: %s' % (what, gb, memory(), ', '.join(x.strip() for x in top if x.strip())))
        time.sleep(3)


def user_elsewhere(pids):
    p = wintypes.DWORD(); U.GetWindowThreadProcessId(U.GetForegroundWindow(), ctypes.byref(p))
    return p.value not in pids


def polite(pids):
    """the editor steps back for the program in front (processor only), and gets its normal place again when it is in front itself"""
    away = user_elsewhere(pids)
    for pid in pids:
        h = K.OpenProcess(0x200, False, pid)
        if h:
            K.SetPriorityClass(h, 0x4000 if away else 0x20); K.CloseHandle(h)
    return away
