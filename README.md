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
T.compile_blueprint(bp)                 # повертає кількість помилок
T.mark_modified(bp)
```

`paste_nodes` приймає той самий текст, що й звичайне копіювання вузлів у
редакторі, тому граф зручно генерувати скриптом. Приклад — драбина з мода
Mirage: подія перекриття -> каст до `Character` -> компонент руху -> режим
`Flying` -> ланцюг налаштувань швидкості й гальмування. 14 вузлів, повністю
згенерованих кодом.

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
це імена з UE5. Клас `EditorPerformanceSettings` не експонований у Python, тож
зі скрипта його не виставити: або галочка в UI, або конфіг.

Щоб налаштування пережило перезапуски, краще писати не в `Saved/Config`
(редактор перезаписує його при виході), а в конфіг проєкту
`BrickRigs/Config/DefaultEditorPerProjectUserSettings.ini`:

```ini
[/Script/UnrealEd.EditorPerformanceSettings]
bThrottleCPUWhenNotForeground=False
bMonitorEditorPerformance=False
```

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
* `imported_material_slot_name` у `StaticMaterial` доступний ЛИШЕ в
  конструкторі, після створення він read-only.

Стаб так само чесно показує, чого в збірці **немає** — саме з нього видно, що
`EditorPerformanceSettings` не експонований, і тому налаштування вище правиться
конфігом, а не скриптом.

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

Далі `build.ps1` робить усе: синхронізує сирці в дерево рушія, збирає,
перелінковує під імена модкіта і встановлює. Редактор при цьому мусить бути
закритий — він тримає DLL.
