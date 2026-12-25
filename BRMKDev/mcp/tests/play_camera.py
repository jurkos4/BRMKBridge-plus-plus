# play: {"players": 2, "mode": "listen", "timeout": 50, "args": {}}
def test(t):
    p = t.pawn(0); a = p.get_actor_location(); fw = p.get_actor_forward_vector(); pc = t.pc(0); mc = lambda n=0: unreal.GameplayStatics.get_player_camera_manager(t.world(n), 0)
    yield t.wait(1.5); at = a + fw * 260 + V(0, 0, 60); t.view(at=at, look=a + V(0, 0, 20)); yield from t.photo('fixed'); t.check('fixed: it is where I put it', (mc().get_camera_location() - at).length() < 5)
    t.view(orbit=p, distance=300, height=80, seconds=4); yield t.wait(1); q = mc().get_camera_location(); yield from t.photo('orbit'); yield t.wait(.5); t.check('orbit: moves, keeps its distance', (mc().get_camera_location() - q).length() > 100 and abs((mc().get_camera_location() - a).length() - 310) < 40, (mc().get_camera_location() - a).length())
    t.view(follow=p, offset=(-300, 0, 100)); yield t.wait(.3); t.put(p, a + V(0, 0, 400)); yield t.wait(.1); t.check('follow: goes with him', (mc().get_camera_location() - p.get_actor_location()).length() < 420, (mc().get_camera_location() - p.get_actor_location()).length())
    k = [[0, at.x, at.y, at.z], [1, at.x + 200, at.y, at.z + 100], [2, at.x, at.y + 300, at.z + 50]]; t.view(keys=k, look=p); yield t.wait(1); c = mc().get_camera_location(); t.check('path: at the second point after 1 s', abs(c.x - at.x - 200) < 60, c.x - at.x)
    t.view(player=1, at=at, look=a, fov=40); yield from t.photo('player2', player=1); t.check('the other player has their own', abs(mc(1).get_fov_angle() - 40) < 1 and (mc(1).get_camera_location() - at).length() < 5)
    t.view(release=True); t.view(player=1, release=True); yield t.wait(.3); t.check('given back', pc.get_view_target() == t.pawn(0), pc.get_view_target())
