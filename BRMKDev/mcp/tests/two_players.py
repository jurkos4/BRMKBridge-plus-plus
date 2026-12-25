# play: {"players": 2, "mode": "listen", "timeout": 40, "args": {}}
# brmk-dev checks itself: keys reach one player only, the server agrees, a multicast arrives, lag delays only the server's copy
def test(t):
    import time
    own = '/Game/BRMKDevTest/BP_DevTest'; own = own if unreal.EditorAssetLibrary.does_asset_exist(own) else None          # counts by a multicast; only where these tools are made
    act = own and t.spawn(own + '.BP_DevTest_C', t.pawn(0).get_actor_location())
    # spawn points are random and one of them faces a wall: both into the open, looking away from each other
    o = t.open_ground()
    for p in (0, 1): t.put(t.on_server(t.pawn(p)), V(o.x, o.y + 400 * p, o.z + 90)); t.pc(p).set_control_rotation(R(roll=0, pitch=0, yaw=180 * p))
    yield t.wait(1.2); a = [t.pawn(p).get_actor_location() for p in (0, 1)]
    t.key('W', 1); yield t.wait(1.5); t.key('W', 1, False); yield t.wait(.6)
    d = [(t.pawn(p).get_actor_location() - a[p]).length() for p in (0, 1)]
    t.check('only player 1 walked', d[0] < 20 and d[1] > 100, *d)
    s = t.on_server(t.pawn(1)); t.check('server agrees where', (s.get_actor_location() - t.pawn(1).get_actor_location()).length() < 30)
    it = t.spawn('/Game/BrickRigs/Items/FireExtinguisher/BP_FireExtinguisher.BP_FireExtinguisher_C', o + V(200, 200, 60)); yield t.until(lambda: t.twin(it, t.world(1)), 5)
    t.check('the client sees what the server put down', bool(t.twin(it, t.world(1))))
    if act:
        yield t.until(lambda: act.get_editor_property('Count') == 1, 9); yield t.wait(.4)
        tw = t.twin(act, t.world(1)); t.check('multicast reached the client', tw and tw.get_editor_property('Count') == 1)
    late = []
    for ms in (0, 200):
        t.net(ms); yield t.wait(1); q0, st = s.get_actor_location(), time.time(); t.key('S', 1)
        yield t.until(lambda: (s.get_actor_location() - q0).length() > 5, 4); late.append(time.time() - st); t.key('S', 1, False); yield t.wait(.8)
    t.net(); t.check('200 ms lag is felt', late[1] - late[0] > .12, *late)
    t.shot('host', 0); t.shot('client', 1); yield t.wait(.3)
