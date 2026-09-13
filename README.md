# BRMKBridge

Редакторний плагін для **Brick Rigs ModKit** (Unreal Engine 4.27), який дає
змогу створювати графи блюпринтів зі скрипта.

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

### ОБОВ'ЯЗКОВО: зняти «Use Less CPU when in Background»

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
`BRMKBridge.Build.cs`.** Додаси модуль у `Build.cs` і забудеш тут — компіляція
пройде ЧИСТО, а лінкування впаде з `LNK1181: cannot open input file`. До того
ж `build.ps1` ховав вивід лінкера в `Out-Null`, тож видно було лише
«перелінковка не дала DLL» — найменш корисне речення з можливих. Тепер вивід
показується, і на `LNK1181` скрипт прямо каже, що робити.

Далі `build.ps1` робить усе: синхронізує сирці в дерево рушія, збирає,
перелінковує під імена модкіта і встановлює. Редактор при цьому мусить бути
закритий — він тримає DLL.

- **UHT-помилки не є `error C…`.** Кожна `UPROPERTY` у структурі, видимій
  редактору/Blueprint, у плагіні, що живе в дереві рушія, мусить мати
  `Category = "..."` — інакше UnrealHeaderTool падає з
  `LogCompile: Error: An explicit Category specifier is required`, збірка
  зупиняється ще до компілятора, а стара DLL лишається на місці. `build.ps1`
  тепер ловить і `LogCompile: Error`, і `: error`; раніше він на такому
  рапортував «готово» зі старим файлом того ж розміру.
