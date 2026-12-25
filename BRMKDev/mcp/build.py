"""started by build_mod: cook, pack, install when the game is closed. Cook "-" = only install the pak as it is"""
import json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server; sys.modules.setdefault('server', server)
import assets as A
script, cook, pak, install = sys.argv[1:5]; out = os.path.join(A.RUN, 'build.json'); R = {'state': 'running', 'since': time.time()}
PAK = os.path.join(server.CFG['paks'], pak)


def put(**k):
    R.update(k); open(out + '.tmp', 'w').write(json.dumps(R)); os.replace(out + '.tmp', out)


def end(why):
    put(state='failed', error=why); raise SystemExit(1)


if cook != '-':
    put(step='cook', cache_saved=A.same_ini())
    c = subprocess.run([r'C:\Program Files\Git\bin\bash.exe', cook], capture_output=True, text=True, errors='replace', creationflags=A.NOWIN); put(cook=c.stdout[-1200:])
    if 'exit 0' not in c.stdout:
        end('the cook failed')
    old = open(PAK, 'rb').read() if os.path.exists(PAK) else None
    if old:
        shutil.copy2(PAK, PAK[:-4] + time.strftime('_before_%Y%m%d_%H%M%S.pak'))
    put(step='pack'); p = subprocess.run([sys.executable, script, '--pack'], cwd=A.TOOLS_DIR, capture_output=True, text=True, errors='replace', creationflags=A.NOWIN)
    put(pack=(p.stdout + p.stderr)[-500:])
    if p.returncode or not os.path.exists(PAK) or os.path.getmtime(PAK) < R['since']:
        end('packing failed')
put(bytes=os.path.getsize(PAK))
if install == '1':
    put(step='waiting for the game to be closed')
    while A.running('BrickRigsSteam-Win64-Shipping.exe'):
        time.sleep(4); os.utime(out)
    to = os.path.join(A.GAME, 'Content', 'Paks', pak); shutil.copy2(PAK, to)
    if open(to, 'rb').read() != open(PAK, 'rb').read():
        end('the copy in the game differs')
    put(installed=to)
put(state='done', step=None)
