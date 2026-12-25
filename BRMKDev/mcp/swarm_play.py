# Runs inside the editor as one test (swarm.py starts it): players who do what players do, and rules that need no knowledge of the mod.
# An action: weight, can(me) = list of targets as plain text ([] = not now), do(me, x) = generator that yields waits and calls me.bug(rule, ...).
import collections, json, math, os, random, re, time, traceback
SL, GS, D = unreal.SystemLibrary, unreal.GameplayStatics, unreal.BRMKDev
STOCK = ['/Game/BrickRigs/Items/FireExtinguisher/BP_FireExtinguisher.BP_FireExtinguisher_C', '/Game/BrickRigs/Items/Deagle/BP_Deagle.BP_Deagle_C']
OPEN = re.compile(r'Map|Inventory|Slot', re.I); NEVER = re.compile(r'Menu|Kick|Admin|UGC|Server|Host|Settings|Confirm|Unsaved|Upload|Workshop|Quit|Exit|Link', re.I)
short = lambda c: str(c).split('.')[-1].replace('_C', '') if c else 'nothing'
path = lambda o: o.get_class().get_path_name() if o else None
is_mod = lambda c: bool(c) and any(c.startswith(m) for m in ARGS['mod'])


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


class Swarm(object):
    """what all players share"""
    def __init__(self, t):
        self.t, self.steps, self.found, self.own, self.screen, self.worked, self.users, self.did, self.tried, self.pics = t, [], [], collections.Counter(), None, set(), {}, collections.Counter(), collections.Counter(), 0
        open(ARGS['journal'], 'w').close(); self.logpos = os.path.getsize(ARGS['log']) if os.path.exists(ARGS['log']) else 0; self.errors = set(); self.seen = set(map(tuple, ARGS.get('seen', [])))

    def write(self, **k):
        """on disk before the step is done: a crash must not take the story with it"""
        with open(ARGS['journal'], 'a', encoding='utf-8') as f: f.write(json.dumps(k) + '\n'); f.flush(); os.fsync(f.fileno())          # opened each time: a run that is broken off must not keep the file

    def script_errors(self):
        out = []
        try:
            with open(ARGS['log'], 'rb') as f:
                f.seek(self.logpos); s = f.read(); self.logpos += len(s)
            for l in s.decode('utf-8', 'replace').splitlines():
                if re.search(r'Accessed None|Script Msg|Ensure condition|Infinite loop|LogNetPartialBunch: Error|ReliableBuffer', l) and 'BP_GameInstance_C' not in l:          # the game's own, whenever somebody joins
                    k = re.sub(r'^(\[[^\]]*\])+', '', l); k = re.sub(r'_\d+\b|0x\w+|\d+\.\d+', '#', k)[:260]
                    if k not in self.errors:
                        self.errors.add(k); out.append(k)
        except OSError:
            pass
        return out


class Me(object):
    """one player"""
    def __init__(self, s, p, kind, mood='normal'):
        self.mood, self.thing, self.doing, self.gone = mood, None, False, False
        self.s, self.t, self.p, self.kind, self.rnd = s, s.t, p, kind, random.Random('%s:%d' % (ARGS['seed'], p))
        self.using = self.car = None; self.last, self.step, self.took, self.before = '', None, set(), None

    # ---- who and what
    @property
    def pc(self): return self.t.pc(self.p)
    @property
    def world(self): return self.t.world(self.p)
    @property
    def ch(self): return self.pc.get_player_character() if isinstance(self.pc, unreal.BrickPlayerController) else None          # while he is still connecting he has another kind of controller
    @property
    def sv(self):
        k = self.host_pc
        return k.get_player_character() if k else None
    @property
    def host_pc(self):
        """the host's controller of this player: found by the player, not by the character, for who sits in a vehicle has the vehicle as his pawn"""
        ps = self.pc.get_editor_property('player_state'); i = ps and ps.get_editor_property('player_id')
        return next((k for k in GS.get_all_actors_of_class(self.t.server, unreal.BrickPlayerController) if k.get_editor_property('player_state') and k.get_editor_property('player_state').get_editor_property('player_id') == i), None) if ps else None
    @property
    def alive(self):
        c = self.ch
        return not self.gone and bool(c) and c.is_alive() and self.sv is not None
    @property
    def seated(self):
        c = self.ch
        return bool(c) and c.get_vehicle_seat() is not None
    @property
    def free(self): return self.alive and not self.using and not self.seated and not self.pc.is_in_editor() and not self.ch.mesh.is_simulating_physics()          # knocked down: he lies there until he gets up
    @property
    def held(self): return self.ch.get_current_item() if self.ch else None

    def slots(self, who=None):
        inv = (who or self.ch).get_component_by_class(unreal.InventoryComponent)
        return [x for x in inv.get_inventory_slots() if x.item_ref.item_class or x.item_ref.item or x.local_item] if inv else []

    def bag(self):
        """{class path: item actor} this player can take out"""
        out = {}
        for x in self.slots():
            i = x.item_ref.item or x.local_item
            if i:          # shortcut: Python cannot ask the game whether an item can be held; clothes and ammo would be reported once, skip them in the mod's own file
                out[path(i)] = i
        return out

    def near(self, cls, reach=2500, world=None):
        """actors of a class around this player, the nearest first"""
        at = self.ch.get_actor_location(); a = [x for x in self.t.all(world or self.world, cls) if (x.get_actor_location() - at).length() < reach]
        return sorted(a, key=lambda x: (x.get_actor_location() - at).length())

    def state(self):
        """changes when a player sits down on, holds or looks through something"""
        c = self.ch; m = c.get_component_by_class(unreal.SkeletalMeshComponent); a = m.get_anim_instance() if m else None; v = self.pc.get_view_target(); q = c.get_attach_parent_actor()
        return (path(v), path(q), path(a), path(self.held), str(c.get_component_by_class(unreal.CharacterMovementComponent).movement_mode).replace('MOVE_FALLING: 3', 'MOVE_WALKING: 1'))          # in the air or on his feet: both are his own

    # ---- doing
    def wait(self, s): return self.t.wait(s)
    def until(self, fn, s=4.0): return self.t.until(fn, s)

    def hold(self, key, s=.3):
        self.t.key(key, self.p); yield self.wait(s); self.t.key(key, self.p, False)

    def look(self, x): self.t.look_at(x, self.p)

    def recheck(self):
        """after wild keys: he may have got up by himself, or be in the free camera"""
        if self.ch and self.pc.is_in_free_cam(): self.pc.exit_free_cam()
        if self.using and self.alive and self.state()[1:3] == self.before[1:3]: self.using = self.thing = None; self.s.users.pop(self.p, None)

    def turn(self, yaw, pitch=0): self.pc.set_control_rotation(R(roll=0, pitch=pitch, yaw=yaw))

    def under(self):
        """what lies in the middle of this player's screen"""
        return [str(x) for x in D.pointer(self.world, .5, .5, -1, 'None', 0)]

    def close_windows(self, was):
        """the game's own windows the game's way; Escape only for what a mod opened, and once: with nothing to take it, it ends the play session. false = something is still there"""
        more = lambda: [q for q in self.under() if q not in was]
        if not more(): return True
        for f in ('CloseInventory', 'CloseMap', 'CloseScoreboard'): self.t.call(self.pc, f)
        if (yield self.until(lambda: not more(), 1.5)): return True
        D.ui_key(self.world, 'Escape', True, ''); D.ui_key(self.world, 'Escape', False, '')
        return bool((yield self.until(lambda: not more(), 3)))

    def may_click(self, x, y):
        c = [str(q) for q in D.pointer(self.world, x, y, -1, 'None', 0)]; w = [q for q in c if q.startswith('/')]
        return bool(w) and not any(NEVER.search(q.split('.')[-1]) for q in w) and any(is_mod(q) or OPEN.search(q.split('.')[-1]) for q in w)

    def bug(self, rule, cls=None, **info):
        s, st = self.s, self.step or {}; act = st.get('act', ''); f = {'rule': rule, 'act': act, 'class': cls, 'p': self.p, 'step': st.get('i'), 's': round(time.time() - s.t.t0, 1), 'info': {k: s.t_simple(v) for k, v in info.items()}}
        if not any(g['rule'] == rule and g['class'] == cls for g in s.found) and s.pics < 6:
            s.pics += 1; f['picture'] = s.t.shot('bug%d' % s.pics, self.p)
        s.found.append(f); s.write(bug=f)


# ------------------------------------------------------------------------------------------------ actions
class get:
    """somebody hands him an item"""
    weight = 3
    def can(self, me): return [c for c in ARGS['items'] + STOCK if c not in {path(x.item_ref.item) or path(x.local_item) for x in me.slots()}] if me.free and len(me.slots()) < 6 else []
    def do(self, me, x):
        me.t.call(me.sv.get_component_by_class(unreal.InventoryComponent), 'SpawnItems', ItemClass=me.t.cls(x), Amount=1); yield me.until(lambda: x in me.bag(), 3)


class take:
    """takes something out of his bag"""
    weight = 6
    def can(self, me): return [c for c, i in me.bag().items() if i != me.held] if me.free else []
    def do(self, me, x):
        i = me.bag().get(x); yes = False; end = time.time() + 4
        while i and time.time() < end and not yes:          # refuses while another item is on its way
            yes = me.t.call(me.ch, 'EquipItem', InItem=i, bSkipUnequip=False); yield me.wait(.05 if yes else .3); i = me.bag().get(x)
        ok = yes and (yield me.until(lambda: not me.alive or path(me.held) == x and path(me.sv.get_current_item()) == x, 4))
        if ok: me.took.add(x)
        elif me.free: me.bug('taken out before, cannot be taken out again' if x in me.took else 'cannot be taken out of the bag', x, accepted=yes, in_hand=me.held, on_server=me.sv.get_current_item())


class slot_key:
    """1, 2, 3: takes the item of that slot out, again puts it away"""
    weight = 4
    def can(self, me): return [n for n, k in enumerate(('One', 'Two', 'Three'), 1) if any(q.slot_id.get_editor_property('id') == n and path(q.item_ref.item) in me.bag() for q in me.slots())] if me.free else []
    def do(self, me, x):
        for go in range(3):
            c = next((path(q.item_ref.item) for q in me.slots() if q.slot_id.get_editor_property('id') == x), None); out = path(me.held) != c
            if not c or not me.free: return
            me.t.tap(('One', 'Two', 'Three')[x - 1], me.p); ok = yield me.until(lambda: not me.free or (path(me.held) == c) == out, 4); yield me.wait(me.rnd.choice([.1, .6]))
            if not ok: me.bug('the slot key does not take it out' if out else 'the slot key does not put it away', c, time=go + 1, in_hand=me.held); return


class next_key:
    """V: goes through everything in the bag"""
    weight = 3
    def can(self, me): return ['V'] if me.free and len(me.bag()) > 1 else []
    def do(self, me, x):
        bag, seen, order = set(me.bag()), set(), []
        for _ in range(len(bag) * 2 + 2):
            was = me.held; me.t.tap('V', me.p, .08); yield me.until(lambda: not me.free or me.held != was, 1.5); yield me.wait(.35); seen.add(path(me.held)); order.append(short(path(me.held)))
            if not me.free: return
            if bag <= seen: return
        for c in bag - seen: me.bug('the next-item key never reaches it', c, order=order)


class stow:
    """puts away what he holds"""
    weight = 5
    def can(self, me): return [path(me.held)] if me.free and me.held else []
    def do(self, me, x):
        me.t.call(me.ch, 'EquipItem', InItem='None', bSkipUnequip=False)
        if not (yield me.until(lambda: not me.alive or not me.held and not me.sv.get_current_item(), 4)): me.bug('cannot be put away', x, in_hand=me.held, on_server=me.sv.get_current_item())
        elif me.free and x not in me.bag(): me.bug('gone from the bag after putting it away', x, bag=list(me.bag()))


def falls(me, items, x):
    """a dropped thing must come to rest on something, for everybody"""
    yield me.wait(3)
    for w in {me.t.server, me.world}:
        for a in me.t.all(w, x):
            if a.get_owner() or a.get_editor_property('hidden') or any((a.get_actor_location() - o).length() > 1500 for o in items[:1]): continue
            c, e = a.get_actor_bounds(False); low = V(c.x, c.y, c.z - e.z); g = trace(w, c, c + V(0, 0, -5000), [a] + list(me.t.all(w, unreal.Pawn))); gap = low.z - g.z if g else 9999
            if gap > 40 and a.get_velocity().length() < 20:
                me.bug('floats in the air after dropping', x, above_ground_cm=round(gap), falls=[k.is_simulating_physics() for k in a.get_components_by_class(unreal.PrimitiveComponent)][:4], where='server' if w == me.t.server else 'client'); return


class throw:
    """throws away what he holds"""
    weight = 3
    def can(self, me): return [path(me.held)] if me.free and me.held else []
    def do(self, me, x):
        at = me.ch.get_actor_location(); n = len(me.slots(me.sv)); me.t.call(me.ch, 'ThrowCurrentItem'); yield me.until(lambda: not me.alive or path(me.held) != x, 3); yield from falls(me, [at], x)


class drop:
    """pulls something out of the bag onto the ground"""
    weight = 4
    def can(self, me): return list(me.bag()) if me.free else []
    def do(self, me, x):
        sv = me.sv; inv = sv.get_component_by_class(unreal.InventoryComponent); s = [q for q in me.slots(sv) if path(q.item_ref.item or q.local_item) == x]; at = sv.get_actor_location()
        if s:
            q = '(FromInventory=%s,FromSlotID=(ID=%d),Amount=%d)' % (inv.get_path_name(), s[0].slot_id.get_editor_property('id'), max(1, s[0].amount))
            n = sum(k.amount for k in me.slots(sv)); r = me.t.call(inv, 'MoveItems', Params=q); yield me.wait(.3)
            if me.alive and sum(k.amount for k in me.slots(sv)) >= n: me.bug('cannot be dropped', x, answer=r)
            else: yield from falls(me, [at], x)


class pick_up:
    """picks an item up from the ground with the use key"""
    weight = 3
    def can(self, me): return sorted({path(a) for a in me.near(unreal.InventoryItem, 1500) if not a.get_owner() and a.can_be_picked_up() and not a.get_editor_property('hidden')}) if me.free else []
    def do(self, me, x):
        a = next((a for a in me.near(x, 1500) if not a.get_owner()), None)
        if a:
            n = len(me.near(x, 1500)); at = a.get_actor_location(); me.t.put(me.sv, at + V(-110, 0, 95)); yield me.wait(.5); me.look(at); yield me.wait(.2); yield from me.hold('R', .5); yield me.wait(.6)


class shoot:
    """uses what he holds, at somebody or just so"""
    weight = 4
    def can(self, me): return ['LeftMouseButton', 'RightMouseButton'] if me.alive and not me.seated and (me.held or me.using) else []
    def do(self, me, x):
        o = [q for q in me.near(unreal.BrickCharacter, 4000) if q != me.ch]
        if o and me.rnd.random() < .3: me.look(o[0])
        else: me.turn(me.rnd.uniform(-180, 180), me.rnd.uniform(-30, 15))
        yield me.wait(.1); yield from me.hold(x, me.rnd.choice([.1, .4, 1.2]))


class use:
    """walks up to something that can be used, holds the use key"""
    weight = 5
    def can(self, me): return list(ARGS['things']) if me.free else []
    def do(self, me, x):
        s, a = me.s, next(iter(me.near(x, 4000, me.t.server)), None)
        if not a:
            f = me.sv.get_actor_forward_vector(); at = me.sv.get_actor_location() + f * 170; g = trace(me.t.server, at, at + V(0, 0, -400), [me.sv]); a = me.t.spawn(x, g or at); yield me.wait(1.2)
        if not a: me.bug('does not appear when spawned', x); return
        busy = [q for q, k in s.users.items() if k == x and q != me.p]; me.t.put(me.sv, a.get_actor_location() + V(-170, 0, 95)); yield me.wait(.6)
        def part():          # the spot to look at: the thing itself or what hangs on it
            c = [q for q in sorted(me.near(unreal.Actor, 500), key=lambda q: (q.get_actor_location() - a.get_actor_location()).length()) if (q.get_actor_location() - a.get_actor_location()).length() < 200 and not isinstance(q, unreal.Pawn) and not q.get_owner() == me.ch and q.get_component_by_class(unreal.InteractionComponent)]
            return c[0] if c else None
        for key in ('R', 'E', 'R'):          # the two keys the game has for using things
            q = part(); was, n, bag = me.state(), me.under(), len(me.slots())
            if not q: break
            me.look(q.get_actor_location()); yield me.wait(.3); yield from me.hold(key, .6); yield me.wait(2)
            if not me.alive: return
            if me.state() != was: me.using, me.before, me.thing = x, was, a; s.users[me.p] = x; s.worked.add(x); return
            if me.under() != n: s.worked.add(x); yield from me.close_windows(n); return
            if len(me.slots()) != bag or not SL.is_valid(q): s.worked.add(x); return
        if x in s.worked and not busy and q: me.bug('worked before, now nothing happens when used', x, usable_part=q, first_use_by_him=x not in me.took)
        elif not busy: s.did['use: nothing happened with ' + short(x)] += 1


class leave:
    """stands up from what he uses"""
    weight = 9
    def can(self, me): return [me.using] if me.using and me.alive else []
    def do(self, me, x):
        for _ in range(3):          # it may be busy with something he has begun
            yield from me.hold('E', .15); ok = yield me.until(lambda: not me.alive or me.state()[1:3] == me.before[1:3] and me.state()[4] == me.before[4], 4)
            if ok: break
        if ok: me.using = me.thing = None; me.s.users.pop(me.p, None); me.took.add(x)
        elif me.alive: me.bug('cannot be left, or he is not himself afterwards', x, now=me.state(), before=me.before)


class walk:
    """runs about; must get somewhere when nothing holds him"""
    weight = 4
    def can(self, me): return ['W', 'S', 'A', 'D'] if me.free else []
    def do(self, me, x):
        far = 0
        for go in range(3):
            a = me.sv.get_actor_location(); me.turn(me.rnd.uniform(-180, 180)); yield from me.hold(x, me.rnd.uniform(.8, 1.6))
            if not me.free: return
            far = max(far, (me.sv.get_actor_location() - a).length())
            if far > 25: break
        if far <= 25: me.bug('cannot walk', None, after=me.last, state=me.state(), moved_cm=round(far))


class keys:
    """presses whatever is under his fingers"""
    weight = 2
    def can(self, me): return ['any'] if me.alive else []
    def do(self, me, x):
        for k in [me.rnd.choice(['R', 'F', 'G', 'C', 'Q', 'X', 'E', 'SpaceBar', 'LeftMouseButton', 'RightMouseButton', 'MouseScrollDown', 'MouseScrollUp', 'One', 'Two', 'Three', 'LeftShift', 'LeftControl']) for _ in range(5)]: yield from me.hold(k, me.rnd.choice([.04, .1, .3]))
        yield me.wait(.8)
        me.recheck()


class window:
    """opens a window, clicks, draws and scrolls in it, closes it"""
    weight = 3
    def can(self, me): return ['map', 'inventory', 'scoreboard'] if me.free and not me.s.screen else []
    def do(self, me, x):
        me.s.screen = me; was = me.under()
        try:
            me.t.call(me.pc, 'Open' + x.capitalize()); yield me.wait(.9)
            if me.under() != was:
                for _ in range(me.rnd.randint(2, 5)):
                    a, b = [(me.rnd.uniform(.15, .85), me.rnd.uniform(.15, .85)) for _ in 'ab']; do = me.rnd.choice(['click', 'draw', 'draw', 'wheel', 'right drag'])
                    if not me.may_click(*a) or not me.may_click(*b): continue
                    k = 'RightMouseButton' if do[0] == 'r' else 'LeftMouseButton'; D.pointer(me.world, a[0], a[1], 0, 'None', 0); yield me.wait(.05)
                    if do == 'wheel': D.pointer(me.world, a[0], a[1], 3, 'None', me.rnd.choice([-1, 1])); yield me.wait(.2); continue
                    D.pointer(me.world, a[0], a[1], 1, k, 0); yield me.wait(.05)
                    if do != 'click':
                        for j in range(1, 9): D.pointer(me.world, a[0] + (b[0] - a[0]) * j / 8, a[1] + (b[1] - a[1]) * j / 8, 0, 'None', 0); yield me.wait(.03)
                    e = a if do == 'click' else b
                    if me.may_click(*e): D.pointer(me.world, e[0], e[1], 2, k, 0)
                    else: D.pointer(me.world, a[0], a[1], 2, k, 0)
                    yield me.wait(.15)
            if not (yield from me.close_windows(was)) and me.free: me.bug('window does not close', None, window=x, still_there=me.under()[:6])
        finally:
            D.pointer_end(); me.s.screen = None


class enter:
    """gets into a vehicle"""
    weight = 3
    def can(self, me): return ARGS['vehicles'] if me.free else []
    def do(self, me, x):
        v = next((q for q in me.near(unreal.BrickVehicle, 6000)), None)
        if not v:
            me.t.vehicle(x, me.sv.get_actor_location() + V(600, 0, 150)); yield me.until(lambda: me.near(unreal.BrickVehicle, 6000), 6); yield me.wait(2); v = next(iter(me.near(unreal.BrickVehicle, 6000)), None)
        if v and v.is_vehicle_constructed():
            me.t.call(me.ch, 'EnterVehicle', InVehicle=v); yield me.until(lambda: not me.alive or me.seated, 4)
            if me.alive and me.seated != (me.sv.get_vehicle_seat() is not None): me.bug('host and player disagree on who sits', None, client=me.seated)


class drive:
    weight = 5
    def can(self, me): return ['W', 'A', 'D', 'S'] if me.seated and me.alive else []
    def do(self, me, x): yield from me.hold(x, me.rnd.uniform(.5, 2))


class get_out:
    weight = 3
    def can(self, me): return ['exit'] if me.seated and me.alive else []
    def do(self, me, x):
        me.t.call(me.ch, 'ExitVehicle')
        if not (yield me.until(lambda: not me.alive or not me.seated and me.sv.get_vehicle_seat() is None, 5)): me.bug('cannot get out of the vehicle', None)


class scrap:
    """the vehicle goes while somebody may sit in it"""
    weight = .6
    def can(self, me): return ['nearest'] if me.alive and me.p == 0 and me.near(unreal.BrickVehicle, 9000, me.t.server) else []
    def do(self, me, x): me.near(unreal.BrickVehicle, 9000, me.t.server)[0].destroy_actor(); yield me.wait(1)


class die:
    """dies in the middle of it all and comes back"""
    weight = .7
    def can(self, me): return ['self'] if me.alive else []
    def do(self, me, x): me.t.call(me.pc, 'KillCharacter'); yield me.until(lambda: not me.alive, 3)


class back:
    """respawns"""
    weight = 50
    def can(self, me): return ['spot'] if not me.alive else []
    def do(self, me, x):
        if me.using: me.s.users.pop(me.p, None)
        me.using = me.thing = None; me.took = set(); end = time.time() + 20
        while not me.alive and time.time() < end:
            yield me.wait(2)
            if not me.alive: me.t.call(me.pc, 'RestartOnSpot' if me.pc.can_restart_on_spot() else 'RestartAtLastSpawnPoint')
        yield me.wait(1)
        if not me.alive: me.bug('does not come back after dying', None)


class build:
    """builds in the vehicle editor: clicks bricks and drags them about"""
    weight = 1
    def can(self, me): return ['editor'] if me.free and not me.s.screen and me.pc.can_enter_editor(unreal.UGCType.VEHICLE, me.near(unreal.Actor)[0]) else []
    def do(self, me, x):
        me.s.screen = me
        try:
            me.t.call(me.pc, 'EnterVehicleEditor', EntryPoint=me.near(unreal.Actor)[0])
            if not (yield me.until(lambda: me.pc.is_in_editor(), 8)): return
            yield me.wait(1.5)
            for _ in range(8):
                x0, y0 = me.rnd.uniform(.2, .8), me.rnd.uniform(.25, .8)
                for e in (0, 1): D.pointer(me.world, x0, y0, e, 'LeftMouseButton' if e else 'None', 0); yield me.wait(.05)
                x0, y0 = me.rnd.uniform(.2, .8), me.rnd.uniform(.25, .8)
                for e in (0, 2): D.pointer(me.world, x0, y0, e, 'LeftMouseButton' if e else 'None', 0); yield me.wait(.05)
                yield me.wait(.2)
            me.t.call(me.pc, 'ExitEditor')
            if not (yield me.until(lambda: not me.pc.is_in_editor(), 8)): me.bug('cannot leave the vehicle editor', None)
        finally:
            D.pointer_end(); me.s.screen = None


class late_join:
    """somebody joins when things have already happened"""
    weight = .5
    def can(self, me): return ['now'] if me.p == 0 and me.alive and not me.s.did['late_join'] and time.time() - me.t.t0 > 20 else []
    def do(self, me, x):
        n = len(me.s.me); D.play_late_join(); ok = yield me.until(lambda: len(E_players()) > n and isinstance(E_players()[n][1], unreal.BrickPlayerController) and E_players()[n][1].get_player_character(), 25)
        if not ok: me.bug('joining late does not work', None); return
        yield me.wait(6); w = E_players()[n][0]
        for c in ARGS['things']:
            a, b = [len(me.t.all(q, c)) for q in (me.t.server, w)]
            if a != b: me.bug('who joins late sees other things than the host', c, host=a, late=b)


# ---- what only some people do ("only": nobody else does it unless asked for with do=)
class Only(object):
    only = True; weight = 5


def others(me, busy=False): return [m for m in me.s.me if m is not me and m.alive and (not busy or m.using or m.doing)]


def beside(me, m, d=130):
    a = me.rnd.uniform(0, 6.283); me.t.put(me.sv, m.sv.get_actor_location() + V(d * math.cos(a), d * math.sin(a), 20)); yield me.wait(.3); me.look(m.ch); yield me.wait(.15)


def fine_again(me, why, cls=None):
    """whatever happened: he can still walk when nothing holds him"""
    if not me.free: return
    far = 0
    for k in 'WASD':
        a = me.sv.get_actor_location(); me.turn(me.rnd.uniform(-180, 180)); yield from me.hold(k, .7)
        if not me.free: return
        far = max(far, (me.sv.get_actor_location() - a).length())
        if far > 25: return
    me.bug('cannot walk any more ' + why, cls, state=me.state())


class mash(Only):
    """two or three keys at once, again before the first has done its work"""
    def can(self, me): return ['any'] if me.alive else []
    def do(self, me, x):
        for _ in range(6):
            k = me.rnd.sample(['R', 'F', 'G', 'Q', 'E', 'V', 'SpaceBar', 'LeftMouseButton', 'RightMouseButton', 'One', 'Two', 'Three', 'W', 'S'], me.rnd.randint(2, 3))
            for q in k: me.t.key(q, me.p); yield me.wait(.03)
            yield me.wait(me.rnd.choice([.05, .2]))
            for q in k: me.t.key(q, me.p, False)
        yield me.wait(2.5); me.recheck(); yield from fine_again(me, 'after many keys at once')


class cancel(Only):
    """begins something and changes his mind halfway"""
    def can(self, me): return (['R', 'LeftMouseButton', 'RightMouseButton'] if me.held or me.using else []) + (['V'] if len(me.bag()) > 1 and me.free else []) if me.alive and not me.seated else []
    def do(self, me, x):
        held = path(me.held); me.t.key(x, me.p); yield me.wait(me.rnd.uniform(.08, 1.2)); k = me.rnd.choice(['V', 'One', 'Two', 'E', 'RightMouseButton', 'R']); me.t.tap(k, me.p, .08); yield me.wait(.1); me.t.key(x, me.p, False); yield me.wait(3)
        me.recheck(); yield from fine_again(me, 'after breaking off %s with %s' % (x, k), held)


class wrong(Only):
    """uses what he holds in the wrong place or order"""
    def can(self, me): return ['at a wall', 'at his feet', 'at the sky', 'while jumping'] if me.free and me.held else []
    def do(self, me, x):
        c = path(me.held)
        if x == 'at a wall':
            o = me.ch.get_actor_location(); w = [h for h in (trace(me.world, o, o + V(6000 * math.cos(i * .5236), 6000 * math.sin(i * .5236), 0), [me.ch]) for i in range(12)) if h]
            if not w: return
            h = min(w, key=lambda q: (q - o).length()); d = h - o; me.t.put(me.sv, h - d * (60 / max(d.length(), 60))); yield me.wait(.5); me.look(h)
        elif x != 'while jumping': me.turn(me.rnd.uniform(-180, 180), -85 if 'feet' in x else 85)
        yield me.wait(.2)
        if x == 'while jumping': me.t.tap('SpaceBar', me.p, .1); yield me.wait(.2)
        for k in ('LeftMouseButton', 'R', 'LeftMouseButton'): yield from me.hold(k, .5); yield me.wait(.2)
        yield me.wait(2); me.recheck(); yield from fine_again(me, 'after using it ' + x, c)


class afk(Only):
    """does nothing for long, wherever he is"""
    weight = 8
    def can(self, me): return ['here'] + (['in the map', 'in the inventory'] if me.free and not me.s.screen else []) if me.alive else []
    def do(self, me, x):
        n = me.rnd.uniform(12, 25)
        if x == 'here': yield me.until(lambda: not me.alive, n); return
        was = me.under(); me.t.call(me.pc, 'OpenMap' if 'map' in x else 'OpenInventory'); yield me.until(lambda: not me.alive, n)
        if not (yield from me.close_windows(was)) and me.free: me.bug('window does not close after a long wait', None, window=x)


class again(Only):
    """the same thing up to 50 times: what piles up?"""
    def can(self, me): return list(me.bag()) if me.free else []
    def do(self, me, x):
        count = lambda: collections.Counter(path(a) for a in me.t.all(me.t.server, unreal.Actor)); had = count(); end = time.time() + 35; n = 0
        while n < 50 and time.time() < end and me.free and x in me.bag():
            i = me.bag()[x]; me.t.call(me.ch, 'EquipItem', InItem=i, bSkipUnequip=False); a = yield me.until(lambda: not me.free or path(me.held) == x, 4)
            if not me.free: return
            me.t.call(me.ch, 'EquipItem', InItem='None', bSkipUnequip=False); b = yield me.until(lambda: not me.free or not me.held, 4); n += 1
            if me.free and not (a and b): me.bug('works some times, then no more', x, times=n, stuck='taking out' if not a else 'putting away'); return
        yield me.wait(1)
        for c, k in (count() - had).items():
            if is_mod(c) and n > 8 and k > n * .6: me.bug('something is left behind every time', c, by=x, times=n, more=k)


class grab(Only):
    """wants what another one is using, or has just dropped, in the same moment"""
    weight = 9
    def can(self, me): return (['used'] if any(m.using and m.thing for m in others(me)) else []) + (['dropped'] if any(not a.get_owner() and not a.get_editor_property('hidden') for a in me.near(unreal.InventoryItem, 6000)) else []) if me.free else []
    def do(self, me, x):
        if x == 'used': v = next(m for m in others(me) if m.using and m.thing); a, c = v.thing, v.using
        else: v = None; a = next((a for a in me.near(unreal.InventoryItem, 6000) if not a.get_owner() and not a.get_editor_property('hidden')), None); c = path(a)
        if not a or not SL.is_valid(a): return
        at = a.get_actor_location(); me.t.put(me.sv, at + V(me.rnd.choice([-1, 1]) * 130, 60, 95)); yield me.wait(.3); me.look(at); was = me.state()
        for k in ('E', 'R'): yield from me.hold(k, .6); yield me.wait(.3)
        yield me.wait(1.5)
        if v and me.alive and v.alive and v.using == c and v.thing == a and SL.is_valid(a) and me.state()[1:3] != was[1:3] and v.state()[1:3] != v.before[1:3]: me.bug('two players use the same one at once', c)
        if v and me.alive and me.state()[1:3] != was[1:3]: me.using, me.before, me.thing = c, was, a


class copy(Only):
    """does what another one does, a moment later"""
    weight = 12
    def can(self, me): return ['him'] if me.alive and any(self.what(me, m) for m in others(me)) else []
    def what(self, me, m):
        q = m.step; return q if q and m.doing and not getattr(me.s.acts[q['act']], 'only', False) and q['act'] not in ('back', 'late_join', 'scrap') and q['x'] in me.s.acts[q['act']].can(me) else None
    def do(self, me, x):
        m = next((m for m in others(me) if self.what(me, m)), None); q = m and self.what(me, m)
        if q: yield me.wait(me.rnd.uniform(.05, .4)); me.step['copies'] = [q['act'], q['x']]; yield from me.s.acts[q['act']].do(me, q['x'])


class block(Only):
    """stands in the way: before him, behind him, on top of him"""
    def can(self, me): return ['before', 'behind', 'on top'] if me.free and others(me) else []
    def do(self, me, x):
        m = me.rnd.choice(others(me)); a = m.sv.get_actor_location(); f = m.sv.get_actor_forward_vector(); me.t.put(me.sv, a + {'before': f * 95, 'behind': f * -95, 'on top': V(0, 0, 190)}[x] + V(0, 0, 5)); yield me.wait(me.rnd.uniform(2, 5))
        me.t.put(me.sv, a + V(500, 0, 60)); yield me.wait(1); yield from fine_again(me, 'after standing in the way')


class team_fire(Only):
    """shoots at whoever is busy"""
    def can(self, me): return ['busy one'] if me.free and me.held and others(me, True) else []
    def do(self, me, x):
        m = me.rnd.choice(others(me, True)); yield from beside(me, m, 350); me.look(m.ch); yield from me.hold('LeftMouseButton', 1.0)


class sabotage(Only):
    """makes the thing somebody is using vanish under him"""
    weight = 4
    def can(self, me): return sorted({m.using for m in others(me) if m.using and m.thing and SL.is_valid(m.thing)}) if me.alive else []
    def do(self, me, x):
        v = next((m for m in others(me) if m.using == x and m.thing and SL.is_valid(m.thing)), None)
        if not v: return
        was = v.before; v.thing.destroy_actor(); ok = yield me.until(lambda: not v.alive or v.state()[1:3] == was[1:3] and v.state()[4] == was[4], 6)
        if not ok: me.bug('he stays stuck when the thing he uses is destroyed', x, now=v.state(), before=was)
        elif v.using == x: v.using = v.thing = None; me.s.users.pop(v.p, None)


class spam(Only):
    """puts down as many as he can, and then some"""
    weight = 3
    def can(self, me): return [c for c in ARGS['items'] if c not in STOCK] if me.free else []
    def do(self, me, x):
        inv = me.sv.get_component_by_class(unreal.InventoryComponent)
        for i in range(8):
            if not me.free: return
            if x not in me.bag(): me.t.call(inv, 'SpawnItems', ItemClass=me.t.cls(x), Amount=1); yield me.until(lambda: x in me.bag(), 1.5)
            if x not in me.bag(): break
            me.t.call(me.ch, 'EquipItem', InItem=me.bag()[x], bSkipUnequip=False); yield me.until(lambda: not me.free or path(me.held) == x, 3); me.turn(me.rnd.uniform(-180, 180), -20); yield from me.hold('LeftMouseButton', 1.2); yield me.wait(.2)
        yield me.wait(2); me.recheck(); yield from fine_again(me, 'after putting down many', x)


class care(Only):
    """works on a vehicle with what he holds while it stands, rolls, or goes"""
    def can(self, me): return ['standing', 'rolling', 'gone'] if me.free and me.held and me.near(unreal.BrickVehicle, 6000) else []
    def do(self, me, x):
        v = me.near(unreal.BrickVehicle, 6000)[0]; c = path(me.held); o, e = v.get_actor_bounds(True); g = trace(me.t.server, V(o.x - e.x - 90, o.y, o.z + 1500), V(o.x - e.x - 90, o.y, o.z - 3000))
        if not g: return          # it flies, or lies outside of the map
        me.t.put(me.sv, g + V(0, 0, 100)); yield me.wait(.5); me.look(V(o.x, o.y, o.z)); yield me.wait(.1); w = me.t.on_server(v); me.t.key('LeftMouseButton', me.p); yield me.wait(.8)
        if x == 'rolling' and w: me.t.push(w, V(500, 0, 50))
        if x == 'gone' and w and me.s.me[0].alive: w.destroy_actor()
        yield me.wait(2.2); me.t.key('LeftMouseButton', me.p, False); yield me.wait(1.5); me.recheck(); yield from fine_again(me, 'after working on a vehicle that was ' + x, c)


class ride(Only):
    """gets in with others, turns the vehicle over, runs it into the ground"""
    weight = 6
    def can(self, me): return ['flip', 'crash', 'spin'] if me.seated and me.alive else []
    def do(self, me, x):
        v = next(iter(me.near(unreal.BrickVehicle, 3000)), None); w = v and me.t.on_server(v)
        if not w: return
        me.t.push(w, V(0, 0, 700) if x != 'crash' else V(1800, 0, 100), V(250, 0, 0) if x == 'flip' else V(0, 0, 400) if x == 'spin' else None); yield me.wait(3)
        for k in ('R', 'LeftMouseButton', 'V'): yield from me.hold(k, .2)


class count(Only):
    """counts his things, swaps them about, counts again"""
    weight = 9
    def can(self, me): return ['bag'] if me.free and len(me.bag()) > 1 else []
    def do(self, me, x):
        n = lambda: collections.Counter({c: sum(q.amount for q in me.slots(me.sv) if path(q.item_ref.item) == c) for c in {path(q.item_ref.item) for q in me.slots(me.sv)} if c}); was = n()
        for _ in range(8):
            if not me.free: return
            i = me.rnd.choice(list(me.bag().values()) + ['None']); me.t.call(me.ch, 'EquipItem', InItem=i, bSkipUnequip=False); yield me.wait(me.rnd.choice([.05, .3, .9]))
        yield me.wait(1.5); now = n()
        if me.free and now != was:
            for c in set(was) | set(now):
                if was[c] != now[c]: me.bug('vanished while swapping' if now[c] < was[c] else 'became more while swapping', c, before=was[c], after=now[c])


class rejoin(Only):
    """his connection goes while he holds or uses something; he comes back"""
    weight = 2
    def can(self, me): return ['now'] if me.p > 0 and me.alive and ARGS.get('mode') != 'client' and not me.s.screen and time.time() - me.t.t0 > 15 and me.s.did['rejoin'] < 2 else []
    def do(self, me, x):
        c, old = me.using or path(me.held), me.host_pc; me.gone = True
        try:
            SL.execute_console_command(me.world, 'reconnect', me.pc)
            yield me.wait(1); ok = yield me.until(lambda: len(E_players()) > me.p and me.ch and me.host_pc and me.host_pc is not old and me.sv, 30)
        finally: me.gone = False; me.s.users.pop(me.p, None); me.using = me.thing = None; me.took = set()
        if not ok: me.bug('does not get back into the game', c); return
        yield me.wait(4)
        yield from fine_again(me, 'after coming back', c)


class die_busy(Only):
    """dies halfway through something"""
    weight = 4
    def can(self, me): return (['using'] if me.using else []) + (['LeftMouseButton', 'R'] if me.held else []) + (['V'] if me.bag() else []) + (['seated'] if me.seated else []) if me.alive else []
    def do(self, me, x):
        c = me.using or path(me.held)
        if len(x) < 2 or x[0] == 'L': me.t.key(x, me.p); yield me.wait(me.rnd.uniform(.05, .9))
        me.t.call(me.pc, 'KillCharacter'); yield me.until(lambda: not me.alive, 3)
        if len(x) < 2 or x[0] == 'L': me.t.key(x, me.p, False)
        yield from me.s.acts['back'].do(me, 'spot')
        if me.alive: yield me.wait(1); yield from fine_again(me, 'after dying while busy', c)


class explore(Only):
    """takes his things to odd places"""
    def can(self, me): return ['far away', 'steep', 'under a roof', 'high up', 'water'] if me.free else []
    def do(self, me, x):
        c = path(me.held); at = me.sv.get_actor_location(); go = None
        for _ in range(40):
            a, r = me.rnd.uniform(0, 6.283), me.rnd.uniform(1500, 60000 if x in ('far away', 'water') else 20000); q = at + V(r * math.cos(a), r * math.sin(a), 0); h = trace(me.t.server, q + V(0, 0, 8000), q + V(0, 0, -8000))
            if not h: continue
            s = trace(me.t.server, h + V(100, 0, 3000), h + V(100, 0, -3000)); lo = trace(me.t.server, h + V(0, 0, -60), h + V(0, 0, -900))
            if x == 'steep' and s and 40 < abs(s.z - h.z) < 140 or x == 'high up' or x == 'far away' and r > 25000 or x == 'water' and h.z < at.z - 400: go = h; break
            if x == 'under a roof' and lo and trace(me.t.server, lo + V(0, 0, 20), lo + V(0, 0, 200)): go = lo; break
        if not go: me.s.did['explore: found nothing ' + x] += 1; return
        me.t.put(me.sv, go + V(0, 0, 450 if x == 'high up' else 110)); yield me.wait(1.5 if x != 'high up' else .4)
        for k in ('LeftMouseButton', 'R'): yield from me.hold(k, .8); yield me.wait(.4)
        yield me.wait(2); me.recheck(); yield from fine_again(me, 'after being ' + x, c)
        if me.alive and not me.using: me.t.put(me.sv, me.s.base + V(me.rnd.uniform(-500, 500), me.rnd.uniform(-500, 500), 20)); yield me.wait(.5)


class team(Only):
    """changes sides with everything he has"""
    def can(self, me): return [k for k in range(1, 5) if self.exists(me, k)] if me.alive else []
    def exists(self, me, k):
        try: return bool(me.t.call(GS.get_game_state(me.t.server), 'DoesTeamExist', TeamId='(TeamID=%d)' % k))
        except Exception: return False          # the game lets nobody ask, or a map without teams
    def do(self, me, x):
        c = me.using or path(me.held); me.t.call(GS.get_game_mode(me.t.server), 'MovePlayerToTeam', PC=me.sv.get_controller(), TeamId='(TeamID=%d)' % x); yield me.wait(3)
        if me.alive: me.recheck(); yield from fine_again(me, 'after changing sides', c)


class inspect(Only):
    """does little and compares what every player sees"""
    weight = 10
    def can(self, me): return ['things', 'hands'] if me.alive and len(me.s.me) > 1 else []
    def look_round(self, me, x):
        out = set()
        for m in me.s.me:
            if not m.alive or m.p == 0: continue
            if x == 'hands':
                for o in me.s.me:
                    if o.alive and o.sv:
                        q = me.t.twin(o.sv, m.world); a, b = path(o.sv.get_current_item()), path(q.get_current_item()) if q else 'not there'
                        if q and a != b: out.add((o.p, m.p, a or b, '%s holds %s, player %d sees %s' % (o.p, short(a), m.p, short(b))))
            else:
                at = m.sv.get_actor_location()
                for c in ARGS['things']:
                    A, B = [[a.get_actor_location() for a in me.t.all(w, c) if not a.get_editor_property('hidden') and (a.get_actor_location() - at).length() < 4000] for w in (me.t.server, m.world)]
                    if len(A) != len(B): out.add((0, m.p, c, 'host has %d near him, player %d sees %d' % (len(A), m.p, len(B))))
                    elif any(min((a - b).length() for b in B) > 60 for a in A): out.add((0, m.p, c, 'player %d sees it in another place' % m.p))
        return out
    def do(self, me, x):
        a = self.look_round(me, x)
        for _ in range(3):          # only what stays wrong: a moment's difference is the connection
            if not a: break
            yield me.wait(1.2); a &= self.look_round(me, x)
        for o, p, c, s in a: me.bug('players see different things', c, what=s)
        yield me.wait(2)


KINDS = {'player': {}, 'hoarder': {'get': 3, 'take': 3, 'stow': 3, 'drop': 2, 'pick_up': 3}, 'gunner': {'use': 4, 'leave': 2, 'shoot': 2, 'enter': 2}, 'fiddler': {'keys': 4, 'window': 4, 'build': 3}, 'griefer': {'shoot': 3, 'die': 3, 'scrap': 4, 'enter': 2},
         # careless
         'masher': {'mash': 3, 'keys': 3}, 'quitter': {'cancel': 3, 'leave': 3, 'use': 2}, 'newbie': {'wrong': 3, 'keys': 2, 'window': 2}, 'afk': {'afk': 3, 'use': 3, 'leave': .2, 'enter': 2}, 'looper': {'again': 3, 'get': 2},
         # troublemakers
         'thief': {'grab': 3, 'pick_up': 4, 'use': 2}, 'shadow': {'copy': 4}, 'blocker': {'block': 3}, 'traitor': {'team_fire': 3, 'get': 2}, 'saboteur': {'sabotage': 3, 'scrap': 3}, 'spammer': {'spam': 4},
         # good at one thing
         'crew': {'use': 6, 'leave': .5, 'shoot': 3, 'work': 5}, 'medic': {'care': 3, 'enter': .3, 'get': 3, 'take': 2}, 'pilot': {'fly': 5, 'get': 2}, 'spotter': {'window': 5, 'mark': 5}, 'builder': {'build': 9, 'care': 2, 'enter': 2}, 'driver': {'enter': 9, 'drive': 3, 'ride': 2}, 'quartermaster': {'count': 3, 'get': 3, 'slot_key': 2, 'next_key': 2},
         # awkward
         'laggy': {}, 'rejoiner': {'rejoin': 5, 'use': 2, 'take': 2}, 'latecomer': {'late_join': 60, 'inspect': 1}, 'dead man': {'die_busy': 3, 'use': 2, 'get': 2}, 'explorer': {'explore': 3, 'walk': 2}, 'turncoat': {'team': 3, 'use': 2}, 'inspector': {'inspect': 3, 'walk': .3}}
PAIRS = [('thief', 'gunner'), ('thief', 'quartermaster'), ('saboteur', 'crew'), ('shadow', 'hoarder'), ('traitor', 'quitter'), ('blocker', 'crew'), ('inspector', 'rejoiner'), ('inspector', 'dead man'), ('driver', 'medic')]
MOODS = {'calm': (1.6, .5), 'normal': (1, 1), 'rushed': (.15, 1.5), 'panicking': (0, 4)}          # how long he waits between two things; how much more he likes to break off, press everything, die


def cast(n, seed, who):
    """who plays: as asked for ('thief', 'thief:panicking'), else a pair that gets in each other's way and others by lot"""
    r = random.Random('cast %s' % seed); L = [w.split(':') for w in who]; bad = [w for w in L if w[0] not in KINDS or len(w) > 1 and w[1] not in MOODS]
    if bad: raise Exception('no such player: %s. There are %s; moods %s' % (bad, list(KINDS), list(MOODS)))
    if not L and n > 1: L = [[k] for k in r.choice(PAIRS)]; r.shuffle(L)
    if not L: L = [['player']]
    rest = [k for k in KINDS if [k] not in L]; r.shuffle(rest); L += [[k] for k in rest[:max(0, n - len(L))]]; L = [(w[0], w[1] if len(w) > 1 else r.choice(list(MOODS))) for w in L[:n]]
    for only_client in ('laggy', 'rejoiner'):          # the host has no connection that could be bad
        if L[0][0] == only_client and n > 1: L[0], L[1] = L[1], L[0]
    for i in range(1, n):
        if L[i][0] == 'latecomer' and L[0][0] not in ('laggy', 'rejoiner'): L[0], L[i] = L[i], L[0]          # only the host's player can ask one more in
    return L


# ------------------------------------------------------------------------------------------------ the run
def E_players():
    return [(w, pc) for w in unreal.EditorLevelLibrary.get_pie_worlds(True) or [] for pc in GS.get_all_actors_of_class(w, unreal.PlayerController) if pc.is_local_player_controller()]


def likes(me, n, a):
    k = KINDS[me.kind].get(n, 1 if not getattr(a, 'only', False) or n in ARGS['do'] else 0)
    if n in ('cancel', 'mash', 'die_busy', 'keys'): k = k * MOODS[me.mood][1] or (.3 if me.mood == 'panicking' else 0)
    return k


def one_player(me, acts, end):
    """picks what he does next: what he likes and what nobody has tried after the last thing"""
    s = me.s
    while time.time() < end:
        can = []
        for n, a in acts.items():
            if not likes(me, n, a): continue
            for x in (a.can(me) if not ARGS['do'] or n in ARGS['do'] + ['back', 'leave', 'get_out', 'get'] else []):
                k = (me.last, n, short(x)); can.append((a.weight * likes(me, n, a) * (1 if k in s.seen else 4) / (1 + s.tried[(n, x)]) / (1 + .5 * s.did[n] / max(1, len(s.steps) / 10)), n, x, k))
        if not can: yield me.wait(.5); continue
        r = me.rnd.uniform(0, sum(c[0] for c in can))
        for w, n, x, k in can:
            r -= w
            if r <= 0: break
        s.seen.add(k); yield from step(me, acts, n, x); yield me.wait(me.rnd.choice([0, 0, .1, .5, 1.1]) * MOODS[me.mood][0])


def replay(me, acts, todo):
    """the given steps; one that cannot be done any more is left out"""
    for q in todo:
        a = acts[q['act']]; can = yield me.until(lambda: me.s.turn >= q['n'] and (q['act'] == 'get' or q['x'] in a.can(me)), 8)
        me.s.turn = max(me.s.turn, q['n'] + 1)
        if can: yield from step(me, acts, q['act'], q['x'])
        else: me.s.did['left out: ' + q['act']] += 1


def step(me, acts, n, x):
    s = me.s; me.step = q = {'i': len(s.steps), 'p': me.p, 'act': n, 'x': x, 's': round(time.time() - s.t.t0, 1)}; s.steps.append(q); s.write(step=q); s.did[n] += 1; s.tried[(n, x)] += 1
    me.doing = True
    try:
        yield from acts[n].do(me, x)
    except Exception as e:          # a player who died or a thing that went in the middle of a step is no bug of the mod
        s.own['%s: %s' % (n, traceback.format_exc().strip().splitlines()[-1][:200])] += 1; s.write(own=traceback.format_exc()[-700:])
    me.doing = False
    try:
        if me.pc.is_in_free_cam(): me.pc.exit_free_cam()          # the F key among the wild ones
    except Exception: pass
    for k in s.script_errors(): me.bug('script error', None, text=k)
    s.write(done=q['i']); me.last = n


def test(t):
    s = Swarm(t); s.t_simple = lambda v: v if v is None or isinstance(v, (bool, int, float, str)) else [s.t_simple(q) for q in v] if isinstance(v, (list, tuple, unreal.Array)) else path(v) if isinstance(v, unreal.Object) else str(v)[:200]
    n = ARGS['players']; todo = ARGS['steps']; acts = {k: v() for k, v in globals().items() if isinstance(v, type) and hasattr(v, 'can') and hasattr(v, 'do')}; rules = [v for k, v in globals().items() if k.startswith('rule_')]
    g = open_ground(t.server, t.on_server(t.pawn(0)).get_actor_location()); base = g + V(0, 0, 100)
    for p in range(n): t.put(t.on_server(t.pawn(p)), base + V(420 * math.cos(6.283 * p / n), 420 * math.sin(6.283 * p / n), 0) * (1 if n > 1 else 0))
    yield t.wait(1.5); s.script_errors()
    # which Blueprints of the mod can be used: put each one down once and see whether something with an interaction appears
    if not todo:
        for c in ARGS['maybe']:
            try:
                was = set(t.all(t.server, unreal.Actor)); t.spawn(c, base + V(0, 0, -95)); yield t.wait(.4); new = [a for a in t.all(t.server, unreal.Actor) if a not in was and not isinstance(a, unreal.PlayerController)]
                if any(a.get_component_by_class(unreal.InteractionComponent) for a in new): ARGS['things'].append(c)
                for a in new:
                    if is_mod(path(a)): a.destroy_actor()
            except Exception as e: s.own['trying %s: %s' % (short(c), e)] += 1
        s.script_errors()
    if ARGS['lag']: t.net(lag=ARGS['lag'], jitter=ARGS['lag'] // 4, loss=1)
    s.write(start={k: ARGS[k] for k in ('mod', 'seed', 'players', 'things', 'lag')}); end = time.time() + ARGS['seconds']; s.turn = 0; who = cast(n, ARGS['seed'], ARGS.get('who', [])); s.acts, s.base = acts, base; s.me = [Me(s, p, *who[p]) for p in range(n)]; s.write(who=who)
    for m in s.me:
        if m.kind == 'laggy' and m.p: t.net(lag=180, jitter=60, loss=4, player=m.p)
    todo = [dict(q, n=j) for j, q in enumerate(todo)]; gens = {m: [replay(m, acts, [q for q in todo if q['p'] == m.p]) if ARGS['steps'] else one_player(m, acts, end), None] for m in s.me}; diff = collections.Counter(); tick = 0
    while gens and time.time() < end + 25:
        for m, g in list(gens.items()):
            now, got = time.time(), None
            try:
                if g[1]:
                    kind, until, fn = g[1]
                    if kind == 'until':
                        got = bool(fn())
                        if not got and now < until: continue
                    elif now < until: continue
                g[1] = g[0].send(got if g[1] else None)
            except StopIteration: gens.pop(m)
            except Exception as e:
                s.own['%s: %s' % (m.step and m.step['act'], str(e)[:200])] += 1; g[1] = None
                gens[m] = [one_player(m, acts, end), None] if not ARGS['steps'] else g
                if ARGS['steps']: gens.pop(m)
        if time.time() - tick > 1:          # rules that hold all the time
            tick = time.time()
            for m in s.me:
                try:
                    if m.alive:
                        a, b = [sorted((path(q.item_ref.item) or q.item_ref.item_class.get_path_name(), q.amount) for q in m.slots(w)) for w in (m.ch, m.sv)]; diff[m.p] = diff[m.p] + 1 if a != b else 0
                        if diff[m.p] == 6: m.bug('the bag differs between host and player', None, only_player=[q for q in a if q not in b][:4], only_host=[q for q in b if q not in a][:4])
                        if m.sv.get_actor_location().z < base.z - 20000: m.bug('fell out of the world', None); t.put(m.sv, base)
                except Exception: pass
            for r in rules:
                try:
                    x = r(t)
                    if x is not True: s.me[0].bug(str(x), None)
                except Exception as e: s.own['%s: %s' % (r.__name__, e)] += 1
        yield t.wait(.01)
    D.pointer_end()
    json.dump({'steps': s.steps, 'found': s.found, 'did': dict(s.did), 'own': dict(s.own), 'who': ['%s:%s' % w for w in who], 'things': ARGS['things'], 'seen': sorted(map(list, s.seen))}, open(ARGS['journal'] + '.end', 'w'), default=str)
    for r in sorted({(f['rule'], short(f['class'])) for f in s.found}): t.check('%s: %s' % r, False)
    t.check('players did something', len(s.steps) > 0, len(s.steps))
