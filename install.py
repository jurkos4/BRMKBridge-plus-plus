"""BRMKBridge++ installer. Double-click install.bat, or:  python install.py [--kit FOLDER] [--undo] [--no-claude]
Copies the two ready-made editor plugins into the Brick Rigs ModKit, lets the editor listen to this computer (and only this one), writes where things
are to BRMKDev/mcp/config.json and registers the tools with Claude Code. Every file it changes is kept beside it as *.before_bridgepp; --undo puts them back."""
import argparse, glob, json, os, re, shutil, string, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); MCP = os.path.join(HERE, 'BRMKDev', 'mcp'); SERVER = os.path.join(MCP, 'server.py'); OLD = '.before_bridgepp'
SECTION = '[/Script/PythonScriptPlugin.PythonScriptPluginSettings]'
WANT = {'bRemoteExecution': 'True', 'RemoteExecutionMulticastGroupEndpoint': '239.0.0.1:6766', 'RemoteExecutionMulticastBindAddress': '127.0.0.1', 'RemoteExecutionMulticastTtl': '0'}
good = lambda d: bool(d) and os.path.exists(os.path.join(d, 'BrickRigs', 'BrickRigs.uproject'))


def stop(why):
    print('\nNOT INSTALLED: ' + why); sys.exit(1)


def find_kit(given):
    if given:
        for d in (given, os.path.dirname(os.path.abspath(given))):          # the folder itself, or its BrickRigs folder
            if good(d):
                return os.path.abspath(d)
        stop('there is no BrickRigs\\BrickRigs.uproject in ' + given)
    found = []
    for d in string.ascii_uppercase:
        for deep in ('*', '*\\*', '*\\*\\*'):
            found += [os.path.dirname(os.path.dirname(p)) for p in glob.glob('%s:\\%s\\BrickRigs\\BrickRigs.uproject' % (d, deep))] if os.path.isdir(d + ':\\') else []
    found = sorted(set(found))
    if len(found) == 1:
        return found[0]
    for i, f in enumerate(found):
        print('  %d  %s' % (i + 1, f))
    if found:
        n = input('Several ModKits found. Which one (number)? ').strip()
        return found[int(n) - 1] if n.isdigit() and 0 < int(n) <= len(found) else stop('no such number')
    print('Show me the ModKit folder (the one with Launch.bat in it) ...')
    import tkinter as tk; from tkinter import filedialog
    w = tk.Tk(); w.withdraw(); w.attributes('-topmost', True); d = filedialog.askdirectory(title='The Brick Rigs ModKit folder'); w.destroy()
    return os.path.normpath(d) if good(d) else stop('no ModKit was chosen')


def keep(p):
    if not os.path.exists(p + OLD):
        shutil.copy2(p, p + OLD)


def ini(text):
    """the settings the editor needs, everything else as it was"""
    nl = '\r\n' if '\r\n' in text else '\n'; L = text.split(nl); left = dict(WANT)
    if SECTION not in L:
        return text.rstrip() + nl * 2 + nl.join([SECTION] + ['%s=%s' % x for x in WANT.items()]) + nl
    i = L.index(SECTION) + 1; j = i
    while j < len(L) and not L[j].startswith('['):
        k = L[j].split('=')[0].strip()
        if k in left:
            L[j] = '%s=%s' % (k, left.pop(k))
        j += 1
    L[i:i] = ['%s=%s' % x for x in left.items()]
    return nl.join(L)


def write(p, new):
    old = open(p, encoding='utf-8-sig', newline='').read()
    if new(old) != old:
        keep(p); open(p, 'w', encoding='utf-8', newline='').write(new(old)); print('  changed ' + p)


def enable(text):
    """both plugins and the editor's Python on, without reformatting the file"""
    have = {x['Name'] for x in json.loads(text).get('Plugins', []) if x.get('Enabled')}; out = text
    for n in ('PythonScriptPlugin', 'EditorScriptingUtilities', 'BRMKBridge', 'BRMKDev'):
        if n in have:
            continue
        if re.search(r'"Name"\s*:\s*"%s"' % n, out):
            out = re.sub(r'("Name"\s*:\s*"%s"\s*,\s*"Enabled"\s*:\s*)false' % n, r'\1true', out)
        elif re.search(r'"Plugins"\s*:\s*\[', out):
            empty = not json.loads(out)['Plugins']; out = re.sub(r'("Plugins"\s*:\s*\[)', r'\1\n\t\t{ "Name": "%s", "Enabled": true }%s' % (n, '' if empty else ','), out, count=1)
        else:
            out = re.sub(r'\}\s*$', ',\n\t"Plugins": [ { "Name": "%s", "Enabled": true } ]\n}\n' % n, out.rstrip())
    json.loads(out)
    return out


def version(folder, name):
    try:
        return json.load(open(os.path.join(folder, name + '.uplugin'), encoding='utf-8-sig')).get('Version', 0)
    except (OSError, ValueError):
        return -1


def mark(kit):
    return os.path.join(kit, 'BrickRigs', 'Saved', 'bridgepp_backup', 'installed')


def plugin(name, src, kit):
    to = os.path.join(kit, 'BrickRigs', 'Plugins', name); have = version(to, name)
    if have > version(src, name):
        print('  %s: a newer one is already there, left as it is' % name); return
    if have >= 0 and not os.path.exists(mark(kit)):          # what is there now is theirs, not from an earlier run of this
        shutil.copytree(to, os.path.join(kit, 'BrickRigs', 'Saved', 'bridgepp_backup', name), dirs_exist_ok=True)          # not in Plugins: the editor would find it twice
    os.makedirs(os.path.join(to, 'Binaries', 'Win64'), exist_ok=True); shutil.copy2(os.path.join(src, name + '.uplugin'), to)
    for f in glob.glob(os.path.join(src, 'Binaries', 'Win64', '*')):
        shutil.copy2(f, os.path.join(to, 'Binaries', 'Win64'))
    print('  plugin %s' % name)


def claude(*a):
    exe = shutil.which('claude')
    return exe and subprocess.run([exe, 'mcp', *a], capture_output=True, text=True)


def main():
    a = argparse.ArgumentParser(); a.add_argument('--kit', default=''); a.add_argument('--undo', action='store_true'); a.add_argument('--no-claude', action='store_true'); a = a.parse_args()
    if sys.version_info < (3, 10):
        stop('Python 3.10 or newer is needed, this is ' + sys.version.split()[0])
    kit = find_kit(a.kit); print('ModKit: ' + kit); B = os.path.join(kit, 'BrickRigs')
    if 'BrickRigsModKitSteam.exe' in subprocess.run(['tasklist'], capture_output=True, text=True).stdout and not a.kit:
        stop('the ModKit editor is open. Close it and run this again.')
    files = [os.path.join(B, 'Config', 'DefaultEngine.ini'), os.path.join(B, 'BrickRigs.uproject')]
    if a.undo:
        if not os.path.exists(mark(kit)):
            stop('BRMKBridge++ was not installed here, so there is nothing to undo')
        for f in files:
            if os.path.exists(f + OLD):
                os.replace(f + OLD, f); print('  put back ' + f)
        for n in ('BRMKDev', 'BRMKBridge'):
            d = os.path.join(B, 'Plugins', n); old = os.path.join(B, 'Saved', 'bridgepp_backup', n)
            if os.path.isdir(old):
                shutil.rmtree(d, True); shutil.move(old, d); print('  put back the plugin %s that was there before' % n)
            elif os.path.isdir(d):
                shutil.rmtree(d); print('  removed the plugin ' + n)
        shutil.rmtree(os.path.dirname(mark(kit)))
        if not a.no_claude:
            claude('remove', '-s', 'user', 'brmk-dev')
        print('\nEverything is as it was.'); return
    plugin('BRMKBridge', HERE, kit); plugin('BRMKDev', os.path.join(HERE, 'BRMKDev'), kit)
    os.makedirs(os.path.dirname(mark(kit)), exist_ok=True); open(mark(kit), 'w').close(); write(files[0], ini); write(files[1], enable)
    c = os.path.join(MCP, 'config.json'); cfg = json.load(open(c if os.path.exists(c) else os.path.join(MCP, 'config.example.json'), encoding='utf-8')); cfg['kit'] = kit; json.dump(cfg, open(c, 'w', encoding='utf-8'), indent=2); print('  ' + c)
    r = None if a.no_claude else claude('get', 'brmk-dev')
    if r and r.returncode == 0:
        claude('remove', '-s', 'user', 'brmk-dev')
    r = None if a.no_claude else claude('add', '-s', 'user', 'brmk-dev', '--', sys.executable, SERVER)
    if r and r.returncode == 0:
        print('  registered with Claude Code')
    else:
        print('\nFor another AI program, put this into its MCP settings:\n' + json.dumps({'mcpServers': {'brmk-dev': {'command': sys.executable, 'args': [SERVER]}}}, indent=2))
    print('\nDONE. Keep this folder where it is: the tools run from here.\nNow start the ModKit, open a new Claude session and say: "Check the ModKit editor with brmk-dev".\nTo take it all out again: install.bat --undo')


if __name__ == '__main__':
    main()
