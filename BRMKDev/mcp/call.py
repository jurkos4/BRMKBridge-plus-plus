"""use a tool from the shell:  python call.py <tool> '<json args>'   (pictures stay in _run)"""
import json, sys
import server, assets, more, anything, ops, guard, swarm, speed  # noqa: F401
try: import real  # noqa: F401
except ImportError: pass          # only where swktool is
r = server.call(sys.argv[1], json.loads(open(sys.argv[2][1:], encoding='utf-8').read() if len(sys.argv) > 2 and sys.argv[2][0] == '@' else sys.argv[2] if len(sys.argv) > 2 else '{}'))
print(r['content'][0]['text'][:int(sys.argv[3]) if len(sys.argv) > 3 else 6000], '| pictures:', len(r['content']) - 1)
server.SESSION.close()
