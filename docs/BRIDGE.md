# BRMKBridge

An editor plugin for the **Brick Rigs ModKit** (Unreal Engine 4.27) that
exposes to Python what 4.27 does not have: Blueprint graphs, the material graph,
synchronous capture and measurement, vertex data and convex collision, particles
and sound cues, since version **1.2** components on level actors, splines,
foliage, landscape splines and class layout diagnostics, and since **1.2.3-1.2.5**
particle streams and LODs, UMG widget trees, Play In Editor with window capture
and reading/writing any reflected property.

Plugin version: `1.2.5` (`BRMKBridge.uplugin`); `BRMKDiagTools.get_bridge_version()`
returns it together with the date and time the code was compiled, so an old DLL
can be told apart from a fresh one without checking file dates in the folder (a
relink-only build keeps the old stamp).

Built for **Brick Rigs Mod Kit 1.11.6** (UE 4.27.2, build id `1.0`); the DLL
in `Binaries/Win64` is ready to use, nothing to compile. It is the C++ half of
[BRMK tools for AI agents](https://kilivanchik.cc/Kilivanchik/brmk-claude-plugin): an MCP server that lets an AI agent drive the
open editor, where 12 of the 34 tools rely on this plugin. It is an editor-only
authoring tool and never ends up inside a cooked mod. Unofficial, not
affiliated with Fluppisoft.

- **Install the prebuilt plugin:** [Installation](#installation) below.
- **Full setup** (Mod Kit config, MCP server, any AI client):
  [docs/INSTALL.md](https://kilivanchik.cc/Kilivanchik/brmk-claude-plugin/src/branch/main/docs/INSTALL.md); or let an AI
  agent do it with
  [docs/AGENT_INSTALL_PROMPT.md](https://kilivanchik.cc/Kilivanchik/brmk-claude-plugin/src/branch/main/docs/AGENT_INSTALL_PROMPT.md).

The ModKit's Python cannot do this: 4.27 has neither `BlueprintEditorLibrary`
nor `KismetEditorUtilities`, and `UEdGraphPin` stopped being a `UObject` back in
4.16, so pins cannot be linked through reflection. The plugin opens this path.

## What appears in Python

```python
T = unreal.BRMKBlueprintTools

T.list_graphs(bp)                       # graph names
T.paste_nodes(bp, "EventGraph", t3d)    # paste nodes from T3D text
T.copy_nodes(bp, "EventGraph")          # export the graph back to T3D
T.add_variable(bp, name, pin_category, subcategory, default, is_array)
T.remove_variable(bp, name)
T.list_variables(bp)
T.add_function_graph(bp, name)
T.compile_blueprint(bp)                 # 0 compiled, 1 error, -1 no Blueprint
T.get_blueprint_status(bp)              # UpToDate | UpToDateWithWarnings | Error | Dirty
T.mark_modified(bp)
T.clear_graph(bp, "EventGraph")         # delete every node of the graph; returns how many

P = unreal.BRMKParticleTools
spec = unreal.BRMKBurstEmitterSpec()    # name, material, count, life_min/max,
                                        # size_min/max, speed_min/max, cone_half_angle,
                                        # gravity, rotation_rate, grow_per_second,
                                        # fade_fraction, drag, color, delay, velocity_aligned
ps = P.build_burst_system("/Mod/Particles", "P_Name", [spec, ...])
P.count_emitters(ps)                    # the only check available from Python
P.describe_emitters(ps)                 # ["Name:BurstCount", ...]
```

`clear_graph` is needed when the Blueprint is already placed in a level:
`paste_nodes` links only what it pastes, and a second node for the same event
does not compile. Emptying the graph and pasting again is the only way to
regenerate the logic without deleting the asset along with a thousand instances
and the joints that reference them.

```python
S = unreal.BRMKSoundTools
S.build_random_cue("/Mod/Sounds", "C_Name", [wave1, wave2], 0.9, 1.1, 0.6, 0.8)
S.count_cue_waves(cue)                  # how many WavePlayers came out
S.describe_cue(cue)                     # ["wave|pitchMin..Max|volMin..Max", ...]
```

`BRMKSoundTools` is needed for the same reason as particles: the `USoundCue`
graph is built by the editor template `ConstructSoundNode`, which is not exposed
to reflection, so a cue created from Python is empty. What gets built is
Modulator (pitch/volume spread) -> Random (no repeats in a row) ->
a WavePlayer per sample. **Trap:** `ChildNodes` must not be changed directly:
the node also has graph input pins, and `LinkGraphNodesFromSoundNodes` fails
the assertion `InputPins.Num() == ChildNodes.Num()` (SoundCueGraph.cpp:59),
which takes down the editor. Children are added by `InsertChildNode`, which
also creates the pin (and in the same call `USoundNodeRandom` keeps `Weights`
in sync).

`BRMKParticleTools` exists because `UParticleSystem::Emitters` is a protected
UPROPERTY: from Python a particle system can only be spawned, not built.
`build_burst_system` makes a sprite emitter on LOD 0 with the modules Required,
Spawn (one burst), Lifetime, Size, VelocityCone/Velocity,
AccelerationConstant, AccelerationDrag, Rotation(+Rate), SizeMultiplyLife,
ColorOverLife (alpha falls off over the last `fade_fraction` of the lifetime).
Units are uu and seconds; rotations/s are converted from degrees/s internally.

```python
M = unreal.BRMKMeshTools
M.set_convex_collisions(mesh, verts, hull_vert_counts, clear_existing=True)
M.count_convex_hulls(mesh)
M.count_convex_verts(mesh)

T.count_graph_links(bp, "EventGraph")   # how many links in the graph
T.add_component(bp, unreal.StaticMeshComponent, "Mesh", parent_variable_name="")

T.get_parent_class(bp)                  # -> unreal.Class or None
T.reparent_blueprint(bp, new_class)     # 0 = compiled clean
T.get_generated_super_class(bp)         # the ONLY proof that the reparent took
```

`BRMKMeshTools` exists because `FKConvexElem::VertexData` is a plain `UPROPERTY()`
without `BlueprintReadWrite`: from Python a convex hull exposes only
`Name/RestOffset/ContributeToMass`, and the points themselves cannot be set.
Boxes can be set, which is exactly why every non-rectangular shape used to be
reduced to boxes, and a box bridges over any gap. On the water trigger this cost
2074 m² of excess dry shore; with prisms over the 376 water faces the false
triggers dropped to 0 of 53. `SetConvexCollisions` takes the points of all hulls
as one array plus the point count of each hull, and after writing calls
`InvalidatePhysicsData` + `CreatePhysicsMeshes`: without that pair the renderer
shows the new shape while physics answers with the old one. **Volume is
deliberately missing:** `FKConvexElem::GetVolume` is not exported from the
ModKit's `Engine.dll` (LNK2019).

`count_graph_links` is the only check that catches a silently broken graph.
Pins in T3D are parsed token by token, and on an unknown token the parser drops
the REST of the line, which is where `DefaultValue` and `LinkedTo` are. All the
nodes land, `compile_blueprint` reports zero errors, and the graph does nothing.
Measured on the water splash: 0 links versus 132 in the graph written with the
correct pin format. Node count and a clean compile prove NOTHING.

`reparent_blueprint` changes the parent class from a script. Pure Python cannot
do it: `UBlueprint::ParentClass` is declared as a bare `UPROPERTY()`, and
`PropertyAccessUtil::CanSetPropertyValue` requires, in its very first check,
`CPF_Edit | CPF_BlueprintVisible | CPF_BlueprintAssignable` and returns
`PermissionDenied | AccessProtected`. In the stub `Intermediate/PythonStub/unreal.py`
the `Blueprint` class has no `parent_class` at all; `BlueprintEditorLibrary` is
UE5. The function repeats `FBlueprintEditor::ReparentBlueprint_NewParentChosen`
(`BlueprintEditor.cpp:3019`): `Modify` -> assignment -> an inlined
`EnsureBlueprintIsUpToDate` (`PurgeNullGraphs`,
`UpgradeCosmeticallyStaleBlueprint` and **three conform passes**, which are what
redirect calls, events and interfaces to the new parent) ->
`RefreshAllNodes` -> `MarkBlueprintAsModified` -> compile.

**The compile flag here is not a detail, it is the whole point.** The editor
sets `EBlueprintCompileOptions::UseDeltaSerializationDuringReinstancing`, and it
reaches `FCPFUOWriter` as `ArNoDelta = false`. Then reinstancing carries over
only the values the child overrode ITSELF (that is, the ones that differ from
the CDO of the OLD parent), and everything else stays as the NEW parent's
`CreateDefaultObject` produced it. Without the flag, delta is off, every
property is written, and the new parent's defaults are overwritten with the old
ones. So without it the reparent looks done, but nothing is inherited.

`get_generated_super_class` exists because of a trap that would have cost a
whole run: `ParentClass` is just a field of the asset. For a data-only Blueprint
with a native parent, `BlueprintCompilationManager.cpp:655` sets `bSkipCompile`,
the job drops to `SkeletonOnly`, and then neither reinstancing nor
`CompileClassLayout` runs: the field shows the new parent while `GeneratedClass`
stays on the old super. Zero errors, a clean log, nothing happened. That is why
`reparent_blueprint` checks the super itself after compiling, on a mismatch
calls `MarkBlueprintAsStructurallyModified` and compiles again, and if that did
not help either, returns `-4`.

Measured on CombatAdvanced: 70 sights in
`/CombatAdvanced/Bricks/FunctionalityBricks/cameras/Sights/` moved from
`/Script/BrickRigs.CameraBrickStaticInfo` to `CamerasParentClass_C`: 0 compile
errors, 0 super mismatches, 0 lost content references (import sets compared
before and after).

`add_component` closes a real gap in 4.27: `SubobjectDataSubsystem` is UE5,
and `SimpleConstructionScript` is not exposed to reflection. Without it the only
way to get a Blueprint with a mesh is to duplicate an existing one, and its
parent is inherited along with it. That is exactly how `BP_TL_WaterSplash`
became a child of `AStaticMeshActor`, which has `meta=(ChildCannotTick)`, so
`Event Tick` never fires in it at all and a timer had to be set up.

`add_variable` creates the variable **editable on instances** (it clears
`CPF_DisableEditOnInstance`, which `AddMemberVariable` sets by default).
Otherwise `actor.set_editor_property("MyVar", ...)` on a placed actor fails with
"cannot be edited on instances", and the script silently keeps the class
default; that is exactly how 1384 Timberlands props all got the same sound. The
`sub_category_object` parameter takes the class OBJECT:
`unreal.SoundBase.static_class()`, not `unreal.SoundBase`.

`paste_nodes` accepts the same text as an ordinary node copy in the editor, so
a graph is easy to generate from a script. Example: the ladder from the Mirage
mod: overlap event -> cast to `Character` -> movement component -> mode
`Flying` -> a chain of speed and braking settings. 14 nodes, entirely
generated by code.

## Blueprint functions WITH PARAMETERS

```python
T.add_function_graph(bp, "FN_Something")
T.add_function_input (bp, "FN_Something", "InSpeed", "float", None, "250.0")
T.add_function_input (bp, "FN_Something", "InActor", "object", unreal.Actor.static_class())
T.add_function_input (bp, "FN_Something", "InNames", "name", None, "", True)   # array
T.add_function_output(bp, "FN_Something", "OutOk", "bool")
T.add_function_output(bp, "FN_Something", "OutWhere", "struct", unreal.Vector.static_struct())
T.add_function_local (bp, "FN_Something", "Tmp", "float", None, "0.0")
T.set_function_flags (bp, "FN_Something", bPure, bConst)
T.list_function_parameters(bp, "FN_Something")   # ["in|InSpeed|float", "out|OutOk|bool", ...]
```

**Why.** `add_function_graph` on its own creates a graph with nothing but the
entry node and NOT A SINGLE PIN: `CreateFunctionGraphTerminators` with a
`nullptr` class makes a `UK2Node_FunctionEntry` and stops there
(`EdGraphSchema_K2.cpp:3080-3168`). In 4.27 parameters are added only by
`UK2Node_EditablePinBase::CreateUserDefinedPin`, which the editor calls from the
Details panel, and a script had no way to reach it.

The consequence was STRUCTURAL, not stylistic: if a function cannot take an
argument, all the logic stays in the Event Graph as one sprawling canvas. That
is where graphs with wires running right to left across half the screen come
from.

**THE PIN DIRECTION IS INVERTED HERE**, and it is easy to get wrong: a function
input is created as an `EGPD_Output` pin on the ENTRY node, because data flows
out of it into the graph; an output, as an `EGPD_Input` pin on the RESULT node.
The editor does the same (`BlueprintDetailsCustomization.cpp:5118` and `:5211`).
An empty graph has no result node at all; `FindOrCreateFunctionResultNode`
creates it.

Local variables are no small thing here: until now the project kept MEMBER
variables in the role of locals (`SwapLinVel`/`SwapAngVel` exist only to carry
a velocity across four nodes), and every one of them stayed in the public
interface for good.

Measured on `/FlatOut/_Scratch/BP_BridgeFnTest`: three inputs (including an
array and an object with a class), two outputs (including a struct), a local
variable, `const`: 0 compile errors. Verified in TWO independent ways:
`list_function_parameters` returned all six, and `copy_nodes` → T3D showed five
`CustomProperties UserDefinedPin` lines with the same names. A clean compile
proves nothing here: on T3D pins it has already lied once (0 links with
0 errors).

## `BRMKMaterialTools` — the material graph without iterating over all objects

```python
M = unreal.BRMKMaterialTools
M.get_blend_mode(mi)          # works ON AN INSTANCE
M.get_shading_models(mi); M.is_two_sided(mi); M.get_base_material(mi)
M.list_expressions(mat); M.list_parameters(mat); M.find_parameter(mat, "Name")
ins, names = M.get_expression_inputs(node)
M.get_property_input(mat, 0)  # 0 = MP_BaseColor
M.describe_expression(node)
```

`UMaterial::Expressions` is not reachable through reflection, and the
workaround was `unreal.ObjectIterator()` over ALL objects in the project,
matching the owner path. It is not only slow but also INCOMPLETE: on the grass
master material the iteration found 697 nodes, while the real count is **824**.
One hundred twenty-seven nodes were invisible, and nobody knew.

`get_blend_mode` exists separately because `MaterialInstanceConstant` has NO
`blend_mode` property: it lives on the master, and an instance can only
override it. Reading it from an instance throws an exception, and in a level
check with a single outer `try/except` that exception killed every following
section: the track reported "not built" with an EMPTY error list.

## `BRMKViewportTools` — capture and measurement without a queue

```python
V = unreal.BRMKViewportTools
V.get_viewport_size()                                  # "1392x913"
V.capture_to_file(r"C:\absolute.png", True)            # SYNCHRONOUS
n, mean, p10, p50, p90 = V.measure_regions([x0,y0,x1,y1, ...], redraw)
n, mask_stats, rest_stats = V.measure_against(png, threshold, redraw)
```

`AutomationLibrary.take_high_res_screenshot` only QUEUES a request: the file
appears a few frames later or never, and the call reports success either way.
Two requests in one call: the second cancels the first, so a "before/after"
pair cannot be taken in one script. `FViewport::ReadPixels` is synchronous.
Calibrating one material took about twenty-five rounds of
"queue → poll the file → PIL"; now it is one call.

`measure_against` does the mask trick inside the engine: take a frame with the
object hidden, then with it shown; the difference is the object. **There must
be ONE mask for all variants**: when the object gets brighter, the threshold
also catches its dim edges, the mask grows, and the mean over it stays flat
even though there is a change. That is how three measurements in a row gave a
false "no difference".

## `BRMKMeshTools` — reading vertex data

```python
T.get_num_triangles(mesh, 0); T.get_num_vertices(mesh, 0)
T.get_vertex_colors(mesh, 0, stride); T.get_vertex_positions(mesh, 0, stride)
T.get_vertex_color_stats(mesh, 0)   # [n, mean, p01, p50, p99, min, max]
```

**Encoding trap.** The color is stored as `FColor`, i.e. eight bits in sRGB:
a value written as linear reads back encoded. Measured on grass: p99 = 0.5882
in the source, 0.791 read back, and that is exactly
`sRGB(0.5882) = 1.055·0.5882^(1/2.4) − 0.055 = 0.7907`. It looks like a bug in
the function, but it is the encoding.

The price of not having these three calls was this: the question "what is baked
into the grass vertex color" was answered by parsing a four-megabyte
intermediate JSON and correlating it with a raster, because a mesh sitting in
the level could not simply be asked.

## New in 1.2: actors, splines, foliage, landscape, diagnostics

Built and **verified with the live editor on 2026-09-15** (`Tests/smoke_bridge.py`,
`Tests/smoke_landscape.py` + `_phase2.py`; reports alongside). What exactly was
verified: an empty actor and an instance component (`DefaultSceneRoot|Instance`,
`Spline|SplineComponent|Instance`), a 3-point spline 2266 uu long,
2 spline meshes with collision (a ray from above hits `Spline_SM001`),
5 samples along it, `clear_spline_meshes` → 0 left; foliage: 5 explicit + 20
painted by tracing (all 20 on the floor, z = 0.0; independent check
`FoliageStatistics.foliage_overlapping_box_count` = 20) + 8 along the spline,
20 removed in a box; after saving and reloading the level, the components,
the 3 spline points and the foliage instances are in place. Landscape (a copy
of Raceway with 58 control points of its own): +3 points / +2 segments /
+2 `USplineMeshComponent`, `apply_splines` into an edit layer (rc=1) raised the
terrain center by +300.8 cm against a target of +300 after 8 s,
`delete_control_points` removed exactly its own 5 objects (back to 58/55).
On 2026-09-24 the bridge was relinked against ModKit 1.11.6 and passed the
smoke test there; class layouts are unchanged from 1.10.7
(`check_class_layouts()` reports the same 15 known differences from stock
UE 4.27). Everything below was read in the `Public/*.h` headers and the
`Private/*.cpp` code. The shared conventions are the same:
static `UFUNCTION`s on `UBlueprintFunctionLibrary`, Python names are
snake_case, **output parameters come back as a return tuple**. Every
mutating function opens an `FScopedTransaction`, so Ctrl+Z in the editor
(or `ue_undo` from MCP) undoes it; in a commandlet the transaction is a no-op.

### `BRMKActorTools` — components on placed actors, and splines

```python
A = unreal.BRMKActorTools
a = A.spawn_empty_actor(transform, "Label", static_root=True, level=None)
c = A.add_instance_component(actor, unreal.SplineComponent, "Spline", attach_to,
                             relative_transform, inherit_mobility=True,
                             unreal.ComponentMobility.STATIC, rerun_construction_scripts=True)
A.remove_component_by_name(actor, "Spline")     # Instance only; SCS, native and DefaultSceneRoot are refused
A.find_component_by_name(actor, "Spline")
n, comps, info, world = A.list_components(actor)  # info[i] = "Name|Class|CreationMethod|AttachParent"
A.destroy_actors([a1, a2])                      # EditorDestroyActor; full editor only

A.set_spline_points(spline, [unreal.Vector(...), ...], world_space=True, closed_loop=False, mark_edited=True)
spec = unreal.BRMKSplineMeshSpec()              # mesh, material_override, forward_axis, scale (Vector2D),
                                                # roll_degrees, up_dir, collision_profile, mobility,
                                                # piece_length, tag, smooth_interp_roll_scale
n, meshes = A.build_spline_meshes(spline, spec)
A.clear_spline_meshes(spline, tag="None", only_attached_to_spline=True)
xfs = A.sample_spline(spline, step, start, lateral, jitter_along, jitter_lateral,
                      jitter_yaw_deg, scale_min, scale_max, seed, local=False)
A.describe_spline(spline)                       # "points|length|closed"
```

Why: Python in 4.27 cannot add a component to an actor that is ALREADY in the
level: `unreal.Actor` has no `add_component` (`SubobjectDataSubsystem` is UE5),
and a component made with `NewObject` is not registered and does not get into
`InstanceComponents`, so it disappears on save (measured on the Timberlands
grass HISM). `USplineComponent` and `USplineMeshComponent` are fully scriptable
on their own; all that was missing was "put it on this actor".
`BRMKBlueprintTools.add_component` covers Blueprint assets; this library covers
level actors.

`add_instance_component` repeats the actor-instance branch of
`SSCSEditor::AddNewComponent`: `Modify` → `NewObject(RF_Transactional)` →
mobility → attach → `AddInstanceComponent` → `OnComponentCreated` →
`RegisterComponent`. Mobility is matched to the parent BEFORE attaching, because
`AttachToComponent` refuses a Static child under a Movable parent and only
writes to the log. `list_components` is the only place where `CreationMethod`
is visible from Python.

`spawn_empty_actor` goes through `UWorld::SpawnActor`, not through the viewport
placement stack, so it also works under `-run=pythonscript`, where
`EditorLevelLibrary.spawn_actor_from_class` crashes the editor.

`set_spline_points` sets `bSplineHasBeenEdited` so that the Blueprint's
construction script does not reset the points. `build_spline_meshes` attaches
the meshes to the spline with an **identity** relative transform, so
spline-local coordinates equal mesh-local ones; a tag in `ComponentTags` lets
`clear_spline_meshes` remove only its own meshes. `sample_spline` is
deterministic for a given `seed`; its result feeds
`BRMKFoliageTools.add_instances_from_transforms` or `hism.add_instances`.

### `BRMKFoliageTools` — editor foliage

```python
F = unreal.BRMKFoliageTools
ifa = F.get_foliage_actor(world, create=True)         # world None = the editor world
F.list_foliage_types(ifa)                             # ["TypePath|SourceMeshPath|InstanceCount|Initialized", ...]
F.get_foliage_types(ifa)
F.get_instance_count(ifa, ftype)                      # -1 if the actor does not have that type
ft = F.create_foliage_type_asset("/Game/Foliage", "FT_Pine", mesh)   # find-or-create, a SAVED asset
F.add_foliage_type(ifa, ft)                           # idempotent; returns the key object
F.add_instances_from_transforms(ifa, ft, [transform, ...], refresh=True)
F.add_instances_by_trace(world, ft, [point, ...], trace_up=10000, trace_down=200000,
                         allow_landscape=True, allow_static_mesh=True, allow_bsp=False,
                         allow_foliage=False, check_radius=True, seed=0, refresh=True)
F.add_instances_from_actors(ifa, ft, [actor, ...], use_mesh_component=True, destroy_actors=False, refresh=True)
F.get_instance_transforms(ifa, ft, box, use_box=False)
F.remove_instances_in_box(ifa, ft, box)
F.remove_all_instances(ifa, ft, remove_type=False)
F.run_procedural_foliage(volume.get_editor_property("procedural_component"), remove_existing=True)
F.refresh_foliage(ifa, ftype_or_None)                 # synchronous rebuild of the HISM tree
```

Why: in 4.27 `unreal.InstancedFoliageActor` has no functions at all, so a script
can neither add, read nor remove an instance. A HISM on a Blueprint actor is no
substitute: there is no per-type culling and no placement rules, and
`consolidate_assets` wipes it out. Real foliage is one `AInstancedFoliageActor`
per level with one HISM per `UFoliageType`; it is saved with the map and
rendered in the shipped game (the class names are present in
`BrickRigsSteam-Win64-Shipping.exe`).

**Every change goes through `FFoliageInfo` in `Foliage.dll`, never through the
HISM directly:** the ModKit added a `BodyIndex` parameter to
`UInstancedStaticMeshComponent::AddInstance`, and the `UPrimitiveComponent`
vtable is shifted. The exports of `Foliage.dll` in the ModKit match stock
completely (374/374), which is why linking against it is safe.

`create_foliage_type_asset` assigns the mesh through the editor's
property-change path (bounds, guid, notifying the loaded foliage actors) and
never does rename-and-recreate: an actor keyed on the old object would lose all
its instances on load. `add_foliage_type` is used instead of `AddMesh()`: that
one is not idempotent, and on a second call a `check()` takes down the editor.

`add_instances_by_trace` is the same as the Foliage mode brush: a
`FoliageTrace` with a surface filter, then `FPotentialInstance::PlaceInstance`
(align to normal, random yaw and scale, Z offset, the type's height, slope and
radius rules, collision check). The instance goes into the foliage actor **of
the level that owns the surface that was hit** (`Base->GetComponentLevel()`).
Vertex color masks and landscape layer weights are **not reproduced**: types
that rely on them are placed without that filter. The log gets `N placed,
M without surface, K rejected by type rules`. `add_instances_from_actors` takes
the transform from the first `StaticMeshComponent`, because in
`BP_BreakableProp` the mesh sits at 90° from the root; `destroy_actors` works
only in the full editor.

### `BRMKLandscapeTools` — landscape splines

```python
L = unreal.BRMKLandscapeTools
proxies = L.find_landscape_proxies()                    # the landscape and its streaming proxies
L.get_or_create_splines_component(proxy)
spec = unreal.BRMKLandscapeMeshSpec()                   # mesh, scale, forward_axis, up_axis,
                                                        # scale_to_width, center_h, center_adjust, material_overrides
cps = L.add_spline(proxy, [unreal.Vector(...), ...], [spec, ...], half_width=200, side_falloff=200,
                   end_falloff=200, layer_name="None", raise_terrain=True, lower_terrain=True,
                   closed_loop=False, update_collision=True)
L.get_control_points(proxy); L.get_segments(proxy)
L.count_control_points(proxy); L.count_segments(proxy)
L.delete_control_points(proxy, cps)                    # only YOUR OWN points + their segments (Raceway has 58 of its own!)
L.delete_all_splines(proxy)                             # ALL splines of the map; terrain already applied on a classic landscape is NOT restored
rc = L.apply_splines(proxy, edit_layer_name="None")     # 0 synchronous (classic, one-way); 1 queued to the layer;
                                                        # -2 no LandscapeInfo, -3 no splines, -4 no layer, -5 apply failed
L.has_layers_content(proxy); L.is_landscape_up_to_date(proxy)
L.ensure_splines_reserved_layer(proxy, "Splines")       # edit layers only: layer index or -1
L.has_layer_info(proxy, "Road")                         # whether a layer info with this name is assigned
z = L.get_height_at_location(proxy, unreal.Vector(x, y, 0))   # bool + one out: Python returns the value or None (outside the landscape)
L.show_spline_editor_mesh(proxy, True)
```

Why: Python in 4.27 sees one method on `ULandscapeSplinesComponent` and cannot
create either a control point or a segment: the arrays are protected with
friend access, and the editor's spline tool (`FLandscapeToolSplines`) is local
to `LandscapeEditor`. Everything needed is reachable from the runtime module
`Landscape`, whose exports in the ModKit match stock 4.27 completely
(1036/1036). `add_spline` builds points and segments the same way as
`FLandscapeToolSplines::AddControlPoint/AddSegment`; `layer_name` paints a
weight layer only when the landscape has a layer info with that name
(`has_layer_info`).

On a classic landscape `apply_splines` is `ULandscapeInfo::ApplySplines`,
synchronous and **one-way**; on a landscape with edit layers it is
`UpdateLandscapeSplines` into the reserved layer (otherwise the named one,
otherwise the first), resolved over the following ticks
(`is_landscape_up_to_date`). The reserved layer (`ensure_splines_reserved_layer`)
makes a repeated apply a replacement rather than an accumulation.
`FLandscapeSplineMeshEntry` is not a `BlueprintType`, so UHT rejects it in a
signature; hence the mirror `FBRMKLandscapeMeshSpec`.

**Measured on the live editor:** in the ModKit `FBodyInstance` is 80 bytes
larger (400 → 480), so `ULandscapeSplineControlPoint` is 784 → 864 and
`ULandscapeSplineSegment` 728 → 880, and `FLandscapeSplineSegmentConnection` is
**56 bytes instead of 24** (Fluppisoft extended the connection struct). That is
why no field of a point or segment is written by offset: all go through
`FProperty` (`Location`, `Width`, `ConnectedSegments`, `Connections[i].ControlPoint /
SocketName / TangentLen`, `SplineMeshes` through `FScriptArrayHelper`). The first
version, with a direct write to `Connections`, would have been silent memory
corruption; it was stopped by a struct size check, which now remains as a
safeguard for `FLandscapeSplineConnection` (the only one copied by value). From
Python, point properties (`width`, `location`...) **cannot be read**
("protected and cannot be read") because they are `EditAnywhere` without
`BlueprintReadWrite`; keep what `add_spline` returned and ask C++.

ABI in this file: `ULandscapeSplineControlPoint` / `Segment` are direct
subclasses of `UObject`, so their editor virtuals (`UpdateSplinePoints`,
`AutoCalcRotation`) are called through the vtable: they are `MinimalAPI` and not
exported, but the `CoreUObject` vtable is unchanged in the ModKit.
`ULandscapeSplinesComponent` is a subclass of `UPrimitiveComponent` with a
shifted vtable: none of its virtuals are called, and the protected arrays are
read through reflection. `ALandscapeProxy` is an `AActor`: no unqualified
virtuals (`GetLandscapeActor`, `HasLayersContent`), no member reads by offset
(`SplineComponent` through reflection, `LandscapeActor` through `ULandscapeInfo`).

### `BRMKDiagTools` — class layout probes

```python
D = unreal.BRMKDiagTools
D.check_class_layouts()          # ["Class|compiled|runtime|OK" or "...|MISMATCH", ..., "MISMATCHES|n"]
D.count_layout_mismatches()      # 15 on ModKit 1.10.7 and 1.11.6, all expected (FBodyInstance grew); see below
D.get_property_offset(unreal.Actor.static_class(), "RootComponent")   # offset in bytes, or -1
D.get_bridge_version()           # "BRMKBridge 1.2.5 built <compile date> <time>"
D.list_bridge_libraries()        # every BRMK* class in the editor with its function count
```

Why: the ModKit is a licensee build of 4.27 whose `Engine` module differs from
stock by roughly a hundred exports, and among the differences are new virtual
functions. A virtual added in the middle of a class shifts every following
vtable slot; a member added anywhere shifts every following offset. Code
compiled against the stock headers reads the wrong field or jumps into the
wrong function, and the failure is an access violation with no message, or
silently wrong data.

The probe cannot prove that the vtable is intact, but comparing the class SIZE
is cheap: `sizeof(T)` baked into the DLL versus
`UStruct::GetStructureSize()` of the same `UClass` in the live editor. Equal
sizes make an added member unlikely; a mismatch is proof that reading members
of that class from the plugin is unsafe. 30 classes are probed (from `UObject`
and `AActor` to `ALandscape`, `UFoliageType`, `UBlueprint`) and 4 structs
(`FHitResult`, `FBodyInstance`, `FTransform`, `FWorldContext`). **Run
`check_class_layouts()` after every rebuild**, and read the answer before
trusting any inline accessor. From MCP this is `ue_diag`.

On ModKit 1.10.7 and 1.11.6 the result is 15 mismatches, all of them classes
that contain an `FBodyInstance` (400 bytes in stock, 480 in the ModKit). They
are expected: the plugin never reads their members by offset. What must be
`OK` are `FHitResult`, `FWorldContext`, `FTransform`, `UObject`, `AActor`,
`UActorComponent` and `USceneComponent`; `ue_diag` reports `ok: false` only if
one of those differs.

## New in 1.2.3 - 1.2.5: particles, widget trees, Play In Editor, any property

All of it was built for, and verified on, the FlatOut 2 port (nitro HUD,
exhaust flames, ambient effects) in the live editor on 2026-10-07/08.

### `BRMKParticleTools` (1.2.3) — streams, rings, distance LODs

```python
s = unreal.BRMKBurstEmitterSpec()
s.cone_half_angle = 7.0        # DEGREES since 1.2.3 (was raw Cascade units: every cone was a sphere)
s.spawn_rate = 160.0           # > 0: an endless stream instead of one burst (count is ignored)
s.accel_min, s.accel_max       # random constant acceleration in local space (wind drift)
s.location_min, s.location_max # spawn anywhere inside a local box
s.ring_radius_min/max, ring_thickness, ring_upper_half   # ring spawn in local XZ
s.velocity_world_space = True  # cone around WORLD +Z
s.max_draw_count = 64
P = unreal.BRMKParticleTools
P.set_distance_lods(ps, [0, 3000, 8000], [1.0, 0.5, 0.0])   # like Cascade's "Add LOD"; rerun does not stack
P.describe_lods(ps)            # "LODs:3 method:..." then "Emitter:rate0,rate1,..."
```

### `BRMKWidgetTools` (1.2.4) — UMG widget blueprints

Python 4.27 cannot see `UWidgetBlueprint::WidgetTree`, so a widget blueprint
made from a script is empty and stays empty.

```python
W = unreal.BRMKWidgetTools
W.ensure_canvas_root(wbp)                     # root CanvasPanel; "" if another root exists
W.add_image(wbp, "Bar", material_or_texture,
            anchor_min, anchor_max, alignment, position, size, z, is_variable)   # replaces, compiles
W.remove_widget(wbp, "Bar")
W.describe_widget_tree(wbp)                   # "Name|Class|Parent|anchors|alignment|position|size|z|brush"
```

In a graph, `GetWidgetFromName` is not BlueprintCallable in 4.27: cast the
created widget to its class and read the variable (`is_variable=True`).
`UMG` and `UMGEditor` are new link dependencies (in `Build.cs` and in
`MODULES` of `make_implibs.py`).

### `BRMKViewportTools` (1.2.5) — Play In Editor from a script

```python
V = unreal.BRMKViewportTools
V.request_play_in_editor()                     # PIE in a NEW window; starts on the next editor tick
unreal.EditorLevelLibrary.get_game_world()     # ... so check for it in a LATER call
V.capture_window_to_file("Preview", r"C:\pie.png")   # "650x514", or None on failure
unreal.EditorLevelLibrary.editor_end_play()
```

Python can start only Simulate, which has no player controller: a HUD widget,
input, the player's camera and Brick Rigs' own menus could not be tested from
a script at all. `request_play_in_editor` is the toolbar Play. Without a
destination viewport the engine opens a new window, which avoids one more
module (LevelEditor) and its import library.

`capture_to_file` reads the scene viewport, where UMG never appears: Slate
draws widgets on top of it in the window. `capture_window_to_file` takes the
whole Slate window (`FSlateApplication::TakeScreenshot`) found by title, so
the HUD is in the picture. The PIE window is titled "Brick Rigs Preview
[NetMode: Standalone] ...". Both functions use only Slate and exported
`UEditorEngine` functions: `PlayWorld` and `PlaySessionRequest` are
`UEditorEngine` members, and member offsets of engine classes are exactly what
this plugin must not trust in the Mod Kit (see the ABI rules). Whether a
session already runs is checked from Python.

Verified: PIE starts with `BrickPlayerController` and `BP_BrickCharacter_C`;
the capture shows the chat, the input help and a mod's HUD; the vehicle browser
(`open_vehicle_browser(None)`) and the pause menu (`WindowManagerWidget.
set_menu_open`) can be opened and photographed from a script.

A Python detail that bites here: a `bool` UFUNCTION with an out parameter comes
back as the out value alone, or `None` when the function returned false - not
as a `(bool, value)` tuple.

### `BRMKDiagTools` (1.2.5) — any property as text

```python
D = unreal.BRMKDiagTools
uis = unreal.find_object(None, "/Script/Engine.Default__UserInterfaceSettings")
D.get_property_text(uis, "ApplicationScale")          # "1.000000", or None
D.set_property_text(uis, "ApplicationScale", "1.5")   # True; in memory only
```

Classes that are not BlueprintType reach Python as a bare `Object` with no
properties, and `config`/`EditAnywhere`-only properties are not scriptable at
all. `UserInterfaceSettings.ApplicationScale` is both: it is the value behind
Brick Rigs' UI scale slider (the game saves it to `Engine.ini`), and the engine
multiplies the DPI scale of everything in the game viewport by it. The two
functions go through `FindFProperty` and `ExportTextItem`/`ImportText`,
wrapped in `PreEditChange`/`PostEditChangeProperty` like a Details panel edit.
They never read a member by offset.

## Python traps caught during the live verification of 1.2

* **Struct constructors take no arguments.** `unreal.FloatInterval(0.5, 1.5)`
  and `unreal.Int32Interval(1, 2)` give `TypeError: call() takes at most 0
  arguments`; the right way is `iv = unreal.FloatInterval(); iv.set_editor_property("min", 0.5)`.
  `unreal.Box(min, max)`, on the other hand, works.
* **`bool` + one out parameter** returns JUST the value or `None`, not a
  tuple (`get_height_at_location`, like `get_level_viewport_camera_info`).
* `EditorAssetLibrary.duplicate_asset` returns `None` for a map; a level copy
  is made with `EditorLoadingAndSavingUtils.save_map(world, new_path)`.
* `EditorLevelLibrary.new_level` on an existing path returns `False` and does
  nothing; load the level and clear it instead.
* `destroy_actor` does not remove the `InstancedFoliageActor`: instances survive
  a "cleanup" of the level; remove them with `remove_all_instances`.

## Known issue: `Assertion failed: Count>0` (not idle, not the bridge)

Three times in one day (21:02, 21:10, 21:24) the editor died with
`Assertion failed: Count>0 [UnrealType.h:3302]` in
`FScriptArrayHelper::AddUninitializedValues`, stack through `python37.dll` and
`BrickRigsModKitSteam-PythonScriptPlugin.dll`, 8 min, 18 s and 6 min after the
last Python command in the log, so it looked like a crash while idle. The
same assertion is in an editor log from 2026-08-29, one day before BRMKBridge
existed.

The cause, found on 2026-09-25: Python code that adds an empty sequence to an
`unreal.Array`. `arr + []`, `arr += []` and `arr.extend([])` all go through
`FPyWrapperArray::ConcatInplace` (PythonScriptPlugin, `PyWrapperArray.cpp`),
which calls `FScriptArrayHelper::AddValues(0)` without a check, and
`AddUninitializedValues` has `check(Count>0)`. Reproduced on purpose:
`unreal.Array(int) + []` kills the editor, while `list(a) + []` and an
`unreal.Array` plus a non-empty list are fine. The crashing command never
logs anything or answers, which is why the log looked idle; the stack shows
Python code running on the game thread, called from the Python plugin, which
is where remote commands run. On 2026-09-25 the culprit was a helper script
that added the results of `get_dirty_content_packages()` and
`get_dirty_map_packages()` when both were empty.

Rule: convert first, `list(a) + list(b)`. Dumps of the 2026-09-15 crashes:
`Saved/Logs/unreal-v0-2026.09.15-*.dmp`.

## Defects fixed after a code review

Three things the code did differently from what it promised. None of them
produced an error, which is exactly why they lived so long.

### `add_function_graph` silently ate an existing function

On a name collision `CreateNewGraph` **does not refuse**. `BlueprintEditorUtils.cpp:2318`
finds the existing graph, fires an `ensureMsgf` (which does not exist in
Shipping at all) and **renames the old one out of the way**:
`ExistingGraph->Rename(nullptr, ...)`. The graph stays in `FunctionGraphs` under
an autogenerated name, and `FindGraph` now returns the new, empty one. All the
logic of the old function disappears, with no message anywhere.

The editor does not do this: before creating, it calls `FindUniqueKismetName`
(`BlueprintEditor.cpp:8246`). But making the name unique would be the wrong cure
here: the pipeline reruns the same chain, and the second call is expected to
return the same function, not `FN_Something_1`. So the call became
**idempotent**: it returns the existing graph and creates nothing. To
regenerate the contents: `clear_graph` + `paste_nodes`.

Regression test on `/FlatOut/_Scratch/BP_BridgeRegression`: four parameters
before the repeated call, the same four after, 3 graphs and 3 graphs; no orphan
appears.

### `compile_blueprint` promised an error count but returned 0/1

The comment said "Returns the number of errors reported", the code said
`Status == BS_Error ? 1 : 0`. The engine does not return a count at all. The
description has been fixed.

Something else was worse: **warnings are invisible in that number**. A Blueprint
with the status `BS_UpToDateWithWarnings` (an unlinked pin, an unreachable node)
counted as a clean success. That is why `get_blueprint_status(bp)` was added; it
returns the status as a string: `UpToDate`, `UpToDateWithWarnings`, `Error`,
`Dirty`.

### `paste_nodes` returned `-2`, and this was documented nowhere

The code returns `-2` when the schema refused to accept the text
(`CanImportNodesFromText`), but neither the header, nor the README, nor the
Python stub mentioned it. A schema refusal is easy to read as "zero nodes
pasted", yet that is an entirely different cause, and it has to be looked for
somewhere else.

## A TRAP shared by the entire new API

**C++ output parameters arrive in Python as a RETURN TUPLE, not as
arguments.**

```python
n, mean, p10, p50, p90 = V.measure_regions(rects, False)    # correct
V.measure_regions(rects, False, mean, p10, p50, p90)        # TypeError
```

When reading a C++ signature, mentally move every `Out*` into the result.

## Installation

The prebuilt DLL targets Brick Rigs Mod Kit **1.11.6** (UE 4.27.2, build id
`1.0` in `Binaries/Win64/BrickRigsModKitSteam.modules`). `<BrickRigs>` below
is the Mod Kit project folder, the one with `BrickRigs.uproject`.

1. Close the editor.
2. Put this repository into the project's plugins folder, so that
   `<BrickRigs>/Plugins/BRMKBridge/BRMKBridge.uplugin` exists:
   ```
   git clone https://kilivanchik.cc/Kilivanchik/BRMKBridge.git "<BrickRigs>/Plugins/BRMKBridge"
   ```
   Without Git: download
   <https://kilivanchik.cc/Kilivanchik/BRMKBridge/archive/main.zip>, extract it
   and rename the extracted folder to `BRMKBridge`.
3. In `<BrickRigs>/BrickRigs.uproject`, the `"Plugins"` list must contain
   `{"Name": "BRMKBridge", "Enabled": true}` and
   `{"Name": "PythonScriptPlugin", "Enabled": true}` (the stock 1.11.6 project
   enables neither). **Trap:** on seeing the plugin folder without binaries,
   the editor itself writes `"Enabled": false`, and from then on the plugin is
   not even scanned. It must be `true`.
4. Start the editor. Sign of success in `<BrickRigs>/Saved/Logs/BrickRigs.log`:
   `LogPluginManager: Mounting plugin BRMKBridge`. In the editor's Python,
   `unreal.BRMKDiagTools.get_bridge_version()` returns the version.

To drive the editor from an AI agent you also need Python remote execution and
the MCP server: see [docs/INSTALL.md](https://kilivanchik.cc/Kilivanchik/brmk-claude-plugin/src/branch/main/docs/INSTALL.md) of
brmk-claude-plugin.

**After a Mod Kit update** the editor may refuse to load the DLL ("incompatible
or missing module"): remove the folder (or set `"Enabled": false`) and look
for a newer build here, or rebuild it (see [Building](#building); needs the UE
4.27 source and MSVC 14.29). The update also replaces `BrickRigs.uproject`, so
re-enable `BRMKBridge` and `PythonScriptPlugin` there.

## Editor settings without which scripting breaks

The plugin works together with live Python inside the open editor (the built-in
**Python Remote Execution** channel, which the brmk MCP server uses; the
first client was `@runreal/unreal-mcp`, since replaced).
Two settings of the editor itself affect this directly.

### Turn off "Use Less CPU when in Background" (already in the project config)

`Editor Preferences -> General -> Performance -> Use Less CPU when in Background`
(in the config: `bThrottleCPUWhenNotForeground` in the section
`[/Script/UnrealEd.EditorPerformanceSettings]`).

**By default it is `True`, and that breaks all scripted work as soon as you
switch to another window.** The editor starts ticking several times less often,
and along with the frame rate these die:

* **the Python Remote Execution channel**: the node stops answering discovery;
  measured: ping was silent for 45 seconds and 15 attempts, although the process
  was alive and `Responding = True`;
* **the capture queue**: `AutomationLibrary.take_high_res_screenshot` only QUEUES
  a request, and the following frames resolve it. No frames, and the file never
  appears, and there is NO error whatsoever: the call returns success.

Measured before and after, with focus in another application:

| | `True` (default) | `False` |
|---|---|---|
| captures succeeded | 0 of 3 | **3 of 3** |
| time per capture | never produced | 5 s |
| channel response | silent for 45 s | 6 s |

This is already set in `BrickRigs/Config/DefaultEditorSettings.ini` (see below).
If the channel is still silent with the setting off, the cause is something
else, and both were measured: **a minimized window** (it does not render or tick
at all; see "A limit that cannot be worked around") or **the editor is running a
long command from another client**: `PythonScriptRemoteExecution` holds one
command connection and runs commands synchronously on the game thread, so a new
client will not get the editor's connect-back until that command finishes.

**Console variables will not help here; do not waste time on them.**
`t.IdleWhenNotForeground` and `Slate.bAllowThrottling` are already `0` in the
ModKit (checked by echoing the cvar into the engine log), and
`Slate.AllowThrottling` and `Slate.ThrottleRealtimeViewportsWhenNotForeground`
do not exist in 4.27 at all; those are UE5 names.

**But it CAN be set from Python**: the class just is not in the `unreal`
namespace (`hasattr(unreal, "EditorPerformanceSettings")` -> `False`), which
makes it easy to conclude that it does not exist. It is reachable through
`load_object` and takes effect from the next frame, with no restart and no
focus stealing:

```python
cls = unreal.load_object(None, "/Script/UnrealEd.EditorPerformanceSettings")
cdo = unreal.get_default_object(cls)
cdo.set_editor_property("bThrottleCPUWhenNotForeground", False)   # the C++ name, not snake_case
```

For the setting to survive restarts there are two places, and both were
verified:

* **the checkbox in the UI**: it writes to `<engine>/Engine/Saved/Config/Windows/EditorSettings.ini`
  (the user file, the last layer of the hierarchy, so it wins over all others);
* **the project config** `BrickRigs/Config/DefaultEditorSettings.ini`, and
  specifically `DefaultEditorSettings`, not `DefaultEditorPerProjectUserSettings`:
  the class `UEditorPerformanceSettings` has `ClassConfigName = EditorSettings`,
  so nobody ever reads it from "PerProjectUserSettings". Verified on a
  neighboring class with the same config: `Engine/Config/BaseEditorSettings.ini`
  gives `bSendUsageData=True`, `BrickRigs/Config/DefaultEditorSettings.ini`
  gives `False`, and the live CDO reads `False`, so the project layer works.

```ini
; BrickRigs/Config/DefaultEditorSettings.ini
[/Script/UnrealEd.EditorPerformanceSettings]
bThrottleCPUWhenNotForeground=False
bMonitorEditorPerformance=False
```

Advice for the future: before choosing a file, find out the class's
`ClassConfigName`. The forum advice "write to both files, it's free" cost one
dead entry that looked like a working one.

**A limit that cannot be worked around:** a minimized window on Windows does not
render at all, so there is neither capture nor channel. This cannot be
configured: the window must stay visible, even if inactive. If automation is
also needed with the window minimized, the only way is to restore it
programmatically with `ShowWindow(hwnd, SW_SHOWNOACTIVATE)`: the window comes
back on screen but does not take focus away from the user.

### RECOMMENDED: enable Python Developer Mode

`Editor Preferences -> Plugins -> Python -> Developer Mode`
(`bDeveloperMode` in `[/Script/PythonScriptPlugin.PythonScriptPluginUserSettings]`).

It generates `BrickRigs/Intermediate/PythonStub/unreal.py`: **a complete listing
of the Python API of exactly your ModKit build**, with argument types and
descriptions. For ModKit 1.11.6 that is ~15.8 MB and ~279 thousand lines.

Why: the ModKit's API differs from stock UE, and every "does such a function
exist" check costs a launch or a live call. With the stub it is a `grep`. Real
examples, each of which would otherwise have cost a separate probe:

* the collision box type is called `KBoxElem`, not `BoxElem` or `KShapeElemBox`;
* the `Clamp` input in a material graph is `""`, not `"Input"`;
* `MaterialExpressionVertexColor` has no `RGB` output; you need a
  `MaterialExpressionComponentMask`;
* `imported_material_slot_name` in `StaticMaterial` is **fully read-only**: it
  can be neither read as an attribute nor passed to the constructor. The stub
  shows this in one line: `__init__(material_interface, material_slot_name,
  uv_channel_data)` and the `[Read-Only]` mark in the property list. So when
  `static_materials` is rebuilt, this field is inevitably lost, and that has to
  be planned for, not fought;
* `line_trace_single` returns the `HitResult` ITSELF (or `None`), not a
  `(bool, HitResult)` pair. `HitResult` has no attribute fields at all, only
  `to_tuple()`, in constructor argument order (5 is `impact_point`,
  8 is `phys_mat`, 9 is `hit_actor`).

What the stub will NOT show is behavior. The most expensive example: setting
`body_setup.collision_trace_flag = CTF_USE_COMPLEX_AS_SIMPLE` and saving the
asset is **not enough**, because UE cooks the physics triangle mesh during the
mesh BUILD. The flag reads back, the profile is `BlockAll`,
`is_collision_enabled()` says `True`, and yet a ray passes through the mesh.
Only a rebuild fixes it, and from Python it is triggered by
`EditorStaticMeshLibrary.set_lod_build_settings(mesh, 0, the same settings)`.
Measured: 0 of 40 rays before, 38 of 40 after.

The stub is just as honest about what the build does **not have**: for
example, `EditorPerformanceSettings` is absent from the `unreal` namespace (get
it through `load_object`, see above), and `break_hit_result` does not exist at
all.

The second checkbox next to it, `Enable Content Browser Integration`, only adds
menu items to the Content Browser and does not affect scripting.

## Why the DLL is named `BrickRigsModKitSteam-BRMKBridge.dll`

The ModKit is a Fluppisoft build, and its modules carry their own prefix instead
of the stock `UE4Editor-`. The plugin, however, is built in a regular engine
tree, so its import table ends up with `UE4Editor-Core.dll`, which the ModKit
does not have.

The DLL name in the import table comes **from the import library**, so:

1. `dumpbin /exports` from every ModKit DLL -> `.def`;
2. `lib /def:` makes our own import libraries with the correct names;
3. in the linker response file the paths to `UE4Editor-*.lib` are replaced with
   ours, and `link @response` produces the finished DLL.

There is no need to rebuild the engine under a different target name. Scripts:
`make_implibs.py` (steps 1-2) and `build.ps1` (the whole loop).

`make_implibs.py` has one subtlety that is easy to trip over: variables in the
`.def` must be marked `DATA`, and they cannot be detected with a naive search
for `@@3`: in MSVC name mangling, digits after `@@` can also be back-references
to repeated parameter types. The marker comes right after the **first** `@@`.

## Plugin boundary: custom AActor subclasses are impossible

An attempt to add `ABRMKLadderVolume : AActor` gave `EXCEPTION_ACCESS_VIOLATION`
on the very creation of the actor. The cause was found by comparing the exports
of the `Engine` module: a 99.86% match, but the differences are exactly where it
hurts:

    AActor::CanBeDamaged                made VIRTUAL in the ModKit
    AActor::PreNetReceiveSubobjects     exists only in the ModKit, virtual
    USceneComponent::MoveComponent      one extra parameter
    UPrimitiveComponent::WeldTo         virtual + an extra parameter
    UPrimitiveComponent::SyncComponentToRBPhysics   virtual
    UInstancedStaticMeshComponent::AddInstance      extra int32 BodyIndex

New virtual functions shift the vtable: our class is compiled against the stock
layout, the engine calls a method by index and lands in someone else's slot.
The failed attempt is kept in `_disabled/` as a reminder.

**Safe:** static function libraries (`UBlueprintFunctionLibrary`): they have
neither a vtable of their own nor any instance creation.

**Unsafe:** any subclass of `AActor`, `UActorComponent`, `USceneComponent`,
and also inline accessors such as `GetActorLocation`, `K2_GetActorLocation`
(declared `FORCEINLINE_DEBUGGABLE`) or `GetCharacterMovement`: they read
members by offset. Reach actors only through out-of-line exported functions
(`GetComponentByClass`, `K2_GetComponentsByClass`, `USceneComponent::K2_GetComponentToWorld`)
or through reflection (for example `RootComponent` via `FindFProperty`).

Hence the main conclusion: **game logic must live in the mod's Blueprint, not
in C++.** A mod is packaged as content, so a third-party DLL would not ship with
it anyway. The plugin remains an authoring tool.

## ABI rules for the plugin code

Derived from the same export mismatch and applied in all the 1.2 libraries
(`BRMKActorTools.h`, `BRMKFoliageTools.h`, `BRMKLandscapeTools.h`,
`BRMKDiagTools.h`). The ModKit added virtual functions to `AActor`
(`CanBeDamaged`, `PreNetReceiveSubobjects`) and `UPrimitiveComponent`
(`SyncComponentToRBPhysics`, the `WeldTo` family), so the vtable slots of every
virtual declared by these classes and their subclasses are shifted.
Hence:

* **Virtuals of such classes are called with class qualification**: a direct
  call to the exported symbol, never through the vtable:
  `Actor->AActor::RerunConstructionScripts()`,
  `SM->UStaticMeshComponent::SetStaticMesh()`,
  `Landscape->ALandscape::HasLayersContent()`; or through reflection.
* **Members of `AActor` / `USceneComponent` / `UActorComponent` are read through
  `FindFProperty`**, never through `FORCEINLINE` accessors that bake in the
  offset: `GetRootComponent`, `GetOwner`, `GetComponentTransform`,
  `IsRegistered`, `GetAttachParent`. Example in `BRMKActorTools.cpp`:
  `RootComponent`, `AttachParent`, `Mobility`, `CreationMethod`,
  `ComponentTags`, all through the property.
* **`USceneComponent::SetRelativeLocationAndRotation` / `MoveComponent` got an
  extra parameter**, so the inline wrappers `SetRelativeLocation`,
  `SetRelativeRotation`, `AddRelativeLocation` do not link (`LNK2019`).
  Only `SetRelativeTransform`, `SetWorldTransform` and `AttachToComponent` are
  used.
* **`UInstancedStaticMeshComponent::AddInstance` got an `int32 BodyIndex`**
  (in the Python stub: `add_instance(instance_transform, body_index=-1)`), so no
  edit of a foliage HISM goes through the component; everything goes through
  `FFoliageInfo` in `Foliage.dll`.
* **`Foliage.dll` and `Landscape.dll` match the stock 4.27 exports
  completely** (374/374 and 1036/1036, compared with `dumpbin /exports` in
  `make_implibs.py`), which is exactly why linking against them and calling
  their classes is safe, unlike `Engine`.
* **`ULandscapeSplineControlPoint` / `ULandscapeSplineSegment` are direct
  subclasses of `UObject`**, so their `MinimalAPI`, non-exported virtuals can be
  called through the vtable: the `CoreUObject` vtable is unchanged in the ModKit.
* **`BRMKDiagTools.check_class_layouts()` after every rebuild.** It compares the
  class `sizeof()` compiled into the DLL with the class size in the live editor;
  `MISMATCH` is proof that members of that class must not be read by offset from
  the plugin.

## Building

You need a UE 4.27 source tree (the `4.27` branch from Epic's private repo) and
**MSVC 14.29**: newer toolchains (14.44 + SDK 26100) give 163 errors, 130 of
them out-of-memory errors on shared PCHs. The version is pinned in
`Engine/Saved/UnrealBuildTool/BuildConfiguration.xml`.

Two more traps:

- UBT will not build without the .NET targeting packs. Instead of installing
  them, the NuGet package `Microsoft.NETFramework.ReferenceAssemblies.net462`
  and `/p:TargetFrameworkRootPath=` are enough.
- UBT will not start without NETFXSDK. It is looked up in AutoSDK before the
  registry, so the files can be put there by hand. **`UE_SDKS_ROOT` must not be
  set globally**: the ModKit picks it up, tries to launch its own UBT (which it
  does not have) and fails with `Failed to run UBT to check SDK status!`. Pass
  the variable only to the build process.

**`MODULES` in `make_implibs.py` must match the dependencies in
`BRMKBridge.Build.cs`** (since 2026-09-15 these also include `Foliage` and `Landscape`). Add a module to `Build.cs` and forget it here, and compilation
passes CLEANLY while linking fails with `LNK1181: cannot open input file`. On
top of that, `build.ps1` used to hide the linker output in `Out-Null`, so all
you could see was "the relink produced no DLL", the least useful sentence
possible. Now the output is shown, and on `LNK1181` the script says outright
what to do.

Beyond that, `build.ps1` does everything: syncs the sources into the engine
tree, builds, relinks against the ModKit names and installs. Three flags:

| flag | what it does |
|---|---|
| `-Stage` | install while the editor is **open**. Windows does not allow overwriting a loaded DLL but does allow renaming it: the old one becomes `*.old_<time>`, and the new one takes its place. The running editor keeps working with the old one (it is already mapped into memory), the next launch picks up the new one; old copies are cleaned up on the next build, once they are free |
| `-NoInstall` | build and relink, install nothing: the DLL stays in `E:\brmk_out`, and the output shows its import table |
| `-MaxProc N` | temporarily lower UBT's `MaxProcessorCount` in `BuildConfiguration.xml` (typically 8) and restore it after the build. Needed when the open editor holds 13 GB and eight `cl.exe` processes with shared PCHs run out of memory |

Without `-Stage` or `-NoInstall`, with the editor open, the script refuses to
start: the editor holds the DLL. So the editor does not have to be closed; but
it picks up a new DLL only at startup, so after a build it has to be
**restarted**, and then check `BRMKDiagTools.get_bridge_version()` (the
compile time; a relink-only build keeps the previous stamp) and
`check_class_layouts()`.

- **UHT errors are not `error C…`.** Every `UPROPERTY` in a struct visible to
  the editor/Blueprint, in a plugin that lives in the engine tree, must have
  `Category = "..."`; otherwise UnrealHeaderTool fails with
  `LogCompile: Error: An explicit Category specifier is required`, the build
  stops before the compiler even runs, and the old DLL stays in place.
  `build.ps1` now catches both `LogCompile: Error` and `: error`; before, on
  such an error it reported "done" with the old file of the same size.

## Continuing development

`CONTEXT.md` in the root: the state of the bridge, the ABI rules in one list, what was verified live and what was not, where to go next. The general context (the Claude Code plugin, MCP, the shared editor) is in `CONTEXT.md` of the `brmk-claude-plugin` repo.
