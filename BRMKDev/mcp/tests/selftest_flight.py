# play: {"players": 1, "mode": "listen", "timeout": 40, "args": {}}
def test(t):
    yield t.wait(1); t.tap("W"); yield t.wait(2); t.check("fails on purpose", False)
