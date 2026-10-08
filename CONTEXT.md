# Bridge development context (state as of 2026-09-25)

For whoever continues without earlier chats. The general context (the Claude
plugin, MCP, the shared editor, the `Count>0` crash) is in `CONTEXT.md` of the
[brmk-claude-plugin](https://kilivanchik.cc/Kilivanchik/brmk-claude-plugin)
repository. This file covers only C++ and building.

## State

- Version 1.2.5 (`BRMKBridge.uplugin`, `GetBridgeVersion()`). The DLL
  `Binaries/Win64/BrickRigsModKitSteam-BRMKBridge.dll` imports only
  `BrickRigsModKitSteam-*` modules (Core, CoreUObject, Engine, UnrealEd,
  BlueprintGraph, Slate, SlateCore, Foliage, Landscape, UMG, UMGEditor).
- Targets **Brick Rigs Mod Kit 1.11.6** (UE 4.27.2, build id `1.0`). On
  2026-09-24 the Mod Kit went from 1.10.7 to 1.11.6; the import libraries were
  regenerated from the new DLLs, the bridge relinked, and the smoke test
  passed; class layouts: 0 changes in 34 probed classes (the same 15 known
  differences from stock UE 4.27).
- Libraries and function counts (live `list_bridge_libraries()`, 2026-10-08):
  BlueprintTools 21, MaterialTools 10, ViewportTools 6, MeshTools 8,
  ParticleTools 5, SoundTools 3, ActorTools 11, FoliageTools 14,
  LandscapeTools 16, DiagTools 7, WidgetTools 4.
- 1.2.1 (2026-09-25): comments, log messages, docs and tests translated to
  English; no functional change.
- 1.2.3 (2026-10-07): particle streams (`SpawnRate`), acceleration, box and
  ring spawn, world-space cone, draw cap, distance LODs; `ConeHalfAngle` is in
  degrees (it went raw into Cascade units before, so every cone was a sphere).
- 1.2.4 (2026-10-07): `BRMKWidgetTools` (UMG widget trees); new link
  dependencies UMG and UMGEditor, also in `MODULES` of `make_implibs.py`.
- 1.2.5 (2026-10-08): `RequestPlayInEditor` and `CaptureWindowToFile`
  (ViewportTools), `GetPropertyText`/`SetPropertyText` (DiagTools). Verified
  live: PIE with a player controller started from a script, window captures
  with UMG, the vehicle browser and pause menu opened from a script, and
  `UserInterfaceSettings.ApplicationScale` (Brick Rigs' UI scale) set to
  0.7/1.0/1.5 with every viewport widget following it. Read no
  `UEditorEngine` member from the plugin: its layout is not probed.
- Live tests: `Tests/smoke_bridge.py` (diagnostics, actor, components,
  spline, spline meshes, foliage, save and reload) and `Tests/smoke_landscape.py`
  + `Tests/smoke_landscape_phase2.py` (landscape splines on a copy of Raceway).
  All green; reports next to them in `Tests/*_report.json`. Run through the
  live channel:
  `python <brmk-claude-plugin>/plugins/brmk/mcp/ue_live.py py - < Tests/smoke_bridge.py`.

## Building (the non-obvious parts)

- `build.ps1` without switches works as before (the editor must be closed).
  `-Stage` installs while the editor is OPEN: the locked DLL is renamed to
  `*.old_<time>` and the new one takes its place; the editor picks it up on
  its next start. `-NoInstall` only builds into `E:\brmk_out`. `-MaxProc N`
  lowers UBT parallelism for the duration (an editor with a track holds
  13 GB, and 8 `cl.exe` processes ran out of memory; changing the XML costs a
  makefile rebuild plus about 140-200 s of UHT).
- `MODULES` in `make_implibs.py` must match `Build.cs` (both include
  `Foliage` and `Landscape`), otherwise the relink fails with `LNK1181`.
- After a Mod Kit update: `python make_implibs.py`, then `build.ps1`, then the
  smoke test and `BRMKDiagTools.check_class_layouts()`.
- Engine source `E:\UE_4.27_src`, MSVC 14.29, import libraries in
  `E:\brmk_implib`, `E:\AutoSDK` (only inside the build process, never as a
  global variable: the Mod Kit then tries to run a UBT it does not have).

## ABI rules (each one paid for with a crash or measured)

1. Only static `UFUNCTION`s on `UBlueprintFunctionLibrary`. Own subclasses of
   `AActor` or components crash the editor.
2. **Vtable.** The Mod Kit added virtuals to `AActor` (`CanBeDamaged`,
   `PreNetReceiveSubobjects`), `UPrimitiveComponent`
   (`SyncComponentToRBPhysics`, `WeldTo`, `WeldToImplementation`,
   `UnWeldFromParent`) and HISM (`DesiredInstancesPerLeaf`). Call virtuals of
   these classes and their descendants only class-qualified
   (`Actor->AActor::RerunConstructionScripts()`,
   `SM->UStaticMeshComponent::SetStaticMesh()`) or through reflection /
   `ProcessEvent`. Virtuals of `UObject`, `UActorComponent` and
   `USceneComponent` are safe.
3. **Members.** `FBodyInstance` grew from 400 to 480 bytes; everything that
   contains it moved (`UPrimitiveComponent` and descendants, `UFoliageType`,
   `ALandscapeProxy`, `ULandscapeSplineControlPoint` 784 to 864,
   `ULandscapeSplineSegment` 728 to 880). `FLandscapeSplineSegmentConnection`
   is 56 bytes instead of 24. So: `FindFProperty` + `ContainerPtrToValuePtr`,
   `FScriptArrayHelper` for arrays of structs, and a struct size check before
   any copy by value (`StructSizeOk` in LandscapeTools). No FORCEINLINE
   accessors (`GetRootComponent`, `GetOwner`, `K2_GetActorLocation`,
   `GetComponentTransform`, `IsRegistered`, and `UActorComponent::GetWorld()`,
   which is `final` and reads `WorldPrivate`; call it through
   `static_cast<const UObject*>`).
4. The inline `SetRelativeLocation`, `SetRelativeRotation` and
   `AddRelativeLocation` do not link (`SetRelativeLocationAndRotation` has an
   extra bool in the Mod Kit). Use `SetRelativeTransform`,
   `SetWorldTransform`, `AttachToComponent`.
5. `UInstancedStaticMeshComponent::AddInstance` takes an extra `int32
   BodyIndex`. Do not touch HISM from C++; foliage goes through `FFoliageInfo`
   in `Foliage.dll` (its exports match stock: 374/374; Landscape 1036/1036).
6. Run `BRMKDiagTools.check_class_layouts()` after every build. `FHitResult`,
   `FWorldContext`, `AActor`, `UActorComponent` and `USceneComponent` must be
   `OK`; `MISMATCH` on classes that contain `FBodyInstance` is expected.
7. `dumpbin /exports` of the Mod Kit DLLs is the only truth about whether a
   symbol is reachable. `MinimalAPI` classes export only `StaticClass` and
   explicitly tagged functions; their virtuals are reached through the
   vtable.

## Verified live and not

Verified live: every ActorTools function except `DestroyActors`; FoliageTools
except `RunProceduralFoliage` and `RemoveAllInstances(remove_type=True)`;
LandscapeTools `AddSpline` (with a mesh entry), `ApplySplines` into an edit
layer (terrain +300.8 cm against a +300 cm target after 8 s),
`GetHeightAtLocation`, `DeleteControlPoints`, `DeleteAllSplines`, the
counters; all of DiagTools.
Not verified: `ApplySplines` on a landscape without edit layers,
`EnsureSplinesReservedLayer`, `HasLayerInfo` with a real layer,
`ShowSplineEditorMesh`, `RunProceduralFoliage`.

## Next

- `RemoveComponentByName` refuses SCS components (as the editor does); if
  that is ever needed, go through the Blueprint (`BRMKBlueprintTools`).
- Foliage: vertex color masks and landscape layer weights of a foliage type
  are not replicated; such types are placed unfiltered.
- Idea: `ConvertHISMToFoliage` (move instances from Blueprint HISM carriers
  into real foliage): read transforms with Python `get_instance_transform`,
  write with `AddInstancesFromTransforms`.
- The `Count>0` "idle crash" is explained (Python code adding an empty
  sequence to an `unreal.Array`; see README, "Known issue"); nothing to do in
  C++.
