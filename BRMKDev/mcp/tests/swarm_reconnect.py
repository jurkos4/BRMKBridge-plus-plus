# play: {"players": 2, "mode": "listen", "timeout": 60, "args": {}}
# the joined player's connection goes and comes back: what is he then, second by second?
def test(t):
    yield t.wait(2); P = lambda o: o.get_name() if o else None; unreal.SystemLibrary.execute_console_command(t.world(1), 'reconnect', t.pc(1))
    for k in range(22):
        yield t.wait(1)
        try: pc = t.pc(1); c = pc.get_player_character() if isinstance(pc, unreal.BrickPlayerController) else None; t.note(k, P(pc), 'pawn', P(pc.get_controlled_pawn()), 'char', P(c), c.is_alive() if c else '', 'can', pc.can_restart_on_spot() if c is None and hasattr(pc, 'can_restart_on_spot') else '')
        except Exception as e: t.note(k, str(e)[:120])
        if k == 12: t.shot('back', 1)
        t.note([(P(q), P(q.get_controlled_pawn())) for q in t.all(t.server, unreal.PlayerController)]) if k % 5 == 0 else None
