<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/logo-dark.png">
  <img alt="BRMKBridge++" src=".github/img/logo-light.png" width="820">
</picture>
</h1>

**A fork of [BRMKBridge](https://kilivanchik.cc/Kilivanchik/BRMKBridge) by Kilivanchik**, for the Brick Rigs ModKit (Unreal Engine 4.27). For any mod: items, vehicles, maps, game modes.
The bridge lets an AI agent reach what the ModKit's Python cannot. BRMKBridge++ keeps all of that and adds a second plugin and 54 tools (30 shown at once, the rest through `help`), so that Claude can also *play* your mod, test it in multiplayer, film it and fix it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/hello-dark.png">
  <img alt="Clawd: Clawd says hello" src=".github/img/hello-light.png">
</picture>


<p align="center"><img alt="Four simulated players grab, drop and throw items while Clawd's window shows the sessions at work" src=".github/img/swarm-live.webp" width="920"></p>

> Unofficial, not affiliated with Fluppisoft or Anthropic.

## Install

You need Windows, the Brick Rigs ModKit, [Python 3.10 or newer](https://www.python.org/downloads/) (tick *Add python.exe to PATH*) and [Claude Code](https://claude.com/claude-code) or another program that speaks MCP. Nothing has to be compiled.

1. Download this repository (green **Code** button, **Download ZIP**) and unpack it where it can stay.
2. Close the ModKit and double-click **`install.bat`**. It finds the ModKit, or asks you for its folder.
3. Start the ModKit, open a **new** Claude session and say: *"Check the ModKit editor with brmk-dev"*.

The installer copies the two plugins, switches them and the editor's Python on, lets the editor listen **to this computer only**, and registers the tools with Claude Code. For other programs it prints the text to paste.

**Something does not work?** `install.bat --check` looks at every part and tells you in plain words what to do. It changes nothing.
**A new version?** The window shows it; one click installs it, or `install.bat --update`. Your settings and your own tests stay.
**Enough of it?** `install.bat --undo` puts everything back as it was. `install.bat --kit "D:\My\ModKit"` names the folder yourself.

## Things you can say to Claude

- "Test my gun with three players and film it."
- "Let the swarm play with my mod for a minute. What breaks?"
- "Does my door also work for somebody who joins late?"
- "Make a lamp that switches on when a player comes near."
- "Why does nothing happen when I press E? Find out and fix it."
- "Bring in this model from Blender, make it an item, and update it every time I save."
- "My explosion looks weak. Show me before and after."
- "Did my mod get slower since the last version?"
- "Keep a safe copy first, then rebuild the turret. If I don't like it, go back."
- "Is there another mod that changes the same files as mine?"
- "Build the mod and write the change list."

## What is new

### It plays your mod
<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/swarm-dark.png">
  <img alt="Clawd: Player swarm" src=".github/img/swarm-light.png">
</picture>

`swarm` finds your mod's items and usable things by itself, checks general rules after every step (what worked once works again, dropped things fall, host and players agree, nobody gets stuck, no new errors), and shortens a bug to the fewest steps that still cause it.

<details>
<summary><b>All 30 players and 4 moods</b></summary>

| | Player | What they do |
|---|---|---|
| **Everyday** | `player` | a bit of everything |
| | `hoarder` | takes, stows, drops and picks up items without end |
| | `gunner` | uses everything that can be manned, and shoots |
| | `fiddler` | presses all keys, clicks through windows, builds |
| | `griefer` | shoots, dies, and deletes vehicles with people in them |
| **Careless** | `masher` | two or three keys at once, again before the first has done its work |
| | `quitter` | begins something and changes their mind halfway |
| | `newbie` | uses things in the wrong place and the wrong order |
| | `afk` | does nothing for long, wherever they are |
| | `looper` | the same thing up to 50 times: what piles up? |
| **Troublemakers** | `thief` | wants what somebody else is using, in the same moment |
| | `shadow` | does what another player does, a moment later |
| | `blocker` | stands in front of, behind and on top of people |
| | `traitor` | shoots at whoever is busy |
| | `saboteur` | makes the thing somebody is using vanish under them |
| | `spammer` | puts down as many as possible, and then some |
| **Specialists** | `crew` | stays at one thing and works it properly |
| | `medic` | works on vehicles while they stand, roll or go |
| | `pilot` | flies |
| | `spotter` | lives in windows and marks things |
| | `builder` | builds in the vehicle editor |
| | `driver` | drives, takes others along, turns the vehicle over |
| | `quartermaster` | counts their things, swaps them about, counts again |
| **Awkward** | `laggy` | 180 ms lag, jitter and lost packets |
| | `rejoiner` | loses the connection while using something, and comes back |
| | `latecomer` | joins when things have already happened |
| | `dead man` | dies halfway through something |
| | `explorer` | takes their things to odd places |
| | `turncoat` | changes sides with everything they have |
| | `inspector` | does little and compares what every player sees |

| Mood | |
|---|---|
| `calm` | takes their time |
| `normal` | |
| `rushed` | hardly waits, breaks things off more often |
| `panicking` | never waits, presses everything |

Mix them as you like: `who=["thief", "crew:panicking", "laggy"]`. Your mod can add its own actions and rules.

</details>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/players-dark.png">
  <img alt="Clawd: Real multiplayer" src=".github/img/players-light.png">
</picture>

`play_start` `play_act` `play_status` `play_control`

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/sides-dark.png">
  <img alt="Clawd: Three sides" src=".github/img/sides-light.png">
</picture>

`test_run` `test_all` `test_sides` · tests are short Python files, see [BRMKDev/mcp/tests](BRMKDev/mcp/tests)

### It sees what happened
<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/film-dark.png">
  <img alt="Clawd: Films with an eye" src=".github/img/film-light.png">
</picture>

`test_film`

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/flight-dark.png">
  <img alt="Clawd: Flight recorder" src=".github/img/flight-light.png">
</picture>

Comes by itself with every test that fails.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/camera-dark.png">
  <img alt="Clawd: Free camera" src=".github/img/camera-light.png">
</picture>

`play_camera` `play_view` `editor_shot`

### It builds
<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/graph-dark.png">
  <img alt="Clawd: Blueprints as text" src=".github/img/graph-light.png">
</picture>

`bp_read` `bp_write` `bp_rewrite` `bp_edit` `bp_trace` `bp_history` `bp_guard` `graph`

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/address-dark.png">
  <img alt="Clawd: One address" src=".github/img/address-light.png">
</picture>

`look` `change` `do` `structure` `help` · also `material` `effect` `widget` `animation` `scene`

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/undo-dark.png">
  <img alt="Clawd: Undo a whole build" src=".github/img/undo-light.png">
</picture>

`build_point` keeps a whole folder; with `restore` changed and deleted assets come back, and it lists what is new since.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/import-dark.png">
  <img alt="Clawd: In and out" src=".github/img/import-light.png">
</picture>

`import_file` `export_asset` `convert` `from_blender` `live_link` `sounds`

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/mods-dark.png">
  <img alt="Clawd: Safe releases" src=".github/img/mods-light.png">
</picture>

`mod_conflicts` `update_check` `cook_help` `release` `bug` `perf` `map_check`

`speed_check` measures every item of your mod and names what got slower since the last version.

### It behaves on your computer
<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/mouse-dark.png">
  <img alt="Clawd: Hands off your mouse" src=".github/img/mouse-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/queue-dark.png">
  <img alt="Clawd: Who is working? A window with all Claude sessions, Pause and Stop" src=".github/img/queue-light.png">
</picture>

`panel` opens the window, `line` tells Claude the same. The names of your sessions stay on your computer.
A click on a session shows its newest picture or film, a click on a test what happened in it. When a job of more than a minute is done, or the ModKit waits for an answer, Windows tells you, but never over a fullscreen game.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/img/memory-dark.png">
  <img alt="Clawd: No more full memory" src=".github/img/memory-light.png">
</picture>


The boxes with text are shortened examples of what the tools say.

## Good to know

- **Cooking:** Claude cooks each mod on its own, in about a minute, from [written instructions](BRMKDev/mcp/COOK.md) (`cook_help`). It needs `UnrealPak.exe` from Unreal Engine 4.27; its place goes into `BRMKDev/mcp/config.json`.
- **Blender** has to be installed for `from_blender`, `live_link` and `.blend` files. `ffmpeg` is needed for films.
- **Built for Mod Kit 1.11.7.** After a game update the plugins may have to be built again: `BRMKDev/build.ps1`.

## What is where

| | |
|---|---|
| `Source/BRMKBridge`, `Binaries` | the original bridge, unchanged. [Its full manual](docs/BRIDGE.md) |
| `BRMKDev` | the second plugin: play sessions, keys, cameras, graphs as text |
| `BRMKDev/mcp` | the tools (MCP server, plain Python, no packages needed) |
| `install.bat`, `install.py` | the installer |

## Credits

- **Kilivanchik**: [BRMKBridge](https://kilivanchik.cc/Kilivanchik/BRMKBridge), whose full history is kept here, and `ue_live.py` from the [BRMK Claude plugin](https://kilivanchik.cc/Kilivanchik/brmk-claude-plugin) (MIT).
- **jurkos4**: BRMKBridge++, made with Claude Code.
- **ebge**: helped with the code.
- Clawd belongs to Anthropic; here he is a fan drawing made of squares.

BRMKBridge has no licence file yet, so this fork does not add one for it: ask its author before reusing that part.
