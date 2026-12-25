"""Editor side of brmk-dev (runs in the editor's Python 3.7). A test is a generator: def test(t): ... yield t.wait(1) ... t.check(name, ok)
Players are numbered 0.. in the order the play windows were made; with a dedicated server t.server is a world without a player."""
import json, math, os, time, traceback
import unreal
D = getattr(unreal, 'BRMKDev', None)          # None until the plugin is installed and the editor restarted
ELL, GS, SL = unreal.EditorLevelLibrary, unreal.GameplayStatics, unreal.SystemLibrary
V, R = unreal.Vector, unreal.Rotator
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '_run'); STOP = os.path.join(HERE, '_run', 'STOP')
if not os.path.isdir(OUT):
    os.makedirs(OUT)


def worlds():
    return [w for w in (ELL.get_pie_worlds(True) or [])]


def pc_of(w):
    """the player whose window this world is"""
    for pc in GS.get_all_actors_of_class(w, unreal.PlayerController):
        if pc.is_local_player_controller():
            return pc
    return None


ORDER = []          # test_sides: who counts as player 0


def players():
    ps = [(w, pc_of(w)) for w in worlds() if pc_of(w)]
    return [ps[i] for i in ORDER] if ORDER and len(ps) == len(ORDER) else ps


def server():
    for w in worlds():
        if SL.is_server(w):
            return w
    return None


def info():
    out = []
    for w in worlds():
        pc = pc_of(w); p = pc.get_controlled_pawn() if pc else None
        out.append({'world': w.get_path_name(), 'server': SL.is_server(w), 'dedicated': SL.is_dedicated_server(w), 'player': [x[0] for x in players()].index(w) if pc else None,
                    'pawn': p.get_name() if p else None, 'pawn_class': p.get_class().get_name() if p else None,
                    'at': [round(c, 1) for c in p.get_actor_location().to_tuple()] if p else None, 'time': round(GS.get_time_seconds(w), 2),
                    'characters': len(GS.get_all_actors_of_class(w, unreal.BrickCharacter)), 'vehicles': len(GS.get_all_actors_of_class(w, unreal.BrickVehicle))})
    return out


SPEED = {'x': 1.0, 'h': None}


def speed(x):
    """1 = normal, 0.0001 = standing still. The game sets its own speed every frame, so this is repeated every frame until it is 1 again or the session ends"""
    def tick(dt):
        ws = worlds()
        if SPEED['x'] == 1.0 or not ws:
            unreal.unregister_slate_post_tick_callback(SPEED['h']); SPEED.update(x=1.0, h=None)
        for w in ws:
            GS.set_global_time_dilation(w, SPEED['x'])
    SPEED['x'] = float(x)
    if SPEED['h'] is None and x != 1.0:
        SPEED['h'] = unreal.register_slate_post_tick_callback(tick)


def pause(on):
    speed(0.0001 if on else 1.0)


def after_frames(n, fn):
    c = {'n': n}

    def tick(dt):
        c['n'] -= 1
        if c['n'] < 0:
            unreal.unregister_slate_post_tick_callback(c['h']); fn()
    c['h'] = unreal.register_slate_post_tick_callback(tick)


def simple(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (V, R, unreal.Vector2D, unreal.LinearColor)):
        return [round(c, 3) for c in v.to_tuple()]
    if isinstance(v, (list, tuple, unreal.Array)):
        return [simple(x) for x in list(v)[:60]]
    if isinstance(v, unreal.Object):
        return v.get_name()
    return str(v)


def trace(w, a, b, skip=()):
    h = SL.line_trace_single(w, a, b, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, list(skip), unreal.DrawDebugTrace.NONE, True)
    return V(*h.to_tuple()[4].to_tuple()) if h is not None else None


def open_ground(w, p):
    """a flat place with nothing in the way"""
    for r in range(1500, 15000, 1500):
        for k in range(12):
            q = p + V(r * math.cos(k * .5236), r * math.sin(k * .5236), 0); h = trace(w, q + V(0, 0, 3000), q + V(0, 0, -3000))
            if h and all(trace(w, h + V(0, 0, 90 + z), h + V(1000 * math.cos(i * .7854), 1000 * math.sin(i * .7854), 90 + z)) is None for i in range(8) for z in (0, 150)) and trace(w, h + V(0, 0, 90), h + V(0, 0, 2000)) is None:
                return h
    return p


class T(object):
    """what a test can use"""
    unreal, V, R = unreal, V, R

    def __init__(self, name):
        self.rec = None; self.name, self.log, self.checks, self.held, self.jobs, self.t0 = name, [], [], set(), [], time.time()

    def did(self, what, player):
        if self.rec:
            self.rec.keys.append([round(time.time() - self.t0, 2), player, what]); self.rec.turned = time.time()

    def late(self, timeout=30):
        """n = yield from t.late(): one more player joins now, in the middle of the test; their number"""
        n = len(players()); ORDER.append(n) if ORDER else None; D.play_late_join(); yield self.until(lambda: len(players()) > n and players()[n][1].get_controlled_pawn(), timeout); yield self.wait(1)
        return n

    # ---- results
    def note(self, *a):
        self.log.append([round(time.time() - self.t0, 2)] + [simple(x) for x in a])

    def check(self, what, ok, *more):
        self.checks.append({'check': what, 'ok': bool(ok), 'info': [simple(x) for x in more]})
        return bool(ok)

    # ---- waiting: yield these
    def wait(self, seconds):
        return ('time', time.time() + seconds, None)

    def until(self, fn, timeout=10.0):
        """goes on once fn() is true; a timeout is noted, the test goes on"""
        return ('until', time.time() + timeout, fn)

    # ---- worlds
    def world(self, player=0):
        return players()[player][0]

    @property
    def server(self):
        return server()

    def pc(self, player=0):
        return players()[player][1]

    def pawn(self, player=0):
        return self.pc(player).get_controlled_pawn()

    def all(self, world, cls):
        return list(GS.get_all_actors_of_class(world, self.cls(cls)))

    def cls(self, c):
        return unreal.load_class(None, c) if isinstance(c, str) else c

    def twin(self, actor, world):
        """the same replicated actor in another player's world. By name works only for level actors; spawned ones by class and place"""
        best, bd = None, 300.0
        for a in GS.get_all_actors_of_class(world, actor.get_class()):
            d = (a.get_actor_location() - actor.get_actor_location()).length()
            if d < bd:
                best, bd = a, d
        return best

    # ---- acting as a player
    def key(self, key, player=0, down=True):
        w = self.world(player); ok = D.key(w, key, 0 if down else 1, 1.0 if down else 0.0); self.did('%s %s' % (key, 'down' if down else 'up'), player)
        (self.held.add if down else self.held.discard)((player, key))
        return ok

    def tap(self, key, player=0, seconds=0.12):
        """press now, released by itself after that time"""
        self.key(key, player); self.jobs.append([time.time() + seconds, lambda: self.key(key, player, False)])

    def mouse(self, dx, dy, player=0):
        w = self.world(player); self.did('mouse', player); D.axis(w, 'MouseX', dx, 0.016); D.axis(w, 'MouseY', dy, 0.016)

    def look_at(self, point, player=0):
        """turn the player's view onto a point or an actor"""
        self.did('look', player); pc = self.pc(player); eye = pc.get_controlled_pawn().get_actor_eyes_view_point()[0] if pc.get_controlled_pawn() else pc.get_actor_location()
        if isinstance(point, unreal.Actor):
            point = point.get_actor_location()
        d = point - eye
        pc.set_control_rotation(R(roll=0, pitch=math.degrees(math.atan2(d.z, math.hypot(d.x, d.y))), yaw=math.degrees(math.atan2(d.y, d.x))))

    def open_ground(self, near=None):
        """a flat place with nothing in the way; spawn points are random, some face a wall"""
        return open_ground(self.server, near or self.on_server(self.pawn(0)).get_actor_location())

    def put(self, actor, at, yaw=None):
        """server side teleport"""
        return actor.set_actor_location_and_rotation(at, R(roll=0, pitch=0, yaw=yaw) if yaw is not None else actor.get_actor_rotation(), False, True)

    def call(self, obj, fn, **args):
        """calls a function of the running game the way the game itself does (C++ names): called straight from Python every RPC would stay local, and a joined player's "ask the server" would call itself until the editor dies"""
        def txt(v): return v.get_path_name() if isinstance(v, unreal.Object) else str(v)          # a struct must be given as text: '(A=1,B=(X=2))'
        r = json.loads(D.invoke(obj, fn, json.dumps({k: txt(v) for k, v in args.items()}), self.server))
        if r.get('ok') is False or r.get('error'): raise RuntimeError('%s: %s' % (fn, r.get('error')))
        v = r.get('value'); return {'True': True, 'true': True, 'False': False, 'false': False}.get(v, v)

    def give(self, item_class, player=0, count=1, hold=True):
        """item into the player's hands, done on the server"""
        me = self.pawn(player); srv = self.on_server(me); c = self.cls(item_class)
        inv = srv.get_component_by_class(unreal.InventoryComponent); inv.spawn_items(c, count)
        items = [i for i in GS.get_all_actors_of_class(self.server, c) if i.get_owner() == srv]
        if hold and items:
            srv.equip_item(items[-1], True)
        return items

    def on_server(self, pawn):
        """the server's copy of a player's pawn (matched by the player state's id)"""
        ps = pawn.get_editor_property('player_state')
        for p in GS.get_all_actors_of_class(self.server, pawn.get_class()):
            q = p.get_editor_property('player_state')
            if p == pawn or (ps and q and q.get_editor_property('player_id') == ps.get_editor_property('player_id')):
                return p
        return None

    def spawn(self, cls, at, yaw=0.0, world=None):
        """any actor, on the server unless another world is given"""
        xf = unreal.Transform(at, R(roll=0, pitch=0, yaw=yaw), V(1, 1, 1))
        return D.spawn_in(world or self.server, self.cls(cls), xf)

    def speed(self, x):
        speed(x)

    # ---- vehicles (a saved vehicle's folder name in the kit's Saved/Vehicles)
    def vehicle(self, saved, at, yaw=0.0, pinned=False):
        v = self.spawn('/Game/BrickRigs/Vehicles/BP_BrickVehicle.BP_BrickVehicle_C', at, yaw)
        f = unreal.UGCFileInfo()
        for k, x in (('file_type', unreal.UGCFileType.SAVED), ('ugc_type', unreal.UGCType.VEHICLE), ('local_item_id', str(saved))):
            f.set_editor_property(k, x)
        v.set_pin_mode(unreal.VehiclePinMode.ROOT_BRICK if pinned else unreal.VehiclePinMode.NONE); v.construct_vehicle(f, None, None, False)
        return v

    def bodies(self, vehicle):
        return [c for c in vehicle.get_components_by_class(unreal.PrimitiveComponent) if c.is_simulating_physics()]

    def push(self, vehicle, velocity, spin=None):
        for c in self.bodies(vehicle):
            c.set_physics_linear_velocity(velocity)
            if spin is not None:
                c.set_physics_angular_velocity_in_degrees(spin)

    # ---- connection, pictures
    def net(self, lag=0, jitter=0, loss=0, dup=0, player=None):
        ws = worlds() if player is None else [self.world(player)]
        return [D.net_conditions(w, lag, jitter, loss, dup) for w in ws]

    def shot(self, name, player=0, ui=True):
        p = os.path.join(OUT, '%s_%s.png' % (self.name, name)); ok = D.save_view(self.world(player), p, ui); self.note('shot', p if ok else 'FAILED'); return p

    def view(self, player=0, **k):
        """move this player's camera (see cam); view(release=True) gives it back"""
        return cam(player, **k)

    def photo(self, name, player=0, size=(1280, 720), settle=.5):
        """yield from t.photo('name'): what the player's camera sees, exactly as the game draws it"""
        p = os.path.join(OUT, '%s_%s.png' % (self.name, name)); yield self.wait(settle); high_shot(player, p, size); yield self.until(lambda: os.path.exists(p) and os.path.getsize(p) > 1000, 5); yield self.wait(.1); self.note('camera', p if os.path.exists(p) else 'FAILED')

    def film(self, name, seconds, player=0, fps=20, each=None, ui=False):
        """yield from t.film('name', 5): frames of the player's window with their game times in _run/<test>_<name>/list.txt; each(t) is called before every frame"""
        import shutil
        d = os.path.join(OUT, '%s_%s' % (self.name, name)); shutil.rmtree(d, True); os.makedirs(d); w = self.world(player); t0 = last = GS.get_time_seconds(w); n = 0; L = []
        while last - t0 < seconds:
            if each and each(last - t0) is False:
                break
            D.save_view(w, os.path.join(d, '%04d.png' % n), ui); L.append(last - t0); n += 1; nxt = t0 + n / fps; yield self.until(lambda: GS.get_time_seconds(w) >= nxt, 5); last = GS.get_time_seconds(w)
        with open(os.path.join(d, 'list.txt'), 'w') as f:
            for i, q in enumerate(L):
                f.write("file '%04d.png'\nduration %.4f\n" % (i, (L[i + 1] if i + 1 < len(L) else q + 1 / fps) - q))
        self.note('film', d, len(L))

    def camera(self, name, at, look, world=None, fov=70.0, size=(1280, 720)):
        p = os.path.join(OUT, '%s_%s.png' % (self.name, name)); ok = camera(world or (players()[0][0] if players() else None), at, look, p, fov, size); self.note('camera', p if ok else 'FAILED'); return p


def camera(world, at, look, path, fov=70.0, size=(1280, 720)):
    """picture from anywhere, needs no window"""
    d = look - at; rot = R(roll=0, pitch=math.degrees(math.atan2(d.z, math.hypot(d.x, d.y))), yaw=math.degrees(math.atan2(d.y, d.x)))
    world = world or ELL.get_editor_world()
    rt = unreal.RenderingLibrary.create_render_target2d(world, size[0], size[1], unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
    xf = unreal.Transform(at, rot, V(1, 1, 1)); a = D.spawn_in(world, unreal.SceneCapture2D, xf)
    c = a.get_component_by_class(unreal.SceneCaptureComponent2D)
    for k, x in (('texture_target', rt), ('fov_angle', fov), ('capture_source', unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR), ('capture_every_frame', False), ('capture_on_movement', False)):
        c.set_editor_property(k, x)
    for _ in range(4):          # exposure and streaming settle
        c.capture_scene()
    ok = D.save_render_target(rt, path); a.destroy_actor()
    return ok


# ---- a free camera in the running play session, seen through a player's own window: true colours, exposure and effects of the game (a scene capture shows blacks crushed)
CAMS = unreal.__dict__.setdefault('_brmk_cams', {})          # player -> its camera; kept outside this module, which is reloaded when it changes


def angles(d):
    return R(roll=0, pitch=math.degrees(math.atan2(d.z, math.hypot(d.x, d.y))), yaw=math.degrees(math.atan2(d.y, d.x)))


def actor_in(w, a):
    """an actor given itself, by its name, or a vehicle by the name it was saved under"""
    if not isinstance(a, str):
        return a
    al = GS.get_all_actors_of_class(w, unreal.Actor); hit = [x for x in al if x.get_name() == a] or [x for x in al if isinstance(x, unreal.BrickVehicle) and a.lower() in str(x.get_vehicle_display_name()).lower()] or [x for x in al if a.lower() in x.get_name().lower()]
    assert hit, 'nothing in this world is called ' + a
    return hit[0]


def spline(keys, t):
    """keys [[seconds, x, y, z(, pitch, yaw, roll)], ...]: smooth through all of them (Catmull-Rom), angles the short way round"""
    i = max(0, min(len(keys) - 2, sum(1 for k in keys if k[0] <= t) - 1)); a, b = keys[i], keys[i + 1]; o, e = keys[max(0, i - 1)], keys[min(len(keys) - 1, i + 2)]
    u = max(0.0, min(1.0, (t - a[0]) / max(1e-4, b[0] - a[0]))); out = []
    for n in range(1, min(len(a), len(b))):
        p0, p1, p2, p3 = [k[n] if len(k) > n else a[n] for k in (o, a, b, e)]
        if n > 3:
            p0, p2 = p1 + (p0 - p1 + 180) % 360 - 180, p1 + (p2 - p1 + 180) % 360 - 180; p3 = p2 + (p3 - p2 + 180) % 360 - 180
        out.append(.5 * (2 * p1 + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (3 * p1 - p0 - 3 * p2 + p3) * u ** 3))
    return out


def cam(player=0, at=None, rot=None, look=None, follow=None, offset=None, orbit=None, distance=600.0, height=200.0, seconds=12.0, keys=None, loop=False, fov=70.0, release=False):
    """at + rot or look (point or actor) | follow an actor (offset turns with it) | orbit an actor or point | keys. Returns the camera actor"""
    old = CAMS.pop(player, None)
    if release or not players():
        if old:
            pc = pc_of(old['w']) if old['w'] in worlds() else None
            if pc and pc.get_controlled_pawn():
                pc.set_view_target_with_blend(pc.get_controlled_pawn(), 0.0)
            if pc and old['a']:
                old['a'].destroy_actor()
        return None
    w, pc = players()[player]; vec = lambda q: q if q is None or isinstance(q, V) else V(*q[:3]); ref = lambda q: q if q is None or isinstance(q, V) else vec(q) if isinstance(q, (list, tuple)) else actor_in(w, q)
    a = old['a'] if old and old['w'] == w and old['a'] else D.spawn_in(w, unreal.CameraActor, unreal.Transform(V(0, 0, 0), R(), V(1, 1, 1))); cc = a.get_component_by_class(unreal.CameraComponent); cc.set_editor_property('constrain_aspect_ratio', False); cc.set_field_of_view(fov)
    c = dict(w=w, a=a, at=vec(at), rot=R(pitch=rot[0], yaw=rot[1], roll=rot[2] if len(rot) > 2 else 0) if rot is not None and not isinstance(rot, R) else rot, look=ref(look), follow=ref(follow), offset=vec(offset) or V(-400, 0, 150), orbit=ref(orbit), distance=distance, height=height, seconds=seconds, keys=keys, loop=loop, t0=GS.get_time_seconds(w))
    CAMS[player] = c

    def tick(dt):
        if CAMS.get(player) is not c or w not in worlds():
            unreal.unregister_slate_post_tick_callback(c['h'])
            if CAMS.get(player) is c:
                CAMS.pop(player)
            return
        place = lambda q: q.get_actor_location() if isinstance(q, unreal.Actor) else q
        try:
            t = GS.get_time_seconds(w) - c['t0']; r = c['rot']; p = c['at'] or a.get_actor_location(); l = place(c['look'])
            if c['keys']:
                e = c['keys'][-1][0]; k = spline(c['keys'], t % e if c['loop'] else min(t, e)); p = V(*k[:3]); r = R(pitch=k[3], yaw=k[4], roll=k[5] if len(k) > 5 else 0) if len(k) > 4 else r
            elif c['follow']:
                x = c['follow'].get_actor_transform(); p = unreal.MathLibrary.transform_location(unreal.Transform(x.translation, x.rotation.rotator(), V(1, 1, 1)), c['offset']); l = l or x.translation
            elif c['orbit']:
                o = place(c['orbit']); q = 2 * math.pi * t / c['seconds']; p = o + V(math.cos(q) * c['distance'], math.sin(q) * c['distance'], c['height']); l = l or o
            a.set_actor_location_and_rotation(p, angles(l - p) if l else r or a.get_actor_rotation(), False, True)
            if pc.get_view_target() != a:                         # the game takes its view back when a pawn changes
                pc.set_view_target_with_blend(a, 0.0)
        except Exception as x:                                    # what it followed is gone: stay where it is
            c.update(follow=None, orbit=None, look=None, at=a.get_actor_location(), rot=a.get_actor_rotation(), problem=str(x))
    c['h'] = unreal.register_slate_post_tick_callback(tick); tick(0)
    return a


def high_shot(player, path, size=(1280, 720)):
    """the player's view at any size, written a few frames later"""
    w, pc = players()[player]
    if os.path.exists(path):
        os.remove(path)
    SL.execute_console_command(w, 'HighResShot %dx%d filename="%s"' % (size[0], size[1], path.replace('\\', '/')), pc)


HANDS = ('Wrist_L', 'Wrist_R')


class Recorder(object):
    """the last seconds of every test: keys, players, pictures. Kept when a test fails; with film=True it films the whole test from his eyes and from the side and looks for jumps, floating items and empty hands"""
    def __init__(self, t, film):
        import collections, shutil
        self.t, self.film = t, film; self.keys, self.state = collections.deque(maxlen=60), collections.deque(maxlen=80); self.dir = os.path.join(OUT, t.name + ('_film' if film else '_flight')); shutil.rmtree(self.dir, True); os.makedirs(self.dir)
        self.n = 0; self.next = self.look = self.still = 0; self.turned = 0; self.last = None; self.found, self.lie = {}, {}; self.side = None; self.times = []

    def odd(self, what, *info):
        """each kind of oddity: how often, and the first and worst moments"""
        f = self.found.setdefault(what, {'times': 0, 'at': []}); f['times'] += 1
        if len(f['at']) < 6: f['at'].append([round(time.time() - self.t.t0, 2)] + [simple(x) for x in info])

    def tick(self, now):
        ps = players()
        if not ps or not ps[0][1]:
            return
        w, pc = ps[0]; me = pc.get_controlled_pawn()
        if self.film and me:
            c = pc.get_editor_property('player_camera_manager'); p, r, b = c.get_camera_location(), c.get_camera_rotation(), me.get_actor_location()
            if self.last and not CAMS and self.last[3] == me and now - self.last[5] < .1:
                d, m = (p - self.last[0]).length(), (b - self.last[2]).length(); q = unreal.MathLibrary.normalized_delta_rotator(r, self.last[1]); a = max(abs(q.yaw), abs(q.pitch), abs(q.roll))
                if d > 25 and d > 3 * m: self.odd('view jumps (cm)', d)
                if a > 12 and now - self.turned > .3: self.odd('view snaps round (degrees)', a)
            self.last = (p, r, b, me, GS.get_time_seconds(w), now)
        if now >= self.look:
            self.look = now + .1; row = [round(now - self.t.t0, 2)]
            for _, c in ps:
                a = c.get_controlled_pawn(); i = getattr(a, 'get_current_item', lambda: None)() if a else None
                row.append({'at': simple(a.get_actor_location()), 'looks': simple(c.get_control_rotation()), 'moves': round(a.get_velocity().length()), 'holds': i.get_class().get_name() if i else None} if a else None)
                if self.film and i and a == me:
                    o, e = i.get_actor_bounds(False); gap = lambda h: V(*[max(0, abs(x) - y) for x, y in zip((h - o).to_tuple(), e.to_tuple())]).length()
                    g = [gap(a.mesh.get_socket_location(n)) for n in HANDS if a.mesh.does_socket_exist(n)]; self.empty = 0 if not g or min(g) < 14 or e.length() < 1 else getattr(self, 'empty', 0) + 1
                    if self.empty == 6: self.odd('no hand at the item he holds (cm)', i, min(g))
            self.state.append(row)
        if self.film and now >= self.still:
            self.still = now + .5
            for i in GS.get_all_actors_of_class(server() or w, unreal.InventoryItem):
                if i.get_owner() or i.get_attach_parent_actor(): self.lie.pop(i, None); continue
                at = i.get_actor_location(); was, n = self.lie.get(i, (at, 0)); n = n + 1 if (at - was).length() < 1 else 0; self.lie[i] = (at, n)
                if n == 3:
                    o, e = i.get_actor_bounds(False); h = SL.line_trace_single(server() or w, o, o - V(0, 0, e.z + 25), unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, [i], unreal.DrawDebugTrace.NONE, True)
                    if h is None: self.odd('floats in the air', i, at)
        if now >= self.next:
            self.next = now + (.1 if self.film else 1.0); k = self.n if self.film else self.n % 8; self.n += 1; self.times.append([k, round(now - self.t.t0, 2)]); D.save_view(w, os.path.join(self.dir, 'eye_%04d.png' % k), True)
            if self.film and me:
                b = me.get_actor_location(); f = unreal.MathLibrary.get_right_vector(R(roll=0, pitch=0, yaw=me.get_actor_rotation().yaw)); free = lambda s: SL.line_trace_single(w, b, b + f * s + V(0, 0, 60), unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, [me], unreal.DrawDebugTrace.NONE, True) is None
                self.side = self.side or next((s for s in (380, -380, 220, -220) if free(s)), 380); camera(w, b + f * self.side + V(0, 0, 60), b, os.path.join(self.dir, 'side_%04d.png' % k), 60.0, (960, 540))

    def report(self, bad):
        if self.film:
            return {'dir': self.dir, 'frames': self.n, 'found': self.found}
        if not bad:
            return None
        d = {'keys': list(self.keys), 'players': list(self.state), 'pictures': self.times[-8:]}
        try:
            d['log'] = [l.strip()[-260:] for l in open(unreal.Paths.project_log_dir() + 'BrickRigs.log', encoding='utf-8', errors='replace').readlines()[-3000:] if 'Error' in l][-12:]
        except OSError: pass
        p = os.path.join(self.dir, 'flight.json'); json.dump(d, open(p, 'w'), default=str)
        return {'file': p, 'last_keys': list(self.keys)[-6:], 'last': self.state[-1] if self.state else None}


class Run(object):
    """one test at a time; survives the start and end of a play session because it hangs on the editor's own tick"""
    now = None; kept = None          # kept: the running session of a test that left it open for the next one

    def __init__(self, name, code, play, timeout, args):
        if Run.now:
            raise RuntimeError('a test is still running: ' + Run.now.t.name)
        g = {'__name__': 'devtest', 'unreal': unreal, 'V': V, 'R': R, 'ARGS': args or {}}; exec(compile(code, name, 'exec'), g)
        self.t, self.play, self.end, self.path = T(name), play, time.time() + timeout + (150 if play else 0), os.path.join(OUT, name + '.json')          # the first play after an editor start loads for a minute
        self.gen, self.wait, self.state, self.err, self.ft = g['test'](self.t), None, 'play' if play else 'go', None, []
        self.mine, self.seen, self.timeout = False, False, timeout; self.again = False; self.joined = None
        if play and Run.kept and worlds() and Run.kept[:2] == [play.get('players', 1), play.get('mode')]:
            self.mine = self.seen = True; self.state = 'join'
        elif play and (ELL.get_game_world() or worlds()):
            raise RuntimeError('a play session is already running; it may be the user\'s, stop it first')
        if os.path.exists(self.path):
            os.remove(self.path)
        Run.now = self; self.h = unreal.register_slate_post_tick_callback(self.tick)

    def tick(self, dt):
        try:
            now = time.time()
            if os.path.exists(STOP):
                raise RuntimeError('stopped with the Stop button')
            if now > self.end:
                raise RuntimeError('timeout' if self.state == 'go' else 'no player got a character: does this level have a spawn point? (scene opens a test level)')
            if self.mine:
                self.seen = self.seen or bool(worlds())
                if self.seen and not worlds():
                    raise RuntimeError('the play session was ended from outside')
            if self.state == 'play':
                p = self.play; self.mine = D.play_start(p.get('players', 1), {'standalone': 0, 'listen': 1, 'dedicated': 2}[p.get('mode', 'standalone')], p.get('width', 960), p.get('height', 540))
                if not self.mine:
                    raise RuntimeError('the play session did not start')
                self.state = 'join'; return
            if self.state == 'again':
                if not worlds() and now > self.joined: self.state = 'play'; self.joined = None; self.ticks = 0
                return
            if self.state == 'join':
                self.ticks = getattr(self, 'ticks', 0) + 1          # not seconds: the first play loads for a minute inside one tick
                if not self.seen and self.ticks > 600:
                    raise RuntimeError('the play session did not start: is a Blueprint broken? see the editor log')
                ps = players(); self.joined = self.joined or (self.ticks if ps else None); want = self.play.get('players', 1); side = self.play.get('side')
                if self.joined and self.ticks - self.joined > 900 and not self.again and not all(pc.get_controlled_pawn() for _, pc in ps):          # now and then a session started right after another gives no character
                    self.again = True; self.t.note('no character: session started once more'); self.mine = self.seen = False; ELL.editor_end_play(); self.state = 'again'; self.joined = now + 2; return
                if side == 'late' and len(ps) == want - 1 and all(pc.get_controlled_pawn() for _, pc in ps):
                    if not getattr(self, 'asked', 0): self.asked = now + 4
                    elif self.asked > 0 and now > self.asked: self.asked = -1; D.play_late_join()
                    return
                if side and len(ps) == want and all(pc.get_controlled_pawn() for _, pc in ps): ORDER[:] = [want - 1] + list(range(want - 1)) if side != 'host' else []; ps = players()
                if len(ps) >= want and all(pc.get_controlled_pawn() for _, pc in ps):
                    self.state = 'go'; self.wait = self.t.wait(1.0); self.end = now + self.timeout; self.t.t0 = now; self.t.rec = None if self.t.name in ('perf', 'act') else Recorder(self.t, self.play.get('film')); self.before = set(GS.get_all_actors_of_class(server(), unreal.Actor)); self.home = [(pc.get_controlled_pawn(), pc.get_controlled_pawn().get_actor_location()) for _, pc in ps]
                return
            self.ft.append(dt)
            if self.t.rec: self.t.rec.tick(now)
            for j in list(self.t.jobs):
                if now >= j[0]:
                    self.t.jobs.remove(j); j[1]()
            if self.wait:
                kind, until, fn = self.wait
                if kind == 'until':
                    if not fn():
                        if now < until:
                            return
                        self.t.note('gave up waiting')
                elif now < until:
                    return
            self.wait = next(self.gen)
        except StopIteration:
            self.done()
        except Exception as e:
            self.err = '%s: %s' % (type(e).__name__, e); self.t.note('ERROR', traceback.format_exc()[-1500:]); self.done()

    def done(self):
        for q in list(CAMS):
            cam(q, release=True)
        unreal.unregister_slate_post_tick_callback(self.h); Run.now = None
        try:
            for player, key in list(self.t.held):
                self.t.key(key, player, False)
        except Exception:
            pass
        bad = bool(self.err) or not all(c['ok'] for c in self.t.checks); flight = None
        try:
            flight = self.t.rec.report(bad) if self.t.rec else None
        except Exception as e:
            flight = {'error': str(e)}
        del ORDER[:]; Run.kept = None
        if self.mine and worlds():
            if self.play.get('keep') and not self.err:
                Run.kept = [self.play.get('players', 1), self.play.get('mode')]; self.tidy()
            else:
                ELL.editor_end_play()
        f = sorted(self.ft) or [0]
        r = {'test': self.t.name, 'ok': not self.err and all(c['ok'] for c in self.t.checks), 'error': self.err, 'checks': self.t.checks, 'log': self.t.log, 'seconds': round(time.time() - self.t.t0, 1),
             'flight': flight, 'frame_ms': [round(1000 * f[len(f) // 2], 1), round(1000 * f[int(len(f) * .98)], 1)]}
        with open(self.path + '.tmp', 'w') as h:
            json.dump(r, h, default=str)
        os.replace(self.path + '.tmp', self.path)


    def tidy(self):
        """the session is left to the next test: away with what this one put there, everybody home with empty hands"""
        speed(1.0); [D.net_conditions(w, 0, 0, 0, 0) for w in worlds()]
        for p, at in self.home:
            if SL.is_valid(p):
                q = self.t.on_server(p); i = q and q.get_component_by_class(unreal.InventoryComponent)
                if i: i.empty_inventory(True)
        for a in GS.get_all_actors_of_class(server(), unreal.Actor):
            if a not in self.before and not isinstance(a, (unreal.Info, unreal.Controller, unreal.HUD, unreal.PlayerCameraManager)) and not (isinstance(a, unreal.Pawn) and a.get_controller()): a.destroy_actor()
        for p, at in self.home:
            if SL.is_valid(p): self.t.on_server(p).set_actor_location(at, False, True)


# ------------------------------------------------------------------------------------------------ one address for everything
def cls_named(n):
    n = n.strip()
    c = D.class_named(n)
    if not c and hasattr(unreal, n):
        c = getattr(getattr(unreal, n), 'static_class', lambda: None)()          # a struct has none
    if not c and n.startswith('/Game/') and '.' not in n:
        c = unreal.load_class(None, '%s.%s_C' % (n, n.rsplit('/', 1)[1]))
    return c


def play_world(tag):
    if tag == 'play':
        w = server() or (worlds() or [None])[0]
    else:
        w = players()[int(tag[4:])][0]
    assert w, 'no play session is running'
    return w


def part(o, name):
    """component of an actor (by name or class), or an object inside another"""
    if isinstance(o, unreal.Actor):
        cs = list(o.get_components_by_class(unreal.ActorComponent))
        for f in (lambda c: c.get_name().lower() == name.lower(), lambda c: c.get_class().get_name().lower() == name.lower(), lambda c: name.lower() in c.get_name().lower()):
            h = [c for c in cs if f(c)]
            if h:
                return h[0]
        r = json.loads(D.look(o, name, '', False, 400)).get('value') or ''          # the name Blueprints use for it
        h = [c for c in cs if r and r.rstrip('"\'').replace(':', '.').rsplit('.', 1)[-1] == c.get_name()]
        if h:
            return h[0]
        raise RuntimeError('%s has no part %s; it has: %s' % (o.get_name(), name, ', '.join(c.get_name() for c in cs[:40])))
    q = unreal.find_object(None, o.get_path_name() + '.' + name)
    assert q, 'no %s in %s' % (name, o.get_name())
    return q


def matches(world, pattern, live):
    import fnmatch
    if '*' in pattern:
        return [a for a in GS.get_all_actors_of_class(world, unreal.Actor) if fnmatch.fnmatch((a.get_name() if live else a.get_actor_label()).lower(), pattern.lower())]
    c = cls_named(pattern)
    return list(GS.get_all_actors_of_class(world, c)) if c and unreal.MathLibrary.class_is_child_of(c, unreal.Actor.static_class()) else []


def bp_template(b, name):
    """class defaults, a component's template (own or inherited), or a menu part"""
    if name == 'asset':
        return b
    p = b.get_path_name(); g = unreal.load_object(None, p + '_C')
    if name == 'defaults':
        return unreal.get_default_object(g)
    w = unreal.find_object(None, '%s:WidgetTree.%s' % (p, name))
    if w:
        return w
    q = unreal.find_object(None, '%s_C:%s_GEN_VARIABLE' % (p, name))
    if q:
        return q
    d = unreal.get_default_object(g)
    assert isinstance(d, unreal.Actor), '%s has no part %s' % (b.get_name(), name)
    return part(d, name)          # parts that come from the C++ class


def find(what):
    """(object, or None and a list)"""
    head, _, rest = what.partition(':')
    if head == 'class':
        return cls_named(rest), None
    if head == 'level' or head.startswith('play') and head[4:].isdigit() or head == 'play':
        live = head != 'level'; w = play_world(head) if live else ELL.get_editor_world()
        name, _, sub = rest.partition(':')
        if name == 'me':
            o = pc_of(w).get_controlled_pawn(); assert o, 'this player has no character'
        elif name == 'controller':
            o = pc_of(w)
        else:
            everything = GS.get_all_actors_of_class(w, unreal.Actor); o = None
            for a in everything:
                if a.get_name() == name or (not live and a.get_actor_label() == name):
                    o = a; break
            if o is None:
                m = matches(w, name, live)
                if sub and len(m) == 1:
                    o = m[0]
                else:
                    return None, m
        for s in [x for x in sub.split(':') if x]:
            o = part(o, s)
        return o, None
    if what.startswith('/Game/') or what.startswith('/Engine/') or (what.startswith('/') and '.' not in head):
        o = unreal.load_asset(head)
        if o is not None and '.' not in rest:
            if isinstance(o, unreal.Blueprint):
                return bp_template(o, rest or 'defaults'), None
            return (part(o, rest) if rest else o), None
    o = unreal.find_object(None, what) or unreal.load_object(None, what)
    assert o, 'nothing at ' + what
    return o, None


def look(what, get, flt, every, functions, longest):
    o, m = find(what)
    if m is not None:
        return {'found': len(m), 'objects': ['%s (%s) %s' % (a.get_name() if what.startswith('play') else a.get_actor_label(), a.get_class().get_name(), [int(round(q)) for q in a.get_actor_location().to_tuple()]) for a in m[:60]]}
    assert o, 'nothing there'
    if isinstance(o, unreal.Class) or functions:
        c = o if isinstance(o, unreal.Class) else o.get_class(); l = [str(x) for x in D.class_info(c, flt, bool(flt) or not isinstance(o, unreal.Class))]
        l = [x for x in l if '(' in x] if functions else l
        return {'count': len(l), 'list': l[:80]}
    if get:
        r, bad = {}, []
        for g in get:
            x = json.loads(D.look(o, g, '', False, 100000))
            if 'error' in x:
                bad.append(x['error'])
            else:
                r[g] = x['value']
        return dict({'values': r}, **({'error': '; '.join(bad)} if bad else {}))
    return {'object': o.get_name(), 'class': o.get_class().get_name(), 'values': json.loads(D.look(o, '', flt, every, longest))}


def text(v, was=''):
    """a value as Unreal writes it; was = the value there now, to know what a list means"""
    if isinstance(v, bool):
        return 'True' if v else 'False'
    if v is None:
        return 'None'
    if isinstance(v, dict):
        return '(%s)' % ','.join('%s=%s' % (k, text(x)) for k, x in v.items())
    if isinstance(v, (list, tuple)):
        num = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
        for keys in (('X', 'Y', 'Z', 'W'), ('X', 'Y', 'Z'), ('X', 'Y'), ('Pitch', 'Yaw', 'Roll'), ('R', 'G', 'B', 'A'), ('B', 'G', 'R', 'A')):
            if num and all('%s=' % k in was for k in keys) and (len(v) == len(keys) or keys[0] in 'RB' and len(v) == 3) and was.count('(') == 1:
                if keys[0] == 'B':
                    keys = ('R', 'G', 'B', 'A')
                return '(%s)' % ','.join('%s=%s' % (k, x) for k, x in zip(keys, list(v) + [1.0] * (len(keys) - len(v))))
        return '(%s)' % ','.join('"%s"' % x if isinstance(x, str) and not x.startswith(('(', '/')) else text(x) for x in v)
    s = str(v)
    if s.startswith('/') and ('.' in s.rsplit('/', 1)[1] or unreal.EditorAssetLibrary.does_asset_exist(s)):
        q = unreal.load_object(None, s) if '.' in s.rsplit('/', 1)[1] else unreal.load_asset(s)
        assert q, 'no such asset: ' + s
        return "%s'\"%s\"'" % (q.get_class().get_name(), q.get_path_name())
    return s


def dirty_bp(what):
    a = what.partition(':')[0]
    b = unreal.load_asset(a) if a.startswith('/Game/') else None
    return b if isinstance(b, unreal.Blueprint) else None


def save(asset_path):
    assert not worlds(), 'stop the play session before saving'
    return unreal.EditorAssetLibrary.save_asset(asset_path, False)


def finish(what, r, sv):
    b = dirty_bp(what)
    if b:
        unreal.BRMKBlueprintTools.mark_modified(b); c = json.loads(D.compile(b))
        if not c['ok']:
            r['problems'] = r.get('problems', []) + ['does not compile'] + c.get('messages', []) + [n['title'] + ': ' + n['message'] for n in c.get('nodes', [])]
    if sv and not r.get('problems'):
        r['saved'] = save(what.partition(':')[0])
    return r


def change(what, values, call, args, sv):
    o, m = find(what); r = {}; bad = []
    todo = [o] if m is None else m
    assert todo and todo[0], 'nothing there'
    if m is not None:
        r['objects'] = len(m)
    for q in todo:
        for k, v in values.items():
            was = json.loads(D.look(q, k, '', False, 100000)); x = was if 'error' in was else json.loads(D.change(q, k, text(v, was['value'])))
            if 'error' in x:
                bad.append(x['error'])
            elif q is todo[0]:
                r.setdefault('now', {})[k] = x['value'][:300]
        if call:
            c = q
            if isinstance(q, unreal.Class):
                c = unreal.get_default_object(q)
            w = server() or (worlds() or [None])[0] or ELL.get_editor_world()
            if what.startswith('play') and what[4:5].isdigit():
                w = play_world(what.partition(':')[0])
            x = json.loads(D.invoke(c, call, json.dumps({k: text(v, '(X=,Y=,Z=)' if isinstance(v, list) and len(v) == 3 else '') for k, v in args.items()}), w))
            if 'error' in x:
                bad.append(x['error'])
            elif q is todo[0]:
                r['result'] = {k: v[:1500] for k, v in x.items()}
        if bad:
            break
    if bad:
        r['problems'] = bad
    return finish(what, r, sv) if values and not bad else r


def names(bp, graph, wanted):
    """short class names of bp_write -> full paths, and the lowest place used in the graph"""
    out = []
    for c, of, kind in wanted:
        def full(n):
            q = cls_named(n)
            if not q:
                s = unreal.find_object(None, '/Script/CoreUObject.' + n) or unreal.find_object(None, '/Script/Engine.' + n) or unreal.find_object(None, '/Script/BrickRigs.' + n) or (unreal.load_object(None, n) if n.startswith('/') else None)
                return s.get_path_name() if s else None
            return q.get_path_name()
        f = full(c) if c and kind != 'macro' else c
        fo = [full(x[1:]) for x in of]
        if (c and not f) or None in fo:
            return {'error': 'no such class or struct: %s' % (c if not f and c else of)}
        out.append([f, fo])
    r = json.loads(D.read_graph(bp, graph, '', '', 0))
    if not r['ok']:
        return {'error': r['error']}
    return {'classes': out, 'bottom': max([n['y'] for n in r['nodes']] or [-300])}


def kind_of(t):
    """'object:Actor[]' -> category, class or struct, list?"""
    arr = t.endswith('[]'); t = t[:-2] if arr else t; c, _, of = t.partition(':'); sub = None
    if of:
        sub = cls_named(of) if c in ('object', 'class') else unreal.find_object(None, '/Script/CoreUObject.' + of) or unreal.find_object(None, '/Script/Engine.' + of) or unreal.find_object(None, '/Script/BrickRigs.' + of) or unreal.load_object(None, of)
        assert sub, 'no such type: ' + of
    return c, sub, arr


def structure(what, add, remove, move, sv):
    b = unreal.load_asset(what); assert isinstance(b, unreal.Blueprint), 'not a Blueprint: ' + what
    B = unreal.BRMKBlueprintTools; bad = []; touched = bool(add or remove or move)
    assert not (touched and worlds()), 'stop the play session first'

    def ok(r, n):
        r = json.loads(r) if isinstance(r, str) and r.startswith('{') else r
        if isinstance(r, dict) and 'error' in r:
            bad.append(r['error'])
        elif r is False or r is None:
            bad.append('did not work: ' + n)
    for n, t in add.get('variable', {}).items():
        c, sub, arr = kind_of(t); ok(B.add_variable(b, n, c, sub, '', arr), n)
    for n, t in add.get('component', {}).items():
        t = [t, ''] if isinstance(t, str) else t; c = cls_named(t[0]); assert c, 'no such class: ' + t[0]; ok(B.add_component(b, c, n, t[1]), n)
    for n, t in add.get('widget', {}).items():
        c = cls_named(t[0]); assert c, 'no such class: ' + t[0]; ok(D.widget_put(b, c, n, t[1] if len(t) > 1 else '', t[2] if len(t) > 2 else -1), n)
    for n, f in add.get('function', {}).items():
        B.add_function_graph(b, n)
        for d, fn in (('in', B.add_function_input), ('out', B.add_function_output)):
            for k, t in f.get(d, {}).items():
                c, sub, arr = kind_of(t); ok(fn(b, n, k, c, sub, '', arr) if d == 'in' else fn(b, n, k, c, sub, arr), n + '.' + k)
    for n, t in move.items():
        ok(D.widget_put(b, None, n, t[0], t[1] if len(t) > 1 else -1), n)
    for n in remove:
        x = json.loads(D.widget_drop(b, n))
        if 'error' in x:
            ok(B.remove_variable(b, n), n)
    r = {'problems': bad} if bad else {}
    if touched:
        return finish(what, r, sv)
    p = b.get_path_name(); pre = p + ':WidgetTree.'; g = unreal.load_object(None, p + '_C'); par = B.get_parent_class(b)
    r.update(parent=par.get_name() if par else None, graphs=[str(x) for x in B.list_graphs(b)], variables=[str(x) for x in B.list_variables(b)])
    w = {o.get_path_name()[len(pre):]: o for o in unreal.ObjectIterator(unreal.Widget) if o.get_path_name().startswith(pre)}
    if w:
        kids = {}
        for n, o in w.items():
            kids.setdefault(o.get_parent().get_name() if o.get_parent() else '', []).append(n)

        for n in kids:          # in the panel's own order, not the memory's
            if n:
                kids[n] = [w[n].get_child_at(i).get_name() for i in range(w[n].get_children_count())]

        def tree(n, d):
            return [('  ' * d) + k + ' ' + w[k].get_class().get_name() for k in [n]] + [l for k in kids.get(n, []) for l in tree(k, d + 1)]
        r['menu'] = '\n'.join(l for k in kids.get('', []) for l in tree(k, 0))
    else:
        pre = p + '_C:'
        r['components'] = ['%s %s' % (o.get_name()[:-13], o.get_class().get_name()) for o in unreal.ObjectIterator(unreal.ActorComponent) if o.get_path_name().startswith(pre) and o.get_name().endswith('_GEN_VARIABLE')]
    return r


if D and hasattr(D, 'lock_stock_levels') and not os.path.exists(os.path.join(OUT, 'STOCK_LEVELS_OPEN')):
    D.lock_stock_levels(True)
