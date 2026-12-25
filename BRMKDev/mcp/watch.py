"""background half of live_link: imports a linked .blend again after each save. Ends by itself when nothing is linked or the editor is gone"""
import json, os, sys, time
import server as S
sys.modules['server'] = S
import assets, ops

last = {}
gone = 0
while gone < 60:
    w = ops.load_json(ops.WATCH, {'links': {}})
    if not w['links'] or w.get('pid') not in (0, os.getpid()):
        break
    gone = 0 if S.ue_live.editor_running() else gone + 1
    for p, c in w['links'].items():
        try:
            m = os.path.getmtime(p)
            if gone or last.get(p) == m or time.time() - m < .7:          # still being written
                continue
            if S.ed('RESULT = bool(E.worlds())', 30):
                continue
            t = time.time(); r = assets.import_file(p, c['folder'], c['name'], c['objects'], True, False, c['scale']); last[p] = m
            r = {'ok': r.get('ok'), 'at': time.strftime('%H:%M:%S'), 'took_s': round(time.time() - t, 1), 'error': r.get('error'), 'imported': r.get('imported')}
        except Exception as e:
            last[p] = os.path.getmtime(p) if os.path.exists(p) else 0
            r = {'ok': False, 'at': time.strftime('%H:%M:%S'), 'error': str(e)[-400:]}
        l = ops.load_json(os.path.join(S.RUN, 'watch_last.json'), {}); l[p] = r; ops.save_json(os.path.join(S.RUN, 'watch_last.json'), l)
    time.sleep(1)
