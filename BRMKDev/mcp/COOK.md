# Cooking a Brick Rigs mod (for the AI that does it)

Cook each mod on its own. Never cook the whole project: it takes far longer and one broken mod spoils the others.

## First: which kind is it?

| Kind | Its files are in | Players put it in |
|---|---|---|
| **A. Folder mod**: only own content | `BrickRigs/Mods/MyMod/Content`, asset paths begin with `/MyMod/` | `<game>/BrickRigs/Mods/MyMod` |
| **B. Pak**: replaces the game's own assets, or lives in `/Game/` | `BrickRigs/Content`, asset paths begin with `/Game/` | `<game>/BrickRigs/Content/Paks` |

A folder mod cannot replace a stock asset. If a mod needs both, make both, one after the other.

## Before every cook

1. Stop play, save the mod's assets, then close the editor (`editor_stop`). Two of them on the same files crash or give old results.
2. Ask before closing it if the user has unsaved work. Never cook two mods at once.
3. Run one block at a time in PowerShell. Start each one with these lines, set for this computer (the kit's place is `kit` in `config.json`). A cook takes minutes: run it in the background.

```powershell setup
$KIT  = 'C:\BRMK\BRMK-Windows-1.11.7\BrickRigs'
$MOD  = 'MyMod'
$OUT  = "C:\BRMK\pak\$MOD"
$UPAK = 'C:\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe'
```

`UnrealPak.exe` comes with Unreal Engine 4.27, not with the ModKit. If there is none on this computer, ask the user; do not download one unasked.

## A. Folder mod

It needs `Mods/MyMod/MyMod.uplugin` with `"CanContainContent": true`.

`-cooksinglepackagenorefs` with the list of the mod's own assets keeps it to this one mod. With any other switch everything the game loads at its start is cooked along (seen: 14,000 packages for a mod of one). It also means: only what is in the list gets cooked. If the mod uses something from `/Game/` that the game does not have, add it to `$own`. Windows allows about 32,000 letters in a command: cook several hundred assets in parts.

Cook:

```powershell folder-cook
$root = "$KIT\Mods\$MOD\Content\"
$own = Get-ChildItem $root -Recurse -File -Include *.uasset, *.umap | ForEach-Object { "/$MOD/" + $_.FullName.Substring($root.Length).Replace('\', '/') -replace '\.\w+$' }
$LOG = "$KIT\Saved\Logs\cook_$MOD.log"
& "$KIT\Binaries\Win64\BrickRigsModKitSteam-Cmd.exe" "$KIT\BrickRigs.uproject" -run=Cook -targetplatform=WindowsNoEditor "-DLCName=$MOD" -BasedOnReleaseVersion=Latest -cooksinglepackagenorefs "-map=$($own -join '+')" -unattended -nopause -nosplash -NoAssetRegistryCache "-abslog=$LOG" | Out-Null
if (Select-String -Path $LOG -Pattern 'LogCook: Display: Done!' -Quiet) { 'cooked' } else { 'NOT COOKED, read ' + $LOG }
Select-String -Path $LOG -Pattern "(Error|Warning):.*/$MOD/" | Select-Object -First 25 -ExpandProperty Line
```

Pack:

```powershell folder-pack
$SRC = "$KIT\Mods\$MOD"; $C = "$SRC\Saved\Cooked\WindowsNoEditor\BrickRigs\Mods\$MOD"
$PAK = "$OUT\Content\Paks\WindowsNoEditor\${MOD}BrickRigs-WindowsNoEditor.pak"
New-Item -ItemType Directory -Force (Split-Path $PAK) | Out-Null
$files = Get-ChildItem $C -Recurse -File | Where-Object FullName -notmatch '\\Metadata\\' | ForEach-Object { '"{0}" "../../../BrickRigs/Mods/{1}/{2}"' -f $_.FullName, $MOD, $_.FullName.Substring($C.Length + 1).Replace('\', '/') }
[IO.File]::WriteAllLines("$OUT.txt", [string[]]$files)
& $UPAK $PAK "-create=$OUT.txt" -compress | Select-Object -Last 3
Copy-Item "$SRC\$MOD.uplugin" $OUT -Force
$have = Get-ChildItem $C -Recurse -Filter *.uasset | ForEach-Object BaseName
Get-ChildItem "$SRC\Content" -Recurse -Filter *.uasset | Where-Object { $_.BaseName -notin $have } | ForEach-Object { 'NOT COOKED: ' + $_.Name }
```

The finished mod is the folder `$OUT`. The pak's name must be exactly like that, and `AssetRegistry.bin` must be in it.

## B. Pak

List every package of the mod: what it replaces and its own new ones. Nothing else goes in.

Cook:

```powershell pak-cook
$PACKAGES = '/Game/MyMod/BP_Thing', '/Game/MyMod/M_Thing'
$LOG = "$KIT\Saved\Logs\cook_$MOD.log"
& "$KIT\Binaries\Win64\BrickRigsModKitSteam-Cmd.exe" "$KIT\BrickRigs.uproject" -run=Cook -targetplatform=WindowsNoEditor -cooksinglepackagenorefs -iterate "-map=$($PACKAGES -join '+')" -unattended -nopause -nosplash -NoAssetRegistryCache "-abslog=$LOG" | Out-Null
if (Select-String -Path $LOG -Pattern 'LogCook: Display: Done!' -Quiet) { 'cooked' } else { 'NOT COOKED, read ' + $LOG }
```

Pack (`$PACKAGES` as above; the name ends in `_P`, or it does not replace anything):

```powershell pak-pack
$C = "$KIT\Saved\Cooked\WindowsNoEditor\BrickRigs\Content"; $list = @()
foreach ($p in $PACKAGES) {
  $rel = $p.Substring(6); $src = Get-Item "$KIT\Content\$rel.uasset", "$KIT\Content\$rel.umap" -ErrorAction SilentlyContinue | Select-Object -First 1
  $f = foreach ($e in 'uasset', 'umap', 'uexp', 'ubulk') { Get-Item "$C\$rel.$e" -ErrorAction SilentlyContinue }
  if (-not $f) { "NOT COOKED: $p"; continue }
  if ($src.LastWriteTime -gt ($f | Sort-Object LastWriteTime | Select-Object -Last 1).LastWriteTime) { "OLD, cook again: $p" }
  $list += $f | ForEach-Object { '"{0}" "../../../BrickRigs/Content/{1}{2}"' -f $_.FullName, $rel, $_.Extension }
}
New-Item -ItemType Directory -Force (Split-Path $OUT) | Out-Null
[IO.File]::WriteAllLines("$OUT.txt", [string[]]$list)
& $UPAK "${OUT}_P.pak" "-create=$OUT.txt" -compress | Select-Object -Last 3
```

## Check it

```powershell list
& $UPAK "${OUT}_P.pak" -List
```

For a folder mod give the long pak name instead. Compare the list with what should be in it.

- The program's exit code means little: other mods in the project make it 1 although yours is fine. Trust `Done!` in the log, the lines about your mod, and the file list.
- "failed to compile" for a material is only a Warning in the log, but the thing is invisible or grey in the game.
- If you replace a master material, also cook and ship the stock material instances that use it. Else the game draws nothing where they are.
- Something from `/Game/` that the mod uses but the game does not have must be shipped too, else it is missing in the game.
- Ship only what is the mod's. Two paks with the same stock asset fight, and the last name in the alphabet wins (`mod_conflicts`).
- Cooked before and now everything is cooked again? Playing with Alt+P changes the project's settings, which throws the cache away. It only costs time.

## Install

Ask the user first. The game must be closed. Keep the old version beside it, copy, then compare the two files. Then try it in the real game: the editor finds things that the pak lacks.
