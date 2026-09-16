# BRMKBridge

Редакторний плагін для **Brick Rigs ModKit** (Unreal Engine 4.27), який
відкриває Python те, чого в 4.27 немає: графи блюпринтів, граф матеріалу,
синхронний знімок і замір, вершинні дані й опуклі колізії, частинки і звукові
кʼю, а з версії **1.2** — компоненти на акторах рівня, сплайни, фоліедж,
ландшафтні сплайни й діагностику розкладки класів.

Версія плагіна — `1.2` (`BRMKBridge.uplugin`); `BRMKDiagTools.get_bridge_version()`
віддає її разом із датою і часом збірки DLL, щоб стару DLL можна було відрізнити
від свіжої без перевірки дат у теці.

Модкітовий Python цього не вміє: у 4.27 немає ані `BlueprintEditorLibrary`,
ані `KismetEditorUtilities`, а `UEdGraphPin` перестав бути `UObject` ще в 4.16,
тож піни неможливо зʼєднати через рефлексію. Плагін відкриває цей шлях.

## Що зʼявляється в Python

```python
T = unreal.BRMKBlueprintTools

T.list_graphs(bp)                       # назви графів
T.paste_nodes(bp, "EventGraph", t3d)    # вставити вузли з тексту T3D
T.copy_nodes(bp, "EventGraph")          # вивантажити граф назад у T3D
T.add_variable(bp, name, pin_category, subcategory, default, is_array)
T.remove_variable(bp, name)
T.list_variables(bp)
T.add_function_graph(bp, name)
T.compile_blueprint(bp)                 # 0 зібралось, 1 помилка, -1 нема блюпринта
T.get_blueprint_status(bp)              # UpToDate | UpToDateWithWarnings | Error | Dirty
T.mark_modified(bp)
T.clear_graph(bp, "EventGraph")         # знести всі вузли графа; повертає їх кількість

P = unreal.BRMKParticleTools
spec = unreal.BRMKBurstEmitterSpec()    # name, material, count, life_min/max,
                                        # size_min/max, speed_min/max, cone_half_angle,
                                        # gravity, rotation_rate, grow_per_second,
                                        # fade_fraction, drag, color, delay, velocity_aligned
ps = P.build_burst_system("/Mod/Particles", "P_Name", [spec, ...])
P.count_emitters(ps)                    # єдина перевірка з Python
P.describe_emitters(ps)                 # ["Name:BurstCount", ...]
```

`clear_graph` потрібен, коли блюпринт уже стоїть на рівні: `paste_nodes`
лінкує тільки те, що вставляє, а другий вузол тієї ж події не компілюється.
Спорожнити граф і вставити знову — єдиний шлях перегенерувати логіку, не
зносячи ассет разом із тисячею екземплярів і шарнірами, що на них посилаються.

```python
S = unreal.BRMKSoundTools
S.build_random_cue("/Mod/Sounds", "C_Name", [wave1, wave2], 0.9, 1.1, 0.6, 0.8)
S.count_cue_waves(cue)                  # скільки WavePlayer'ів вийшло
S.describe_cue(cue)                     # ["wave|pitchMin..Max|volMin..Max", ...]
```

`BRMKSoundTools` потрібен із тієї ж причини, що й частинки: граф `USoundCue`
будується редакторним шаблоном `ConstructSoundNode`, у рефлексію він не
потрапляє, тож із Python кʼю створюється порожнім. Збирається
Modulator (розкид висоти/гучності) -> Random (без повторів підряд) ->
WavePlayer на кожен семпл. **Пастка:** `ChildNodes` не можна міняти напряму —
у вузла є ще й вхідні піни графа, і `LinkGraphNodesFromSoundNodes` падає
ассертом `InputPins.Num() == ChildNodes.Num()` (SoundCueGraph.cpp:59), що
кладе редактор. Дітей додає `InsertChildNode`, який створює і пін (а
`USoundNodeRandom` тим самим викликом тримає у синхроні `Weights`).

`BRMKParticleTools` існує, бо `UParticleSystem::Emitters` — protected
UPROPERTY: з Python систему частинок можна лише спавнити, зібрати — ні.
`build_burst_system` робить спрайтовий емітер на LOD 0 з модулями Required,
Spawn (один burst), Lifetime, Size, VelocityCone/Velocity,
AccelerationConstant, AccelerationDrag, Rotation(+Rate), SizeMultiplyLife,
ColorOverLife (альфа спадає в останній `fade_fraction` життя). Одиниці — uu,
секунди, оберти/с переводяться з градусів/с усередині.

```python
M = unreal.BRMKMeshTools
M.set_convex_collisions(mesh, verts, hull_vert_counts, clear_existing=True)
M.count_convex_hulls(mesh)
M.count_convex_verts(mesh)

T.count_graph_links(bp, "EventGraph")   # скільки з'єднань у графі
T.add_component(bp, unreal.StaticMeshComponent, "Mesh", parent_variable_name="")

T.get_parent_class(bp)                  # -> unreal.Class або None
T.reparent_blueprint(bp, new_class)     # 0 = зібралось чисто
T.get_generated_super_class(bp)         # ЄДИНИЙ доказ, що реперент ліг
```

`BRMKMeshTools` існує, бо `FKConvexElem::VertexData` — звичайний `UPROPERTY()`
без `BlueprintReadWrite`: з Python в опуклій оболонці видно лише
`Name/RestOffset/ContributeToMass`, а самі точки не задати. Коробки задати
можна, і саме тому будь-яка неквадратна форма зводилася до коробок — а
коробка перекидає місток через розрив. На тригері води це коштувало 2074 м²
зайвого сухого берега; з призмами по 376 водяних гранях хибних спрацювань
стало 0 із 53. `SetConvexCollisions` бере точки всіх оболонок одним масивом
плюс кількість точок на кожну, і після запису робить
`InvalidatePhysicsData` + `CreatePhysicsMeshes` — без цієї пари рендер
показує нову форму, а фізика відповідає старою. **Об'єму навмисно немає:**
`FKConvexElem::GetVolume` не експортований з `Engine.dll` модкіта (LNK2019).

`count_graph_links` — єдина перевірка, яка ловить мовчазний розрив графа.
Піни в T3D парсяться токен за токеном, і на невідомому токені парсер кидає
РЕШТУ рядка — а там `DefaultValue` і `LinkedTo`. Вузли лягають усі,
`compile_blueprint` віддає нуль помилок, а граф не робить нічого. Заміряно на
сплеску води: 0 зв'язків проти 132 у графі, написаному правильним форматом
піна. Кількість вузлів і чиста компіляція не доводять НІЧОГО.

`reparent_blueprint` — зміна батьківського класу зі скрипта. Чистим Python це
неможливо: `UBlueprint::ParentClass` оголошено голим `UPROPERTY()`, а
`PropertyAccessUtil::CanSetPropertyValue` першою ж перевіркою вимагає
`CPF_Edit | CPF_BlueprintVisible | CPF_BlueprintAssignable` і повертає
`PermissionDenied | AccessProtected`. У стабі `Intermediate/PythonStub/unreal.py`
у класу `Blueprint` немає `parent_class` узагалі; `BlueprintEditorLibrary` —
це UE5. Функція повторює `FBlueprintEditor::ReparentBlueprint_NewParentChosen`
(`BlueprintEditor.cpp:3019`): `Modify` -> присвоєння -> інлайнений
`EnsureBlueprintIsUpToDate` (`PurgeNullGraphs`,
`UpgradeCosmeticallyStaleBlueprint` і **три conform-проходи**, які й
перенаправляють виклики, події та інтерфейси на нового батька) ->
`RefreshAllNodes` -> `MarkBlueprintAsModified` -> компіляція.

**Прапорець компіляції тут — не деталь, а вся суть.** Редактор ставить
`EBlueprintCompileOptions::UseDeltaSerializationDuringReinstancing`, і той
доходить до `FCPFUOWriter` як `ArNoDelta = false`. Тоді при реінстансингу
переносяться лише ті значення, які дитина перевизначала САМА (тобто ті, що
відрізняються від CDO СТАРОГО батька), а все інше лишається таким, яким його
дав `CreateDefaultObject` від НОВОГО батька. Без прапорця дельта вимкнена,
пишеться кожна властивість — і дефолти нового батька затираються старими.
Тобто без нього реперент виглядає зробленим, але нічого не успадковується.

`get_generated_super_class` існує через пастку, що коштувала б цілого прогону:
`ParentClass` — це просто поле ассета. Для data-only блупринта з нативним
батьком `BlueprintCompilationManager.cpp:655` ставить `bSkipCompile`, робота
падає до `SkeletonOnly`, і тоді не виконуються ані реінстансинг, ані
`CompileClassLayout` — поле показує нового батька, а `GeneratedClass` лишається
на старому супері. Помилок нуль, лог чистий, нічого не сталося. Тому
`reparent_blueprint` після компіляції сам звіряє супер, за розбіжності робить
`MarkBlueprintAsStructurallyModified` і компілює ще раз, а якщо й це не
допомогло — віддає `-4`.

Заміряно на CombatAdvanced: 70 прицілів у
`/CombatAdvanced/Bricks/FunctionalityBricks/cameras/Sights/` переведено з
`/Script/BrickRigs.CameraBrickStaticInfo` на `CamerasParentClass_C` — 0 помилок
компіляції, 0 розбіжностей супера, 0 втрачених контентних посилань (звірка
наборів імпортів до і після).

`add_component` закриває справжню дірку 4.27: `SubobjectDataSubsystem` — це
UE5, а `SimpleConstructionScript` у рефлексію не потрапляє. Без нього єдиний
спосіб дістати блюпринт із мешем — дублювати наявний, а разом із ним
успадковується і його батько. Саме так `BP_TL_WaterSplash` став нащадком
`AStaticMeshActor`, у якого `meta=(ChildCannotTick)`, тож `Event Tick` у
ньому не викликається взагалі й довелося заводити таймер.

`add_variable` створює змінну **редагованою на екземплярах** (знімає
`CPF_DisableEditOnInstance`, який `AddMemberVariable` ставить за замовчуванням).
Інакше `actor.set_editor_property("MyVar", ...)` на розставленому акторі падає з
«cannot be edited on instances», а скрипт тихо лишає дефолт класу — саме так
1384 пропи Timberlands отримали один звук на всіх. Параметр `sub_category_object`
приймає ОБ'ЄКТ класу: `unreal.SoundBase.static_class()`, а не `unreal.SoundBase`.

`paste_nodes` приймає той самий текст, що й звичайне копіювання вузлів у
редакторі, тому граф зручно генерувати скриптом. Приклад — драбина з мода
Mirage: подія перекриття -> каст до `Character` -> компонент руху -> режим
`Flying` -> ланцюг налаштувань швидкості й гальмування. 14 вузлів, повністю
згенерованих кодом.

## Функції блюпринта З ПАРАМЕТРАМИ

```python
T.add_function_graph(bp, "FN_Щось")
T.add_function_input (bp, "FN_Щось", "InSpeed", "float", None, "250.0")
T.add_function_input (bp, "FN_Щось", "InActor", "object", unreal.Actor.static_class())
T.add_function_input (bp, "FN_Щось", "InNames", "name", None, "", True)   # масив
T.add_function_output(bp, "FN_Щось", "OutOk", "bool")
T.add_function_output(bp, "FN_Щось", "OutWhere", "struct", unreal.Vector.static_struct())
T.add_function_local (bp, "FN_Щось", "Tmp", "float", None, "0.0")
T.set_function_flags (bp, "FN_Щось", bPure, bConst)
T.list_function_parameters(bp, "FN_Щось")   # ["in|InSpeed|float", "out|OutOk|bool", ...]
```

**Навіщо.** `add_function_graph` сам по собі створює граф із самим лише вузлом
входу й БЕЗ ЖОДНОГО ПІНА: `CreateFunctionGraphTerminators` з класом `nullptr`
робить `UK2Node_FunctionEntry` і на цьому спиняється
(`EdGraphSchema_K2.cpp:3080-3168`). Параметри в 4.27 додає виключно
`UK2Node_EditablePinBase::CreateUserDefinedPin`, яку редактор смикає з панелі
деталей, а зі скрипта до неї ходу не було.

Наслідок був СТРУКТУРНИЙ, а не стилістичний: якщо функція не може прийняти
аргумент, уся логіка лишається в Event Graph одним полотном. Звідти й беруться
графи, у яких дроти йдуть справа наліво через пів екрана.

**НАПРЯМОК ПІНА ТУТ ПЕРЕВЕРНУТИЙ**, і на цьому легко зламатися: вхід функції
створюється як пін `EGPD_Output` на вузлі ВХОДУ, бо дані течуть із нього в
граф; вихід — як `EGPD_Input` на вузлі РЕЗУЛЬТАТУ. Так само робить редактор
(`BlueprintDetailsCustomization.cpp:5118` і `:5211`). Порожній граф вузла
результату не має взагалі — його заводить `FindOrCreateFunctionResultNode`.

Локальні змінні тут не дрібниця: доти проєкт тримав змінні-ЧЛЕНИ в ролі
локальних (`SwapLinVel`/`SwapAngVel` існують лише щоб перенести швидкість через
чотири вузли), і кожна така назавжди лишалась у публічному інтерфейсі.

Заміряно на `/FlatOut/_Scratch/BP_BridgeFnTest`: три входи (зокрема масив і
об'єкт із класом), два виходи (зокрема структура), локальна змінна, `const` —
0 помилок компіляції. Перевірено ДВОМА незалежними шляхами:
`list_function_parameters` дав усі шість, а `copy_nodes` → T3D показав п'ять
рядків `CustomProperties UserDefinedPin` із тими самими іменами. Чиста
компіляція тут не доводить нічого — на пінах у T3D вона вже одного разу
збрехала (0 зв'язків при 0 помилок).

## `BRMKMaterialTools` — граф матеріалу без обходу всіх об'єктів

```python
M = unreal.BRMKMaterialTools
M.get_blend_mode(mi)          # працює НА ІНСТАНСІ
M.get_shading_models(mi); M.is_two_sided(mi); M.get_base_material(mi)
M.list_expressions(mat); M.list_parameters(mat); M.find_parameter(mat, "Ім'я")
ins, names = M.get_expression_inputs(node)
M.get_property_input(mat, 0)  # 0 = MP_BaseColor
M.describe_expression(node)
```

`UMaterial::Expressions` не дістається рефлексією, і обхідним шляхом був
`unreal.ObjectIterator()` по ВСІХ об'єктах проєкту зі звіркою шляху власника.
Він не лише повільний, а й НЕПОВНИЙ: на майстрі трави обхід знаходив 697
вузлів, справжня кількість — **824**. Сто двадцять сім вузлів були невидимі, і
про це ніхто не знав.

`get_blend_mode` існує окремо тому, що в `MaterialInstanceConstant`
властивості `blend_mode` НЕМАЄ — вона на майстрі, а в інстансі можливе лише
перекриття. Читання з інстансу кидає виняток, і в перевірці рівня з одним
зовнішнім `try/except` цей виняток убивав усі наступні розділи: траса
звітувала «не зібралася» з ПОРОЖНІМ списком помилок.

## `BRMKViewportTools` — знімок і замір без черги

```python
V = unreal.BRMKViewportTools
V.get_viewport_size()                                  # "1392x913"
V.capture_to_file(r"C:\абсолютний.png", True)          # СИНХРОННО
n, mean, p10, p50, p90 = V.measure_regions([x0,y0,x1,y1, ...], redraw)
n, mask_stats, rest_stats = V.measure_against(png, поріг, redraw)
```

`AutomationLibrary.take_high_res_screenshot` лише СТАВИТЬ запит у чергу: файл
з'явиться через кілька кадрів або ніколи, і виклик у будь-якому разі звітує
успіх. Два запити в одному виклику — другий скасовує перший, тож пару
«до/після» одним скриптом зняти неможливо. `FViewport::ReadPixels` синхронний.
На калібрування одного матеріалу пішло близько двадцяти п'яти кругів
«черга → опитати файл → PIL»; тепер це один виклик.

`measure_against` робить у рушії трюк із маскою: зніми кадр із прихованим
об'єктом, потім із показаним, різниця й є об'єкт. **Маска мусить бути ОДНА на
всі варіанти** — коли об'єкт світлішає, поріг ловить ще й тьмяні краї, маска
росте, і середнє по ній лишається рівним, хоча зміна є. Так три заміри поспіль
дали хибне «різниці немає».

## `BRMKMeshTools` — читання вершинних даних

```python
T.get_num_triangles(mesh, 0); T.get_num_vertices(mesh, 0)
T.get_vertex_colors(mesh, 0, stride); T.get_vertex_positions(mesh, 0, stride)
T.get_vertex_color_stats(mesh, 0)   # [n, середнє, p01, p50, p99, min, max]
```

**Пастка кодування.** Колір лежить як `FColor`, тобто вісім біт у sRGB:
значення, записане лінійним, читається назад закодованим. Заміряно на траві —
у джерелі p99 = 0.5882, читається 0.791, і це рівно
`sRGB(0.5882) = 1.055·0.5882^(1/2.4) − 0.055 = 0.7907`. Виглядає як помилка
функції, а є кодуванням.

Ціна відсутності цих трьох викликів була така: питання «що запечено у
вершинному кольорі трави» розв'язувалось розбором чотиримегабайтного
проміжного JSON і кореляцією з растром, бо меш, який лежить у рівні, не можна
було просто спитати.

## Нове у 1.2: актори, сплайни, фоліедж, ландшафт, діагностика

Зібрано і **перевірено живим редактором 2026-09-15** (`Tests/smoke_bridge.py`,
`Tests/smoke_landscape.py` + `_phase2.py`; звіти поруч). Що саме перевірено:
порожній актор і компонент-екземпляр (`DefaultSceneRoot|Instance`,
`Spline|SplineComponent|Instance`), сплайн із 3 точок довжиною 2266 uu,
2 сплайн-меші з колізією (промінь згори влучає в `Spline_SM001`), 5
семплів уздовж, `clear_spline_meshes` → 0 лишилось; фоліедж: 5 явних + 20
намальованих трасуванням (усі 20 на підлозі, z = 0.0; незалежна перевірка
`FoliageStatistics.foliage_overlapping_box_count` = 20) + 8 уздовж сплайна,
20 видалено в боксі; після збереження й перезавантаження рівня компоненти,
3 точки сплайна і інстанси фоліеджу на місці. Ландшафт (копія Raceway з 58
власними точками): +3 точки / +2 сегменти / +2 `USplineMeshComponent`,
`apply_splines` у шар редагування (rc=1) через 8 с підняв центр рельєфу на
+300.8 см при цілі +300, `delete_control_points` прибрав рівно свої 5
об'єктів (58/55 повернулись). Усе нижче прочитано в заголовках `Public/*.h`
і коді `Private/*.cpp`. Спільні умовності ті самі:
статичні `UFUNCTION` на `UBlueprintFunctionLibrary`, імена в Python —
snake_case, **вихідні параметри приходять кортежем повернення**. Кожна
мутувальна функція відкриває `FScopedTransaction`, тож Ctrl+Z у редакторі
(або `ue_undo` з MCP) її відкочує; у командлеті транзакція — no-op.

### `BRMKActorTools` — компоненти на розставлених акторах і сплайни

```python
A = unreal.BRMKActorTools
a = A.spawn_empty_actor(transform, "Label", static_root=True, level=None)
c = A.add_instance_component(actor, unreal.SplineComponent, "Spline", attach_to,
                             relative_transform, inherit_mobility=True,
                             unreal.ComponentMobility.STATIC, rerun_construction_scripts=True)
A.remove_component_by_name(actor, "Spline")     # лише Instance; SCS, нативні й DefaultSceneRoot — відмова
A.find_component_by_name(actor, "Spline")
n, comps, info, world = A.list_components(actor)  # info[i] = "Name|Class|CreationMethod|AttachParent"
A.destroy_actors([a1, a2])                      # EditorDestroyActor; лише в повному редакторі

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

Навіщо: Python 4.27 не може додати компонент на актора, що ВЖЕ стоїть у
рівні — `unreal.Actor` не має `add_component` (`SubobjectDataSubsystem` — UE5),
а компонент із `NewObject` не реєструється й не потрапляє в
`InstanceComponents`, тож зникає при збереженні (заміряно на HISM трави
Timberlands). `USplineComponent` і `USplineMeshComponent` самі по собі повністю
скриптовані — бракувало лише «поставити на цього актора».
`BRMKBlueprintTools.add_component` закриває ассети блюпринтів; ця бібліотека —
акторів рівня.

`add_instance_component` повторює гілку actor-instance з
`SSCSEditor::AddNewComponent`: `Modify` → `NewObject(RF_Transactional)` →
мобільність → attach → `AddInstanceComponent` → `OnComponentCreated` →
`RegisterComponent`. Мобільність вирівнюється за батьком ДО прикріплення, бо
`AttachToComponent` відмовляє Static-дитині під Movable-батьком і лише пише в
лог. `list_components` — єдине місце, де з Python видно `CreationMethod`.

`spawn_empty_actor` іде через `UWorld::SpawnActor`, не через стек розміщення
в'юпорта, тому працює і в `-run=pythonscript`, де
`EditorLevelLibrary.spawn_actor_from_class` валить редактор.

`set_spline_points` ставить `bSplineHasBeenEdited`, щоб construction script
блюпринта не скинув точки. `build_spline_meshes` чіпляє меші до сплайна з
**одиничним** відносним трансформом — сплайн-локальні координати дорівнюють
меш-локальним; тег у `ComponentTags` дає `clear_spline_meshes` зносити лише
своє. `sample_spline` детермінований за `seed`; результат згодовується
`BRMKFoliageTools.add_instances_from_transforms` або `hism.add_instances`.

### `BRMKFoliageTools` — фоліедж редактора

```python
F = unreal.BRMKFoliageTools
ifa = F.get_foliage_actor(world, create=True)         # world None = редакторний світ
F.list_foliage_types(ifa)                             # ["TypePath|SourceMeshPath|InstanceCount|Initialized", ...]
F.get_foliage_types(ifa)
F.get_instance_count(ifa, ftype)                      # -1, якщо типу на акторі немає
ft = F.create_foliage_type_asset("/Game/Foliage", "FT_Pine", mesh)   # знайти-або-створити, ЗБЕРЕЖЕНИЙ ассет
F.add_foliage_type(ifa, ft)                           # ідемпотентно; повертає об'єкт-ключ
F.add_instances_from_transforms(ifa, ft, [transform, ...], refresh=True)
F.add_instances_by_trace(world, ft, [point, ...], trace_up=10000, trace_down=200000,
                         allow_landscape=True, allow_static_mesh=True, allow_bsp=False,
                         allow_foliage=False, check_radius=True, seed=0, refresh=True)
F.add_instances_from_actors(ifa, ft, [actor, ...], use_mesh_component=True, destroy_actors=False, refresh=True)
F.get_instance_transforms(ifa, ft, box, use_box=False)
F.remove_instances_in_box(ifa, ft, box)
F.remove_all_instances(ifa, ft, remove_type=False)
F.run_procedural_foliage(volume.get_editor_property("procedural_component"), remove_existing=True)
F.refresh_foliage(ifa, ftype_or_None)                 # синхронна перебудова дерева HISM
```

Навіщо: `unreal.InstancedFoliageActor` у 4.27 не має жодної функції, тож зі
скрипта не можна ні додати, ні прочитати, ні зняти інстанс. HISM на
блюпринт-акторі — не заміна: немає відсічення на тип і правил розкладки, а
`consolidate_assets` його зносить. Справжній фоліедж — `AInstancedFoliageActor`
на рівень з одним HISM на `UFoliageType`; зберігається з картою й малюється в
готовій грі (імена класів є у `BrickRigsSteam-Win64-Shipping.exe`).

**Кожна зміна йде через `FFoliageInfo` у `Foliage.dll`, ніколи через HISM
напряму:** модкіт додав `UInstancedStaticMeshComponent::AddInstance` параметр
`BodyIndex`, а таблиця віртуальних методів `UPrimitiveComponent` зсунута.
Експорти `Foliage.dll` у модкіті збігаються зі стоковими повністю
(374/374) — тому лінкуватися до неї безпечно.

`create_foliage_type_asset` призначає меш через шлях зміни властивості
редактора (габарити, guid, повідомлення завантаженим фоліедж-акторам) і
ніколи не робить rename-and-recreate: актор, що ключує старий об'єкт,
втратив би всі інстанси при завантаженні. `add_foliage_type` замість
`AddMesh()`: той не ідемпотентний — на другому виклику `check()` кладе
редактор.

`add_instances_by_trace` — те саме, що пензель режиму Foliage: трасування
`FoliageTrace` з фільтром поверхонь, потім `FPotentialInstance::PlaceInstance`
(align to normal, випадкові yaw і масштаб, Z-зсув, правила висоти, нахилу й
радіуса типу, перевірка колізії). Інстанс іде у фоліедж-актор **того рівня,
якому належить влучена поверхня** (`Base->GetComponentLevel()`). Маски
вершинного кольору й ваги шарів ландшафту **не відтворені** — типи, що на них
покладаються, лягають без цього фільтра. У лог іде `N placed, M without
surface, K rejected by type rules`. `add_instances_from_actors` бере трансформ
із першого `StaticMeshComponent`, бо у `BP_BreakableProp` меш стоїть на 90°
від кореня; `destroy_actors` — лише в повному редакторі.

### `BRMKLandscapeTools` — ландшафтні сплайни

```python
L = unreal.BRMKLandscapeTools
proxies = L.find_landscape_proxies()                    # ландшафт і стрімінгові проксі
L.get_or_create_splines_component(proxy)
spec = unreal.BRMKLandscapeMeshSpec()                   # mesh, scale, forward_axis, up_axis,
                                                        # scale_to_width, center_h, center_adjust, material_overrides
cps = L.add_spline(proxy, [unreal.Vector(...), ...], [spec, ...], half_width=200, side_falloff=200,
                   end_falloff=200, layer_name="None", raise_terrain=True, lower_terrain=True,
                   closed_loop=False, update_collision=True)
L.get_control_points(proxy); L.get_segments(proxy)
L.count_control_points(proxy); L.count_segments(proxy)
L.delete_control_points(proxy, cps)                    # лише СВОЇ точки + їхні сегменти (Raceway має 58 власних!)
L.delete_all_splines(proxy)                             # УСІ сплайни карти; рельєф, уже застосований на класичному ландшафті, НЕ повертається
rc = L.apply_splines(proxy, edit_layer_name="None")     # 0 синхронно (класичний, в один бік); 1 у чергу шару;
                                                        # -2 немає LandscapeInfo, -3 немає сплайнів, -4 немає шару, -5 apply впав
L.has_layers_content(proxy); L.is_landscape_up_to_date(proxy)
L.ensure_splines_reserved_layer(proxy, "Splines")       # лише edit layers: індекс шару або -1
L.has_layer_info(proxy, "Road")                         # чи призначено layer-info з таким іменем
z = L.get_height_at_location(proxy, unreal.Vector(x, y, 0))   # bool + один out: Python віддає значення або None (поза ландшафтом)
L.show_spline_editor_mesh(proxy, True)
```

Навіщо: Python 4.27 бачить у `ULandscapeSplinesComponent` один метод і не
може створити ні контрольної точки, ні сегмента — масиви protected із
friend-доступом, а інструмент сплайнів редактора (`FLandscapeToolSplines`)
локальний для `LandscapeEditor`. Усе потрібне досяжне з рантаймового модуля
`Landscape`, чиї експорти в модкіті збігаються зі стоковими 4.27 повністю
(1036/1036). `add_spline` будує точки й сегменти так само, як
`FLandscapeToolSplines::AddControlPoint/AddSegment`; `layer_name` малює
ваговий шар лише коли на ландшафті є layer-info з таким іменем
(`has_layer_info`).

`apply_splines` на класичному ландшафті — `ULandscapeInfo::ApplySplines`,
синхронно і **в один бік**; на ландшафті з шарами редагування —
`UpdateLandscapeSplines` у зарезервований шар (інакше названий, інакше
перший), розв'язується наступними тіками (`is_landscape_up_to_date`).
Зарезервований шар (`ensure_splines_reserved_layer`) робить повторний apply
заміною, а не накопиченням. `FLandscapeSplineMeshEntry` не `BlueprintType`,
тому UHT відкидає його в сигнатурі — звідси дзеркало `FBRMKLandscapeMeshSpec`.

**Заміряно на живому редакторі:** `FBodyInstance` у модкіті на 80 байт
більший (400 → 480), тож `ULandscapeSplineControlPoint` 784 → 864 і
`ULandscapeSplineSegment` 728 → 880, а `FLandscapeSplineSegmentConnection` —
**56 байт замість 24** (Fluppisoft розширив структуру з'єднання). Тому жодне
поле точки чи сегмента не пишеться за зміщенням: усі — через `FProperty`
(`Location`, `Width`, `ConnectedSegments`, `Connections[i].ControlPoint /
SocketName / TangentLen`, `SplineMeshes` через `FScriptArrayHelper`). Перша
версія з прямим записом `Connections` була б тихою порчею пам'яті — її
зупинила перевірка розміру структури, яка тепер лишилась як запобіжник для
`FLandscapeSplineConnection` (єдина, що копіюється як значення). З Python
властивості точок (`width`, `location`...) **не читаються** —
«protected and cannot be read» — бо вони `EditAnywhere` без
`BlueprintReadWrite`; тримай те, що повернув `add_spline`, і питай C++.

ABI в цьому файлі: `ULandscapeSplineControlPoint` / `Segment` — прямі
нащадки `UObject`, тож їхні редакторські віртуали (`UpdateSplinePoints`,
`AutoCalcRotation`) кличуться через таблицю — вони `MinimalAPI`, не
експортовані, але таблиця `CoreUObject` в модкіті не змінена.
`ULandscapeSplinesComponent` — нащадок `UPrimitiveComponent` зі зсунутою
таблицею: жоден його віртуал не викликається, protected-масиви читаються
рефлексією. `ALandscapeProxy` — `AActor`: без некваліфікованих віртуалів
(`GetLandscapeActor`, `HasLayersContent`), без читання членів за зміщенням
(`SplineComponent` через рефлексію, `LandscapeActor` через `ULandscapeInfo`).

### `BRMKDiagTools` — проби розкладки класів

```python
D = unreal.BRMKDiagTools
D.check_class_layouts()          # ["Class|compiled|runtime|OK" або "...|MISMATCH", ..., "MISMATCHES|n"]
D.count_layout_mismatches()      # 0 = кожне зміщення члена, яке використовує плагін, надійне
D.get_property_offset(unreal.Actor.static_class(), "RootComponent")   # байт або -1
D.get_bridge_version()           # "1.2.0" плюс дата й час збірки — щоб відрізнити стару DLL від свіжої
D.list_bridge_libraries()        # кожен клас BRMK* у редакторі з кількістю функцій
```

Навіщо: модкіт — ліцензійна збірка 4.27, у якої модуль `Engine` відрізняється
від стокового приблизно сотнею експортів, і серед відмінностей — нові
віртуальні функції. Віртуал, доданий посередині класу, зсуває всі наступні
слоти таблиці; член, доданий будь-де, зсуває всі наступні зміщення. Код,
скомпільований під стокові заголовки, читає не те поле або стрибає не в ту
функцію, а помилка — access violation без повідомлення, або тихо хибні дані.

Довести цілість таблиці віртуальних методів проба не може, але РОЗМІР класу
порівняти дешево: `sizeof(T)`, зашитий у DLL, проти
`UStruct::GetStructureSize()` того самого `UClass` у живому редакторі. Рівні
розміри роблять доданий член малоймовірним; розбіжність — доказ, що читання
членів цього класу з плагіна небезпечне. Пробуються 30 класів (від `UObject`
і `AActor` до `ALandscape`, `UFoliageType`, `UBlueprint`) і 3 структури
(`FHitResult`, `FBodyInstance`, `FTransform`). **`check_class_layouts()`
запускати після кожної перезбірки** — і читати відповідь перш ніж довіряти
будь-якому інлайновому аксесору. З MCP це `ue_diag`.

## Пастки Python, спіймані на живій перевірці 1.2

* **Конструктори структур не беруть аргументів.** `unreal.FloatInterval(0.5, 1.5)`
  і `unreal.Int32Interval(1, 2)` дають `TypeError: call() takes at most 0
  arguments`; правильно `iv = unreal.FloatInterval(); iv.set_editor_property("min", 0.5)`.
  `unreal.Box(min, max)` при цьому працює.
* **`bool` + один out-параметр** повертає САМЕ значення або `None`, а не
  кортеж (`get_height_at_location`, як і `get_level_viewport_camera_info`).
* `EditorAssetLibrary.duplicate_asset` для карти повертає `None`; копія рівня
  робиться через `EditorLoadingAndSavingUtils.save_map(world, new_path)`.
* `EditorLevelLibrary.new_level` на наявному шляху повертає `False` і нічого
  не робить — вантажити й чистити.
* `destroy_actor` не зносить `InstancedFoliageActor` — інстанси переживають
  «очистку» рівня; прибирати через `remove_all_instances`.

## Відома проблема: краш редактора в простої

Тричі за день (21:02, 21:10, 21:24) редактор падав у ПРОСТОЇ — за 8 хв, 18 с і
6 хв після останньої Python-команди, без нових команд у лозі:
`Assertion failed: Count>0 [UnrealType.h:3302]` у
`FScriptArrayHelper::AddUninitializedValues`, стек через `python37.dll` і
`BrickRigsModKitSteam-PythonScriptPlugin.dll`. Перший раз — у редакторі зі
СТАРОЮ DLL моста, тож міст не причина; це щось відкладене в Python-плагіні
модкіта (збирач сміття або тік). Збережене жодного разу не постраждало.
Страховка: зберігати після кожного кроку і не тримати відкритий редактор
«про запас» — конвеєр FlatOut і так перезапускає його перед кожною сценою.
Дампи: `Saved/Logs/unreal-v0-2026.09.15-*.dmp`.

## Дефекти, виправлені після розбору коду

Три речі, які код робив не так, як обіцяв. Жодна з них не давала помилки — саме
тому й прожили довго.

### `add_function_graph` тихо з'їдав наявну функцію

`CreateNewGraph` на збігу імені **не відмовляє**. `BlueprintEditorUtils.cpp:2318`
знаходить наявний граф, кидає `ensureMsgf` (а в Shipping його немає взагалі) і
**розйменовує старий**: `ExistingGraph->Rename(nullptr, ...)`. Граф лишається у
`FunctionGraphs` під автозгенерованим іменем, а `FindGraph` віддає вже новий,
порожній. Уся логіка старої функції зникає, і ніде жодного повідомлення.

Редактор так не робить — він перед створенням кличе `FindUniqueKismetName`
(`BlueprintEditor.cpp:8246`). Але унікалізація тут була б неправильним
лікуванням: конвеєр переганяє той самий ланцюжок повторно, і від другого виклику
чекають ту саму функцію, а не `FN_Щось_1`. Тому виклик став **ідемпотентним** —
повертає наявний граф і нічого не створює. Перегенерувати вміст:
`clear_graph` + `paste_nodes`.

Регресія на `/FlatOut/_Scratch/BP_BridgeRegression`: чотири параметри до
повторного виклику, ті самі чотири після, графів 3 і 3 — сироти не з'являється.

### `compile_blueprint` обіцяв кількість помилок, а віддавав 0/1

Коментар казав «Returns the number of errors reported», код —
`Status == BS_Error ? 1 : 0`. Рушій кількості не віддає взагалі. Опис виправлено.

Гірше було інше: **попередження в цьому числі невидимі**. Блюпринт зі статусом
`BS_UpToDateWithWarnings` — відв'язаний пін, недосяжний вузол — рахувався чистим
успіхом. Тому додано `get_blueprint_status(bp)`, який віддає статус рядком:
`UpToDate`, `UpToDateWithWarnings`, `Error`, `Dirty`.

### `paste_nodes` повертав `-2`, і про це ніде не було сказано

Код віддає `-2`, коли схема відмовилась приймати текст
(`CanImportNodesFromText`), але ані заголовок, ані README, ані Python-стаб цього
не згадували. Відмову схеми легко прочитати як «вставилось нуль вузлів» — а це
геть інша причина, і шукати її треба в іншому місці.

## ПАСТКА, спільна для всього нового API

**Вихідні параметри C++ приходять у Python КОРТЕЖЕМ ПОВЕРНЕННЯ, а не
аргументами.**

```python
n, mean, p10, p50, p90 = V.measure_regions(rects, False)    # правильно
V.measure_regions(rects, False, mean, p10, p50, p90)        # TypeError
```

Читаючи сигнатуру C++, подумки переноси всі `Out*` у результат.

## Встановлення

1. Скопіювати теку плагіна в `BrickRigs/Plugins/BRMKBridge`.
2. У `BrickRigs.uproject` перевірити запис плагіна. **Пастка:** побачивши теку
   без бінарників, редактор сам дописує `"Enabled": false`, і далі плагін
   навіть не сканується. Має бути `true`.
3. Ознака успіху в лозі: `LogPluginManager: Mounting plugin BRMKBridge`.

## Налаштування редактора, без яких скриптування ламається

Плагін працює у зв'язці з живим Python усередині відкритого редактора (штатний
канал **Python Remote Execution**, ним же користується `@runreal/unreal-mcp`).
Два налаштування самого редактора впливають на це напряму.

### Зняти «Use Less CPU when in Background» (уже в конфігу проєкту)

`Editor Preferences -> General -> Performance -> Use Less CPU when in Background`
(у конфігу — `bThrottleCPUWhenNotForeground` у секції
`[/Script/UnrealEd.EditorPerformanceSettings]`).

**За замовчуванням воно `True`, і це ламає всю роботу зі скрипта, щойно ви
перемкнетесь у інше вікно.** Редактор починає тікати в рази рідше, і разом із
частотою кадрів помирає:

* **канал Python Remote Execution** — вузол перестає відповідати на пошук;
  заміряно: ping мовчав 45 секунд і 15 спроб, хоча процес живий і
  `Responding = True`;
* **черга знімків** — `AutomationLibrary.take_high_res_screenshot` лише СТАВИТЬ
  запит, а розв'язують його наступні кадри. Кадрів немає — файл не з'являється
  ніколи, і при цьому НІЯКОЇ помилки не буде: виклик повертає успіх.

Заміряно до і після, при фокусі в іншому застосунку:

| | `True` (дефолт) | `False` |
|---|---|---|
| знімків вдалося | 0 з 3 | **3 з 3** |
| час на знімок | не виходив | 5 с |
| відповідь каналу | тиша 45 с | 6 с |

Це вже стоїть у `BrickRigs/Config/DefaultEditorSettings.ini` (див. нижче).
Якщо при вимкненому налаштуванні канал усе одно мовчить, причина інша, і
обидві заміряні: **згорнуте вікно** (не малює й не тікає взагалі, див. «Межа,
яку не обійти») або **редактор виконує довгу команду іншого клієнта** —
`PythonScriptRemoteExecution` тримає одне командне з'єднання і виконує
команди синхронно в ігровому потоці, тож новий клієнт не дочекається
зворотного підключення, доки та команда не завершиться.

**Console-змінні тут не допоможуть, не витрачайте на них час.**
`t.IdleWhenNotForeground` і `Slate.bAllowThrottling` у модкіті й так `0`
(перевірено ехом cvar у журнал рушія), а `Slate.AllowThrottling` і
`Slate.ThrottleRealtimeViewportsWhenNotForeground` узагалі не існують у 4.27 —
це імена з UE5.

**А от із Python виставити МОЖНА** — просто клас не лежить у просторі імен
`unreal` (`hasattr(unreal, "EditorPerformanceSettings")` -> `False`), і через це
легко вирішити, що його нема. Він дістається через `load_object` і діє з
наступного кадру, без перезапуску й без крадіжки фокусу:

```python
cls = unreal.load_object(None, "/Script/UnrealEd.EditorPerformanceSettings")
cdo = unreal.get_default_object(cls)
cdo.set_editor_property("bThrottleCPUWhenNotForeground", False)   # ім'я C++, не snake_case
```

Щоб налаштування пережило перезапуски, є два місця, і обидва перевірені:

* **галочка в UI** — вона пише в `<рушій>/Engine/Saved/Config/Windows/EditorSettings.ini`
  (файл користувача, останній шар ієрархії, тому виграє в усіх);
* **конфіг проєкту** `BrickRigs/Config/DefaultEditorSettings.ini` — саме
  `DefaultEditorSettings`, а не `DefaultEditorPerProjectUserSettings`: у класу
  `UEditorPerformanceSettings` `ClassConfigName = EditorSettings`, тож із
  «PerProjectUserSettings» його ніхто ніколи не читає. Перевірено на сусідньому
  класі з тим самим конфігом: `Engine/Config/BaseEditorSettings.ini` дає
  `bSendUsageData=True`, `BrickRigs/Config/DefaultEditorSettings.ini` — `False`,
  і живий CDO читає `False`, тобто шар проєкту працює.

```ini
; BrickRigs/Config/DefaultEditorSettings.ini
[/Script/UnrealEd.EditorPerformanceSettings]
bThrottleCPUWhenNotForeground=False
bMonitorEditorPerformance=False
```

Порада на майбутнє: перш ніж вибирати файл, дізнайтеся `ClassConfigName` класу.
Порада з форумів «пишіть в обидва файли, це ж безкоштовно» коштувала одного
мертвого запису, який виглядав як робочий.

**Межа, яку не обійти:** згорнуте вікно Windows не малює взагалі, тож ані
знімка, ані каналу. Це не налаштовується — вікно має лишатися видимим, хай і
неактивним. Якщо потрібна автоматизація і при згорнутому вікні, єдиний спосіб —
розгортати його програмно через `ShowWindow(hwnd, SW_SHOWNOACTIVATE)`: вікно
повертається на екран, але фокус у користувача не забирає.

### РЕКОМЕНДОВАНО: увімкнути Python Developer Mode

`Editor Preferences -> Plugins -> Python -> Developer Mode`
(`bDeveloperMode` у `[/Script/PythonScriptPlugin.PythonScriptPluginUserSettings]`).

Він генерує `BrickRigs/Intermediate/PythonStub/unreal.py` — **повний перелік
Python-API саме вашої збірки модкіта** з типами аргументів і описами. У
модкіті це ~15.7 МБ і ~275 тисяч рядків.

Навіщо: API модкіта відрізняється від стокового UE, і кожна перевірка «а чи є
така функція» коштує запуску або живого виклику. Зі стабом це `grep`. Реальні
приклади, кожен з яких інакше коштував окремої проби:

* тип бокса колізії зветься `KBoxElem`, а не `BoxElem` чи `KShapeElemBox`;
* вхід `Clamp` у графі матеріалу — це `""`, а не `"Input"`;
* `MaterialExpressionVertexColor` не має виходу `RGB`, потрібна
  `MaterialExpressionComponentMask`;
* `imported_material_slot_name` у `StaticMaterial` **read-only повністю**: його
  не можна ані читати атрибутом, ані передати в конструктор. Стаб показує це
  одним рядком — `__init__(material_interface, material_slot_name,
  uv_channel_data)` і позначка `[Read-Only]` у списку властивостей. Тобто при
  перезбиранні `static_materials` це поле неминуче губиться, і на це треба
  розраховувати, а не боротися;
* `line_trace_single` повертає САМ `HitResult` (або `None`), а не пару
  `(bool, HitResult)`. Полів-атрибутів у `HitResult` немає взагалі —
  тільки `to_tuple()`, у порядку аргументів конструктора (5 — `impact_point`,
  8 — `phys_mat`, 9 — `hit_actor`).

Чого стаб НЕ покаже — так це поведінки. Найдорожчий приклад: виставити
`body_setup.collision_trace_flag = CTF_USE_COMPLEX_AS_SIMPLE` і зберегти ассет
**недостатньо**, бо трикутну сітку для фізики UE варить під час ЗБИРАННЯ меша.
Прапорець читається назад, профіль `BlockAll`, `is_collision_enabled()` каже
`True` — а промінь крізь меш проходить. Лікує тільки перезбирання, і з Python
його запускає `EditorStaticMeshLibrary.set_lod_build_settings(mesh, 0, ті самі
налаштування)`. Заміряно: 0 з 40 променів до, 38 з 40 після.

Стаб так само чесно показує, чого в збірці **немає** — наприклад,
`EditorPerformanceSettings` у просторі імен `unreal` відсутній (діставати через
`load_object`, див. вище), а `break_hit_result` немає зовсім.

Друга галочка поруч, `Enable Content Browser Integration`, додає лише пункти
меню в Content Browser і на скриптування не впливає.

## Чому DLL зветься `BrickRigsModKitSteam-BRMKBridge.dll`

Модкіт — це збірка Fluppisoft, і її модулі мають власний префікс замість
стокового `UE4Editor-`. Плагін же збирається у звичайному дереві рушія, тому в
його таблиці імпорту опиняється `UE4Editor-Core.dll`, якого в модкіті немає.

Імʼя DLL у таблиці імпорту береться **з імпортної бібліотеки**, тому:

1. `dumpbin /exports` з кожної модкітової DLL -> `.def`;
2. `lib /def:` робить власні імпортні бібліотеки з правильними іменами;
3. у файлі відповіді лінкера шляхи до `UE4Editor-*.lib` підмінюються на наші,
   і `link @response` дає готову DLL.

Перезбирати рушій під іншим імʼям таргета не потрібно. Скрипти:
`make_implibs.py` (крок 1-2) і `build.ps1` (уся петля).

У `make_implibs.py` є одна тонкість, на якій легко зламатися: змінні в `.def`
треба позначати `DATA`, і визначати їх наївним пошуком `@@3` не можна — у
мангленні MSVC цифри після `@@` бувають ще й зворотними посиланнями на
повторювані типи параметрів. Маркер стоїть одразу після **першого** `@@`.

## Межа плагіна: свої нащадки AActor неможливі

Спроба додати `ABRMKLadderVolume : AActor` дала `EXCEPTION_ACCESS_VIOLATION`
при самому створенні актора. Причина знайшлася зіставленням експортів модуля
`Engine`: збіг 99.86%, але розбіжності саме там, де боляче —

    AActor::CanBeDamaged                у модкіті зроблена ВІРТУАЛЬНОЮ
    AActor::PreNetReceiveSubobjects     є лише в модкіті, віртуальна
    USceneComponent::MoveComponent      на один параметр більше
    UPrimitiveComponent::WeldTo         віртуальна + зайвий параметр
    UPrimitiveComponent::SyncComponentToRBPhysics   віртуальна
    UInstancedStaticMeshComponent::AddInstance      зайвий int32 BodyIndex

Нові віртуальні функції зсувають таблицю віртуальних методів: наш клас
скомпільований під стокову розкладку, рушій викликає метод за індексом і
влучає в чужий слот. Невдала спроба лишена в `_disabled/` як памʼятка.

**Безпечно:** статичні бібліотеки функцій (`UBlueprintFunctionLibrary`) — у них
немає ані власної таблиці віртуальних методів, ані створення екземплярів.

**Небезпечно:** будь-який нащадок `AActor`, `UActorComponent`, `USceneComponent`,
а також інлайнові аксесори на кшталт `GetActorLocation` чи
`GetCharacterMovement` — вони читають члени за зміщенням. Діставатися до
акторів лише через експортовані функції (`K2_GetActorLocation`,
`GetComponentByClass`) або через рефлексію.

Звідси головний висновок: **ігрова логіка має жити в блюпринті мода, а не в
C++.** Мод пакується як контент, тож стороння DLL у нього все одно не поїде.
Плагін лишається інструментом авторства.

## Правила ABI для коду плагіна

Виведені з тієї самої розбіжності експортів і застосовані в усіх бібліотеках
1.2 (`BRMKActorTools.h`, `BRMKFoliageTools.h`, `BRMKLandscapeTools.h`,
`BRMKDiagTools.h`). Модкіт додав віртуальні функції в `AActor`
(`CanBeDamaged`, `PreNetReceiveSubobjects`) і `UPrimitiveComponent`
(`SyncComponentToRBPhysics`, родина `WeldTo`), тож слоти таблиці віртуальних
методів у кожного віртуала, оголошеного цими класами та їхніми нащадками,
зсунуті. Звідси:

* **Віртуали таких класів кличуться з кваліфікацією класу** — прямий виклик
  експортованого символу, ніколи через таблицю:
  `Actor->AActor::RerunConstructionScripts()`,
  `SM->UStaticMeshComponent::SetStaticMesh()`,
  `Landscape->ALandscape::HasLayersContent()` — або через рефлексію.
* **Члени `AActor` / `USceneComponent` / `UActorComponent` читаються через
  `FindFProperty`**, ніколи через `FORCEINLINE`-аксесори, що запікають
  зміщення: `GetRootComponent`, `GetOwner`, `GetComponentTransform`,
  `IsRegistered`, `GetAttachParent`. Приклад у `BRMKActorTools.cpp`:
  `RootComponent`, `AttachParent`, `Mobility`, `CreationMethod`,
  `ComponentTags` — усі через властивість.
* **`USceneComponent::SetRelativeLocationAndRotation` / `MoveComponent`
  отримали зайвий параметр**, тож інлайнові обгортки `SetRelativeLocation`,
  `SetRelativeRotation`, `AddRelativeLocation` не лінкуються (`LNK2019`).
  Використовуються лише `SetRelativeTransform`, `SetWorldTransform`,
  `AttachToComponent`.
* **`UInstancedStaticMeshComponent::AddInstance` отримав `int32 BodyIndex`**
  (у Python-стабі: `add_instance(instance_transform, body_index=-1)`), тому
  жодна правка HISM фоліеджу не йде через компонент — усе через
  `FFoliageInfo` у `Foliage.dll`.
* **`Foliage.dll` і `Landscape.dll` за експортами збігаються зі стоковим 4.27
  повністю** (374/374 і 1036/1036, звірено `dumpbin /exports` у
  `make_implibs.py`) — саме тому лінкуватися до них і кликати їхні класи
  безпечно, на відміну від `Engine`.
* **`ULandscapeSplineControlPoint` / `ULandscapeSplineSegment` — прямі
  нащадки `UObject`**, тож їхні `MinimalAPI`, не експортовані віртуали можна
  кликати через таблицю: таблиця `CoreUObject` в модкіті не змінена.
* **`BRMKDiagTools.check_class_layouts()` після кожної перезбірки.** Вона
  порівнює `sizeof()` класу, скомпільований у DLL, із розміром класу в живому
  редакторі; `MISMATCH` — доказ, що читати члени цього класу за зміщенням із
  плагіна не можна.

## Збірка

Потрібне дерево сирців UE 4.27 (гілка `4.27` з приватного репо Epic) і
**MSVC 14.29** — новіші тулчейни (14.44 + SDK 26100) дають 163 помилки, з них
130 переповнень памʼяті на спільних PCH. Версія закріплюється в
`Engine/Saved/UnrealBuildTool/BuildConfiguration.xml`.

Ще дві пастки:

- UBT не збереться без таргетинг-паків .NET. Замість установки досить NuGet
  `Microsoft.NETFramework.ReferenceAssemblies.net462` і
  `/p:TargetFrameworkRootPath=`.
- UBT не стартує без NETFXSDK. Він шукається в AutoSDK раніше за реєстр, тому
  файли можна покласти туди вручну. **`UE_SDKS_ROOT` не можна ставити
  глобально** — модкіт її підхоплює, лізе запускати власний UBT (якого в нього
  нема) і падає з `Failed to run UBT to check SDK status!`. Передавати змінну
  лише в процес збірки.

**`MODULES` у `make_implibs.py` мусить збігатися з залежностями в
`BRMKBridge.Build.cs`** (з 2026-09-15 там також `Foliage` і `Landscape`). Додаси модуль у `Build.cs` і забудеш тут — компіляція
пройде ЧИСТО, а лінкування впаде з `LNK1181: cannot open input file`. До того
ж `build.ps1` ховав вивід лінкера в `Out-Null`, тож видно було лише
«перелінковка не дала DLL» — найменш корисне речення з можливих. Тепер вивід
показується, і на `LNK1181` скрипт прямо каже, що робити.

Далі `build.ps1` робить усе: синхронізує сирці в дерево рушія, збирає,
перелінковує під імена модкіта і встановлює. Три ключі:

| ключ | що робить |
|---|---|
| `-Stage` | встановити при **відкритому** редакторі. Windows не дає перезаписати завантажену DLL, але дає її перейменувати: стара стає `*.old_<час>`, нова лягає на її місце. Поточний редактор далі працює зі старою (вона вже відображена в пам'ять), наступний запуск бере нову; старі копії прибираються при наступній збірці, коли вже вільні |
| `-NoInstall` | зібрати й перелінкувати, нічого не встановлювати — DLL лишається в `E:\brmk_out`, у виводі — її таблиця імпорту |
| `-MaxProc N` | тимчасово знизити `MaxProcessorCount` UBT у `BuildConfiguration.xml` (типово 8) і повернути після збірки. Потрібно, коли відкритий редактор тримає 13 ГБ і вісім `cl.exe` зі спільними PCH вичерпують пам'ять |

Без `-Stage` чи `-NoInstall` при відкритому редакторі скрипт відмовляється
стартувати — редактор тримає DLL. Редактор, отже, закривати не треба; але
нову DLL він бере лише при старті, тож після збірки його треба
**перезапустити**, а потім звірити `BRMKDiagTools.get_bridge_version()` (час
збірки) і `check_class_layouts()`.

- **UHT-помилки не є `error C…`.** Кожна `UPROPERTY` у структурі, видимій
  редактору/Blueprint, у плагіні, що живе в дереві рушія, мусить мати
  `Category = "..."` — інакше UnrealHeaderTool падає з
  `LogCompile: Error: An explicit Category specifier is required`, збірка
  зупиняється ще до компілятора, а стара DLL лишається на місці. `build.ps1`
  тепер ловить і `LogCompile: Error`, і `: error`; раніше він на такому
  рапортував «готово» зі старим файлом того ж розміру.

## Продовжити розробку

`CONTEXT.md` у корені — стан моста, правила ABI одним списком, що перевірено живо і що ні, куди далі. Загальний контекст (плагін Claude, MCP, спільний редактор) — у `CONTEXT.md` репо `brmk-claude-plugin`.
