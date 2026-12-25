"""ue_live.py — live Python in the OPEN Brick Rigs editor, without an MCP client.

Why: every headless ModKit run costs 1.5-2 min, and during calibration
iterations that is unacceptable. `@runreal/unreal-mcp` gives a live channel,
but MCP servers are registered only when the Claude Code client starts and are
read from the working folder's `.mcp.json` — and here that folder is a different
one. The protocol itself is simple and standard, so we speak it ourselves. This
is exactly the channel the MCP server uses as well.

Protocol (UE Python Remote Execution, unchanged since 4.19):
  1. UDP multicast 239.0.0.1:6766 — a `ping` broadcast, nodes answer `pong`.
     Listen on 0.0.0.0 with SO_REUSEADDR: the editor sits on the same port.
  2. The client opens ITS OWN TCP socket and sends the node `open_connection`
     with its own ip/port. Then THE EDITOR ITSELF connects — back to us.
  3. `command` messages go over this TCP, and `command_result` comes back.

Pitfalls, each confirmed here (setup steps: docs/INSTALL.md):
  * `RemoteExecutionMulticastBindAddress` must be `0.0.0.0`; with `127.0.0.1`
    the node is not visible at all.
  * The first call after startup often finds no node — you have to RETRY.
    That is why discovery here makes several attempts, not a single one.
  * Only what went to `unreal.log(...)` comes back, not what went to `print`.
  * The protocol has no framing for TCP messages: UE sends the JSON as is. So
    we read until the JSON parses, not "one recv and hope".

## Persistent session (2026-09-15)

Before, every call did everything from scratch: a Python subprocess, `tasklist`
twice, node discovery with up to 4×8 attempts, a new TCP connection. That is
3-6 s of overhead on EVERY MCP tool call, and during material calibration it
added up to minutes.

The server in the engine (`PythonScriptRemoteExecution.cpp`) keeps ONE command
connection until the client sends `close_connection` or until another client
sends `open_connection` from a different port — then the old one is simply
destroyed. Every command runs synchronously on the game thread, and the result
goes into the same socket before the next message is read. So the connection
can be kept open and commands sent ONE AT A TIME — which is exactly what the
`Session` class does.

Three things that are easy to get wrong in this scheme:
  * **After a disconnect, reconnect from a NEW port.** The editor does not
    notice that our end has closed (it reads the socket only when there is
    data), so it treats `open_connection` with the same port as "already
    connected" and silently ignores it.
  * **After a timeout, the connection must be dropped.** The command keeps
    running in the editor, its result arrives later — and on the old socket it
    would corrupt the reply to the NEXT command.
  * **Two editors on one machine** answer the same multicast. The node is
    picked by project name (`UE_LIVE_PROJECT` or an argument), not "first in
    sort order".

Usage:
  python ue_live.py ping
  python ue_live.py eval "unreal.SystemLibrary.get_engine_version()"
  python ue_live.py stmt "import unreal; unreal.log('hi')"
  python ue_live.py file C:/path/to/script.py
  python ue_live.py py "<arbitrary code>"  multi-line, not a single statement
  ... | python ue_live.py py -             code from stdin (handy with a heredoc)

Output — JSON on stdout: {"ok":..., "node":..., "result":..., "output":[...]}

As a module:
  import ue_live
  s = ue_live.Session(project="BrickRigs")
  res = s.py("import unreal\\nRESULT = unreal.SystemLibrary.get_engine_version()")
  res["py_result"]
"""
import atexit
import json
import os
import socket
import subprocess
import struct
import sys
import threading
import time
import uuid
from pathlib import Path

MCAST_GRP = "239.0.0.1"
MCAST_PORT = 6766
BIND_ADDR = os.environ.get("UE_LIVE_BIND", "127.0.0.1")  # 0.0.0.0 picks the top adapter (Tailscale here), which drops the multicast
PROTOCOL_VERSION = 1
PROTOCOL_MAGIC = "ue_py"

TYPE_PING = "ping"
TYPE_PONG = "pong"
TYPE_OPEN_CONNECTION = "open_connection"
TYPE_CLOSE_CONNECTION = "close_connection"
TYPE_COMMAND = "command"
TYPE_COMMAND_RESULT = "command_result"

MODE_EXEC_FILE = "ExecuteFile"
MODE_EXEC_STATEMENT = "ExecuteStatement"
MODE_EVAL_STATEMENT = "EvaluateStatement"

SOURCE = str(uuid.uuid4())

# How long to wait for a result. Ten minutes is not enough for big steps:
# `tier_stage` on a track with 500 assets takes longer, and a cutoff on timeout
# looks like a crash even though the editor keeps working. Set with the
# UE_LIVE_TIMEOUT variable (seconds).
DEFAULT_TIMEOUT = float(os.environ.get("UE_LIVE_TIMEOUT", "600"))

# The editor's process name — for waking it and for checking whether it is alive at all.
EDITOR_EXES = ("BrickRigsModKitSteam",)


def envelope(msg_type, dest=None, data=None):
    m = {"version": PROTOCOL_VERSION, "magic": PROTOCOL_MAGIC,
         "source": SOURCE, "type": msg_type}
    if dest:
        m["dest"] = dest
    if data is not None:
        m["data"] = data
    return json.dumps(m).encode("utf-8")


def open_multicast():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    except (AttributeError, OSError):
        pass                      # Windows has no SO_REUSEPORT — and does not need it
    s.bind((BIND_ADDR, MCAST_PORT))
    mreq = struct.pack("4s4s", socket.inet_aton(MCAST_GRP),
                       socket.inet_aton(BIND_ADDR))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 0)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                 socket.inet_aton(BIND_ADDR))
    s.settimeout(0.4)
    return s


def find_nodes(attempts=8, per_attempt=1.2):
    """Node discovery. Several attempts — the first one after editor startup is often empty.

    Returns {node_id: info}. With two editors there are two entries here —
    `pick_node` makes the choice, not this code.
    """
    s = open_multicast()
    nodes = {}
    try:
        for _ in range(attempts):
            s.sendto(envelope(TYPE_PING), (MCAST_GRP, MCAST_PORT))
            deadline = time.time() + per_attempt
            grace = None
            while time.time() < deadline:
                # The first pong arrives within milliseconds; after it we wait
                # only a short pause for a second editor, not the full
                # per_attempt. Measured: without this every call cost 1.29 s
                # of pure waiting.
                if grace is not None and time.time() > grace:
                    break
                try:
                    raw, _addr = s.recvfrom(65535)
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    m = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if m.get("magic") != PROTOCOL_MAGIC:
                    continue
                if m.get("type") == TYPE_PONG and m.get("source") != SOURCE:
                    nodes[m["source"]] = m.get("data", {})
                    if grace is None:
                        grace = time.time() + 0.15
            if nodes:
                break
    finally:
        s.close()
    return nodes


def pick_node(nodes, project=""):
    """Pick a node by project. Returns (node_id, info, ambiguous).

    `project` — a substring of the project name or of its root (`BrickRigs`,
    `C:/BRMK/BrickRigs`). Empty — we take the only node, and if there are
    several, the first in sort order, marked `ambiguous=True`, so that this is
    visible in the reply instead of being found out from commands going to the
    wrong editor.
    """
    if not nodes:
        return None, {}, False
    project = (project or "").strip().lower().replace("\\", "/")
    matched = {}
    if project:
        for nid, info in nodes.items():
            hay = "%s %s %s" % (info.get("project_name", ""),
                                info.get("project_root", ""),
                                info.get("engine_root", ""))
            if project in hay.lower().replace("\\", "/"):
                matched[nid] = info
    pool = matched or nodes
    nid = sorted(pool)[0]
    return nid, pool[nid], len(pool) > 1


# ------------------------------------------------------------- Windows

_PID_CACHE = {"at": 0.0, "pids": set()}


def editor_pids(max_age=20.0):
    """PIDs of the editor processes, cached: `tasklist` costs ~0.3 s."""
    if os.name != "nt":
        return set()
    now = time.time()
    if now - _PID_CACHE["at"] < max_age and _PID_CACHE["pids"]:
        return set(_PID_CACHE["pids"])
    pids = set()
    try:
        for nm in EDITOR_EXES:
            out = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq %s.exe" % nm,
                 "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=10).stdout
            for line in out.splitlines():
                parts = [p.strip('"') for p in line.split('","')]
                if len(parts) > 1 and parts[1].isdigit():
                    pids.add(int(parts[1]))
    except Exception:  # noqa: BLE001
        return set()
    _PID_CACHE["at"] = now
    _PID_CACHE["pids"] = set(pids)
    return pids


def editor_running():
    """Whether there is an editor process at all. The cache is bypassed: the
    question is asked right after the channel has failed, and a stale answer
    here is worse than none."""
    _PID_CACHE["at"] = 0.0
    return bool(editor_pids())


def _editor_windows(pids):
    import ctypes
    from ctypes import wintypes as wt
    u32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and u32.GetWindowTextLengthW(hwnd) > 0:
            found.append(hwnd)
        return True

    u32.EnumWindows(cb, 0)
    return found


class MessagePump(object):
    """Keeps the editor's message queue alive while we work with it.

    WHY THIS IS NEEDED — measured, not assumed:
      * window active            -> the channel and captures work;
      * window visible but inactive -> the editor ticks VERY rarely: a ping
        without waking got no answer in 45 s and 15 attempts;
      * window minimized         -> no frames at all, the channel is dead.

    The cause is not render throttling (`t.IdleWhenNotForeground` and
    `Slate.bAllowThrottling` are 0 in this build anyway, checked by echoing the
    cvars into the engine log), but the Windows message loop blocking while it
    waits for an event. A SYNCHRONOUS `RedrawWindow` did not help; a single
    `PostMessage(WM_NULL)` did wake the node — though only after 22 s.

    So we pump WM_NULL continuously while a call is in progress: the queue does
    not fall asleep, the editor ticks at a normal rate, and the channel and
    captures behave the same as with an active window. Focus is NOT taken —
    WM_NULL activates nothing.
    """

    def __init__(self, interval=0.05):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None
        self.hwnds = []
        self.posts = 0

    def _run(self):
        import ctypes
        u32 = ctypes.windll.user32
        WM_NULL = 0x0000
        while not self._stop.is_set():
            for hwnd in self.hwnds:
                u32.PostMessageW(hwnd, WM_NULL, 0, 0)
                self.posts += 1
            self._stop.wait(self.interval)

    def __enter__(self):
        if os.name == "nt":
            try:
                self.hwnds = _editor_windows(editor_pids())
            except Exception:  # noqa: BLE001
                self.hwnds = []
            if self.hwnds:
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        return False

    def status(self):
        return "windows=%d posts=%d" % (len(self.hwnds), self.posts)


def _disable_eco_qos(pids):
    """Turn off Efficiency mode (EcoQoS) for the editor processes.

    Windows 11 on its own moves background apps into power-saving mode and cuts
    their execution speed. For the editor, which we drive in the background,
    this means rarer frames and a capture queue that resolves more slowly (or
    never). `SetProcessInformation(ProcessPowerThrottling)` with ControlMask on
    EXECUTION_SPEED and StateMask=0 EXPLICITLY means "do not throttle this
    process".
    """
    try:
        import ctypes
        from ctypes import wintypes as wt
        k32 = ctypes.windll.kernel32

        class PPTS(ctypes.Structure):
            _fields_ = [("Version", wt.DWORD),
                        ("ControlMask", wt.DWORD),
                        ("StateMask", wt.DWORD)]

        PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
        PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
        ProcessPowerThrottling = 4
        PROCESS_SET_INFORMATION = 0x0200
        ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000

        done = 0
        for pid in pids:
            h = k32.OpenProcess(PROCESS_SET_INFORMATION, False, pid)
            if not h:
                continue
            try:
                st = PPTS(PROCESS_POWER_THROTTLING_CURRENT_VERSION,
                          PROCESS_POWER_THROTTLING_EXECUTION_SPEED, 0)
                ok = k32.SetProcessInformation(h, ProcessPowerThrottling,
                                               ctypes.byref(st),
                                               ctypes.sizeof(st))
                k32.SetPriorityClass(h, ABOVE_NORMAL_PRIORITY_CLASS)
                done += 1 if ok else 0
            finally:
                k32.CloseHandle(h)
        return "off:%d" % done
    except Exception as exc:  # noqa: BLE001
        return "err:" + str(exc)[:40]


_WAKE_CACHE = {"at": 0.0, "result": ""}


def wake_editor(force=False, max_age=30.0):
    """Restore the minimized editor window WITHOUT taking focus.

    Why this lives in the client and not in an editor script: when the window
    is minimized, Windows draws no frames, the editor does not tick — and does
    not get to CONNECT BACK over TCP. So the whole live channel dies, not just
    captures. Measured: the node is found over multicast, but `open_connection`
    gets no answer. That is why the wake-up has to come from OUTSIDE, before the
    very first command.

    `SW_SHOWNOACTIVATE` puts the window back on screen at its previous size but
    does NOT activate it — focus stays where the user had it.

    In the persistent session this is done no more often than once every
    `max_age` seconds, unless `force`: enumerating windows and processes costs
    half a second.
    """
    if os.name != "nt":
        return "not-windows"
    now = time.time()
    if not force and now - _WAKE_CACHE["at"] < max_age:
        return _WAKE_CACHE["result"]
    try:
        import ctypes
        u32 = ctypes.windll.user32

        pids = editor_pids(max_age=0.0 if force else 20.0)
        if not pids:
            _WAKE_CACHE["at"] = now
            _WAKE_CACHE["result"] = "editor-not-running"
            return "editor-not-running"

        restored = 0
        hwnds = _editor_windows(pids)
        for hwnd in hwnds:
            if u32.IsIconic(hwnd):
                u32.ShowWindow(hwnd, 4)      # SW_SHOWNOACTIVATE
                restored += 1

        # While at it, lift Windows power saving. Windows 11 moves background
        # apps into EcoQoS (Efficiency mode) and cuts their execution speed —
        # the editor then ticks less often, and the capture queue resolves
        # more slowly or not at all.
        eco = _disable_eco_qos(pids)

        if restored:
            # A minimized window draws no frames, so the editor does not tick
            # and does not get to connect back. After restoring it needs
            # SECONDS, not frames: measured, the node does not answer at once.
            time.sleep(4.0)
        result = "windows=%d restored=%d eco=%s" % (len(hwnds), restored, eco)
        _WAKE_CACHE["at"] = now
        _WAKE_CACHE["result"] = result
        return result
    except Exception as exc:  # noqa: BLE001 — waking must not break the call
        return "error:" + str(exc)[:80]


# ---------------------------------------------------------------- the `py` action
#
# `stmt` sends the engine `ExecuteStatement`, and that takes EXACTLY ONE
# statement: any multi-line code had to be either cut into separate calls or
# put into a file by hand. `ExecuteFile` has no such limit — so `py` puts the
# code into a temporary file and runs it with that.
#
# Along the way the wrapper returns what would otherwise be lost:
#   * `print` — the engine returns only what went to `unreal.log`;
#   * the error TRACEBACK — without it a call gave a bare `ok: false` without a
#     single line about the cause, and every typo cost a separate probe;
#   * the value of `RESULT`, if the script set it — as a separate field, as JSON.

RUNNER = "import sys, io, json, traceback\nimport unreal\n_SRC = %r\n_failed = False\nwith open(_SRC, 'r', encoding='utf-8') as _fh:\n    _CODE = _fh.read()\n_buf = io.StringIO()\n_o, _e = sys.stdout, sys.stderr\n_g = {'__name__': '__main__', 'unreal': unreal}\nsys.stdout = sys.stderr = _buf\ntry:\n    exec(compile(_CODE, '<ue_live.py>', 'exec'), _g)\nexcept BaseException:\n    _buf.write(traceback.format_exc())\n    _failed = True\nfinally:\n    sys.stdout, sys.stderr = _o, _e\nfor _l in _buf.getvalue().splitlines():\n    unreal.log(_l)\nif _failed:\n    unreal.log('__FAILED__')\nif 'RESULT' in _g:\n    try:\n        unreal.log('__RESULT__' + json.dumps(_g['RESULT'],\n                   ensure_ascii=False, default=str))\n    except Exception as _x:\n        unreal.log('__RESULT__' + json.dumps(\n            {'repr': repr(_g['RESULT'])[:2000], 'json_error': str(_x)}))\n"


def _jobs_dir():
    import tempfile
    d = Path(tempfile.gettempdir()) / "ue_live_jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_py_job(code):
    """Code -> two files in TEMP; returns (ABSOLUTE path to the runner, [files]).

    Absolute is not a whim: the editor resolves a relative path from ITS OWN
    folder, and `file` silently fails to find the script.
    """
    d = _jobs_dir()
    stamp = "%s_%d_%s" % (time.strftime("%H%M%S"), os.getpid(), uuid.uuid4().hex[:6])
    src = d / ("code_%s.py" % stamp)
    src.write_text(code, encoding="utf-8")
    run = d / ("run_%s.py" % stamp)
    run.write_text(RUNNER % str(src), encoding="utf-8")
    # In quotes: the engine parses an ExecuteFile command as "path arguments",
    # and a space in TEMP (the user name) would cut the path.
    return '"%s"' % str(run.resolve()), [src, run]


def cleanup_jobs(max_age=86400.0):
    """Remove jobs older than a day: the folder grows by two files per call."""
    try:
        now = time.time()
        for f in _jobs_dir().glob("*.py"):
            if now - f.stat().st_mtime > max_age:
                f.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


def split_result(res):
    """Move `__RESULT__` out of the output stream into a separate field."""
    out = res.get("output")
    if not isinstance(out, list):
        return res
    keep = []
    for line in out:
        # The engine returns log lines as DICTS {"type","output"}, not as
        # strings. The first version did str(dict) and dragged a tail with a
        # quote and a brace into the JSON — parsing failed on a perfectly
        # valid value.
        if isinstance(line, dict):
            t = str(line.get("output", ""))
        else:
            t = line if isinstance(line, str) else str(line)
        if t.strip() == "__FAILED__":
            # The script raised an exception. Before, RUNNER swallowed it, the
            # engine saw a clean run, and MCP returned ok:true with the
            # traceback buried in the output - the error looked like success.
            res["ok"] = False
            res["error"] = "exception in the script - traceback in output"
            continue
        i = t.find("__RESULT__")
        if i >= 0:
            tail = t[i + len("__RESULT__"):].strip()
            try:
                # The key is NOT `result`: that is the name of the protocol's
                # own field (the value ExecuteFile returned), and this would
                # overwrite it.
                res["py_result"] = json.loads(tail)
            except Exception as exc:  # noqa: BLE001
                res["py_result_raw"] = tail[:4000]
                res["py_result_error"] = str(exc)[:120]
        else:
            keep.append(line)
    res["output"] = keep
    return res


# ------------------------------------------------------------------ session

class ChannelError(Exception):
    """The channel did not answer: no node, the editor did not connect back, or
    the connection broke in the middle of a command."""


class Session(object):
    """A persistent connection to one editor.

    Lifecycle: `discover()` finds the node (by project), `connect()` opens our
    TCP server and calls the editor to it, `run()` sends a command and waits
    for the result. A disconnect means reconnecting from a NEW port and one
    retry.
    """

    def __init__(self, project=None, timeout=None, discover_attempts=8):
        self.project = project if project is not None else os.environ.get("UE_LIVE_PROJECT", "")
        self.timeout = DEFAULT_TIMEOUT if timeout is None else float(timeout)
        self.discover_attempts = discover_attempts
        self.connect_rounds = int(os.environ.get("UE_LIVE_CONNECT_ROUNDS", "6"))
        self.node_id = None
        self.info = {}
        self.ambiguous = False
        self.nodes_seen = 0
        self.srv = None
        self.conn = None
        self.port = 0
        self.wake = ""
        self.commands = 0
        self.reconnects = 0
        self._lock = threading.Lock()
        atexit.register(self.close)

    # --- node discovery ------------------------------------------------
    def discover(self, attempts=None):
        """Find a node. Returns True if there is something to work with."""
        self.wake = wake_editor()
        rounds, attempts = 4, attempts or self.discover_attempts
        if self.wake == "editor-not-running":
            # No editor process at all: one short round instead of 4 x 8
            # attempts. Measured: with the editor closed, a failed ue_editor
            # took 175 s. The short round still finds an editor whose exe
            # name is not in EDITOR_EXES: a live node answers in milliseconds.
            rounds, attempts = 1, 2
        nodes = {}
        for i in range(rounds):
            nodes = find_nodes(attempts=attempts)
            if nodes:
                break
            if i + 1 < rounds:
                time.sleep(1.0)
        self.nodes_seen = len(nodes)
        nid, info, ambiguous = pick_node(nodes, self.project)
        if nid is None:
            self.node_id = None
            self.info = {}
            return False
        if nid != self.node_id:
            # A different node (the editor was restarted) — the old connection is useless.
            self._drop()
        self.node_id, self.info, self.ambiguous = nid, info, ambiguous
        return True

    # --- connection ------------------------------------------------------
    def _drop(self):
        for s in (self.conn, self.srv):
            try:
                if s is not None:
                    s.close()
            except OSError:
                pass
        self.conn = None
        self.srv = None
        self.port = 0

    def connect(self):
        """Open our own TCP and call the editor to it.

        Always a NEW port: after a disconnect the editor still believes it is
        connected to the old one and ignores `open_connection` to the same port.
        """
        if self.node_id is None and not self.discover():
            raise ChannelError("no remote node found")
        self._drop()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        srv.settimeout(5.0)
        self.port = srv.getsockname()[1]
        udp = open_multicast()
        conn = None
        try:
            # Like Epic's client (remote_execution.py): open_connection is sent
            # before EVERY accept attempt. The editor processes datagrams only
            # between commands, and one that arrived during another client's
            # long command could get lost.
            for _ in range(self.connect_rounds):
                udp.sendto(envelope(TYPE_OPEN_CONNECTION, self.node_id,
                                    {"command_ip": "127.0.0.1", "command_port": self.port}),
                           (MCAST_GRP, MCAST_PORT))
                try:
                    conn, _ = srv.accept()
                    break
                except socket.timeout:
                    continue
            if conn is None:
                srv.close()
                raise ChannelError(
                    "editor did not connect back to 127.0.0.1:%d within %d s (the "
                    "editor is minimised, asleep, or busy with another client's "
                    "long command; bRemoteExecution=True and "
                    "RemoteExecutionMulticastBindAddress=0.0.0.0 must be set)"
                    % (self.port, 5 * self.connect_rounds))
        finally:
            udp.close()
        self.srv = srv
        self.conn = conn
        return True

    def close(self):
        if self.conn is None and self.srv is None:
            return
        try:
            udp = open_multicast()
            try:
                udp.sendto(envelope(TYPE_CLOSE_CONNECTION, self.node_id),
                           (MCAST_GRP, MCAST_PORT))
            finally:
                udp.close()
        except OSError:
            pass
        self._drop()

    # --- commands --------------------------------------------------------
    def _read_result(self, conn, timeout):
        conn.settimeout(timeout)
        buf = b""
        while True:
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                # The command goes on running in the editor; its result would
                # arrive on this socket later and corrupt the next reply.
                self._drop()
                return {"ok": False, "error": "timeout waiting for result (%.0f s)" % timeout,
                        "partial": buf.decode("utf-8", "replace")[:4000]}
            if not chunk:
                raise ChannelError("connection closed without result")
            buf += chunk
            try:
                m = json.loads(buf.decode("utf-8", "replace"))
            except ValueError:
                continue
            if m.get("type") != TYPE_COMMAND_RESULT:
                buf = b""
                continue
            d = m.get("data", {})
            return {"ok": bool(d.get("success")),
                    "result": d.get("result"),
                    "output": d.get("output", [])}

    def run(self, command, exec_mode, timeout=None):
        """Run a command. One automatic retry after a disconnect."""
        timeout = self.timeout if timeout is None else float(timeout)
        with self._lock:
            with MessagePump() as pump:
                last_error = None
                sent = False
                for attempt in range(2):
                    try:
                        if self.conn is None:
                            if attempt or self.node_id is None:
                                self.discover()
                            self.connect()
                            if attempt:
                                self.reconnects += 1
                        self.conn.sendall(envelope(TYPE_COMMAND, self.node_id, {
                            "command": command,
                            "unattended": True,
                            "exec_mode": exec_mode,
                        }))
                        sent = True
                        res = self._read_result(self.conn, timeout)
                        self.commands += 1
                        res["node"] = self.node_id
                        res["project"] = self.info.get("project_name") or self.info.get("project_root")
                        res["pump"] = pump.status()
                        if self.ambiguous:
                            res["ambiguous_nodes"] = self.nodes_seen
                        return res
                    except (ChannelError, OSError) as exc:
                        last_error = str(exc)
                        self._drop()
                        if attempt == 0:
                            # The classic sign of a sleeping editor: the node is
                            # visible, but there is no connection back. Wake it
                            # forcibly and try again from a new port.
                            self.wake = wake_editor(force=True)
                            time.sleep(1.0)
                running = editor_running()
                res = {"ok": False, "error": last_error or "channel failed",
                       "editor_running": running, "wake": self.wake,
                       "hint": "editor must be OPEN; retry once — the first "
                               "discovery after startup often misses"}
                if sent and not running and os.name == "nt":
                    # The command reached the editor and the editor is gone:
                    # it died running it. Before, this read "no remote node
                    # found", and the crash looked as if it came while idle.
                    res["error"] = "the editor exited while running this command"
                    res["channel_error"] = last_error
                    res["hint"] = ("the end of the editor log (ue_log) names the cause. "
                                   "'Assertion failed: Count>0' means Python code added an "
                                   "empty sequence to an unreal.Array (arr + [], arr += [], "
                                   "arr.extend([])), a UE 4.27 bug: convert first, "
                                   "list(a) + list(b)")
                return res

    def py(self, code, timeout=None):
        """Arbitrary code -> a result with `print` output, the traceback and `RESULT`."""
        job, files = write_py_job(code)
        res = None
        try:
            res = self.run(job, MODE_EXEC_FILE, timeout)
        finally:
            # The job files stay after a failure — they can be inspected;
            # after a success they only clutter TEMP.
            if isinstance(res, dict) and res.get("ok"):
                for f in files:
                    try:
                        f.unlink()
                    except OSError:
                        pass
        return split_result(res)

    def ping(self):
        """A fresh node discovery (the cache is not used): is the editor alive."""
        self.node_id = None
        ok = self.discover(attempts=4)
        return {"ok": ok, "node": self.node_id, "info": self.info,
                "nodes": self.nodes_seen, "ambiguous": self.ambiguous,
                "wake": self.wake, "editor_running": ok or editor_running()}


# -------------------------------------------------------------------- CLI

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    # stdout EXPLICITLY UTF-8: when redirected to a file or a subprocess, Python
    # writes cp1251 here, and every Ukrainian (non-ASCII) string in the JSON
    # becomes unreadable for whoever parses it (measured: UnicodeDecodeError on
    # the reader's side).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    action = sys.argv[1]
    cleanup_jobs()
    session = Session()

    if action == "ping":
        res = session.ping()
        if not res["ok"]:
            res["error"] = "no remote node found"
            res["hint"] = ("editor must be OPEN; retry once — the first "
                           "discovery after startup often misses")
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res["ok"] else 1

    if action == "eval":
        cmd, mode = sys.argv[2], MODE_EVAL_STATEMENT
    elif action == "stmt":
        cmd, mode = sys.argv[2], MODE_EXEC_STATEMENT
    elif action == "file":
        cmd, mode = '"%s"' % str(Path(sys.argv[2]).resolve()), MODE_EXEC_FILE
    elif action == "py":
        raw = sys.argv[2] if len(sys.argv) > 2 else "-"
        if raw == "-":
            # stdin EXPLICITLY as UTF-8. The process's default encoding here is
            # cp1251 (ANSI) because stdin is redirected; non-ASCII turns into
            # surrogates, and the very next write of the code to a file fails
            # with "'utf-8' codec can't encode character '\udc98'". By hand it
            # works, in automation it does not, because there it is always a
            # pipe.
            try:
                raw = sys.stdin.buffer.read().decode("utf-8")
            except AttributeError:  # stdin is already text and has no .buffer
                raw = sys.stdin.read()
        else:
            raw = raw.replace("\\n", "\n")
        res = session.py(raw)
        res["wake"] = session.wake
        session.close()
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res.get("ok") else 1
    else:
        print(json.dumps({"ok": False, "error": "unknown action " + action}))
        return 2

    res = session.run(cmd, mode)
    res["wake"] = session.wake
    session.close()
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
