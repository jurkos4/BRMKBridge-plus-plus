# Контекст розробки моста — стан на 2026-09-15/16

Для того, хто продовжить без попередніх чатів. Загальний контекст (плагін
Claude, MCP, скіли, спільний редактор, краш у простої) — у `CONTEXT.md` репо
`Kilivanchik/brmk-claude-plugin`. Тут — лише C++ і збірка.

## Стан

- Версія 1.2 (`BRMKBridge.uplugin`), DLL `Binaries/Win64/BrickRigsModKitSteam-BRMKBridge.dll`
  507 КБ, збірка 2026-09-15 21:23. У таблиці імпорту — лише `BrickRigsModKitSteam-*`
  (Core, CoreUObject, Engine, UnrealEd, BlueprintGraph, Foliage, Landscape).
- Бібліотеки: BlueprintTools 21 функцій, MaterialTools 10, ViewportTools 4,
  MeshTools 8, ParticleTools 3, SoundTools 3, **ActorTools 11, FoliageTools 14,
  LandscapeTools 16, DiagTools 5** (нові в 1.2).
- Живі тести: `Tests/smoke_bridge.py` (діагностика, актор, компоненти, сплайн,
  сплайн-меші, фоліедж, save+reload) і `Tests/smoke_landscape.py` +
  `smoke_landscape_phase2.py` (ландшафтні сплайни на копії Raceway) — усі
  зелені, звіти `Tests/*_report.json`. Запуск через живий канал:
  `python .../mcp/ue_live.py py - < Tests/smoke_bridge.py`.

## Збірка (те, що не очевидно)

- `build.ps1` без ключів — як раніше (редактор має бути закритий).
  `-Stage` — при ВІДКРИТОМУ редакторі: зайнята DLL перейменовується в
  `*.old_<час>`, нова лягає на місце, редактор підхопить її при наступному
  запуску (конвеєр FlatOut перезапускає його перед кожною сценою). `-NoInstall`
  — лише зібрати в `E:\brmk_out`. `-MaxProc N` — тимчасово обмежити UBT
  (редактор із трасою тримає 13 ГБ, і 8 cl.exe тонули; зміна XML коштує
  регенерації makefile + UHT ~140–200 с).
- `MODULES` у `make_implibs.py` мусить збігатися з `Build.cs` (додано
  `Foliage`, `Landscape`), інакше `LNK1181` аж на перелінкуванні.
- Дерево рушія `E:\UE_4.27_src`, MSVC 14.29, `E:\brmk_implib`, `E:\AutoSDK`
  (тільки в процес збірки, не глобально).

## ABI-правила (кожне куплене падінням або заміряне)

1. Лише статичні `UFUNCTION` на `UBlueprintFunctionLibrary`. Свої нащадки
   `AActor`/компонентів — краш.
2. **Vtable.** Модкіт додав віртуали в `AActor` (CanBeDamaged,
   PreNetReceiveSubobjects), `UPrimitiveComponent` (SyncComponentToRBPhysics,
   WeldTo, WeldToImplementation, UnWeldFromParent), HISM
   (DesiredInstancesPerLeaf). Віртуали цих класів і нащадків — лише
   кваліфіковано (`Actor->AActor::RerunConstructionScripts()`,
   `SM->UStaticMeshComponent::SetStaticMesh()`) або через рефлексію/ProcessEvent.
   Віртуали `UObject`, `UActorComponent`, `USceneComponent` — безпечні.
3. **Члени.** `FBodyInstance` 400 → 480 байт; усе, що його містить, зсунуте
   (`UPrimitiveComponent`+нащадки, `UFoliageType`, `ALandscapeProxy`,
   `ULandscapeSplineControlPoint` 784 → 864, `ULandscapeSplineSegment` 728 → 880).
   `FLandscapeSplineSegmentConnection` 56 замість 24. Тому: `FindFProperty` +
   `ContainerPtrToValuePtr`, `FScriptArrayHelper` для масивів структур, і
   перевірка розміру структури перед копіюванням за значенням
   (`StructSizeOk` у LandscapeTools). Ніяких FORCEINLINE-аксесорів
   (`GetRootComponent`, `GetOwner`, `K2_GetActorLocation`, `GetComponentTransform`,
   `IsRegistered`, `UActorComponent::GetWorld()` — він `final` і читає
   `WorldPrivate`; кликати через `static_cast<const UObject*>`).
4. Інлайнові `SetRelativeLocation/SetRelativeRotation/AddRelativeLocation` не
   лінкуються (`SetRelativeLocationAndRotation` має зайвий bool) — брати
   `SetRelativeTransform` / `SetWorldTransform` / `AttachToComponent`.
5. `UInstancedStaticMeshComponent::AddInstance` бере зайвий `int32 BodyIndex` —
   HISM з C++ не чіпати; фоліедж іде через `FFoliageInfo` в `Foliage.dll`
   (експорти Foliage/Landscape ідентичні стоку: 374/374, 1036/1036).
6. `BRMKDiagTools.check_class_layouts()` після кожної збірки. Критичні:
   `FHitResult`, `FWorldContext`, `AActor`, `UActorComponent`, `USceneComponent`
   мусять бути `OK`; MISMATCH на класах із FBodyInstance — очікуваний.
7. Експортовані `dumpbin /exports` з DLL модкіта — єдина правда про
   доступність символу; `MinimalAPI`-класи експортують лише `StaticClass` і
   явно позначені функції, віртуали кличуться через таблицю.

## Що перевірено / не перевірено

Перевірено живо: усі функції ActorTools окрім `DestroyActors`; FoliageTools
окрім `RunProceduralFoliage` і `RemoveAllInstances(remove_type=True)`;
LandscapeTools: `AddSpline` (з меш-записом), `ApplySplines` у шар редагування
(рельєф +300.8 см при цілі +300 через 8 с), `GetHeightAtLocation`,
`DeleteControlPoints`, `DeleteAllSplines`, лічильники; DiagTools усі.
Не перевірено: `ApplySplines` на класичному ландшафті, `EnsureSplinesReservedLayer`,
`HasLayerInfo` з реальним шаром, `ShowSplineEditorMesh`, `RunProceduralFoliage`.

## Куди далі

- `RemoveComponentByName` відмовляє для SCS-компонентів (як редактор) — якщо
  знадобиться зносити їх, робити через блюпринт (`BRMKBlueprintTools`).
- Foliage: власні маски (vertex colour, landscape layer weights) не
  відтворені — типи з такими правилами кладуться без фільтра.
- Ідея: `ConvertHISMToFoliage` (перенести інстанси з BP_FO_PropCluster у
  справжній фоліедж) — читати трансформи через Python `get_instance_transform`,
  писати через `AddInstancesFromTransforms`.
- Краш у простої (див. загальний CONTEXT) — якщо знайдеться зв'язок з
  обгортками масивів, можливо, знадобиться `gc.collect()` у RUNNER `ue_live.py`.
