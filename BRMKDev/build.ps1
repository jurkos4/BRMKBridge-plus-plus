# Builds BRMK Dev and installs it into the ModKit.
#   1. UBT builds the plugin inside a throwaway host project ($HOST_) against the installed UE 4.27.
#   2. Relink against import libraries made from the ModKit DLLs (the ModKit names them
#      BrickRigsModKitSteam-*.dll, not UE4Editor-*.dll).
#   3. Copy DLL + .modules (BuildId 1.0) + Python scripts + resources into the ModKit's Plugins folder.
# The editor holds the DLL: close it, or use -Stage (rename the loaded DLL, new one is used on next start).
param([switch]$Stage, [switch]$NoInstall)
$ErrorActionPreference = 'Stop'

$SRC    = $PSScriptRoot
$HOST_  = "$env:USERPROFILE\.brmkdev_build"          # on the SSD: from the hard disk the 1.2 GB precompiled header took 7 minutes to page in
$CFG    = Get-Content "$SRC\mcp\config.json" -Raw | ConvertFrom-Json          # where things are on this computer
$ENGINE = $CFG.engine
$MSVC   = $CFG.msvc
$KIT    = "$($CFG.kit)\BrickRigs"
$IMPLIB = "$SRC\_implib"
$OUTDIR = "$SRC\_out"
$DEST   = "$KIT\Plugins\BRMKDev"
# Must match the dependencies in BRMKDev.Build.cs.
$MODULES = 'Core','CoreUObject','Engine','UnrealEd','BlueprintGraph','InputCore','Slate','SlateCore','Json','UMG'

$editorRunning = [bool](Get-Process -Name BrickRigsModKitSteam -ErrorAction SilentlyContinue)
if ($editorRunning -and -not $Stage -and -not $NoInstall) { throw 'The editor is running - close it or use -Stage.' }

Write-Output '=== 1. build ==='
New-Item -ItemType Directory -Force "$HOST_\Plugins\BRMKDev" | Out-Null
if (-not (Test-Path "$HOST_\DevHost.uproject")) {
    '{ "FileVersion": 3, "EngineAssociation": "4.27", "Plugins": [ { "Name": "BRMKDev", "Enabled": true } ] }' |
        Set-Content "$HOST_\DevHost.uproject" -Encoding ASCII
}
Remove-Item "$HOST_\Plugins\BRMKDev\Source" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "$SRC\Source" "$HOST_\Plugins\BRMKDev\Source" -Recurse
Copy-Item "$SRC\BRMKDev.uplugin" "$HOST_\Plugins\BRMKDev\" -Force
$log = "$SRC\ubt.log"
& "$ENGINE\Binaries\DotNET\UnrealBuildTool.exe" UE4Editor Win64 Development -Project="$HOST_\DevHost.uproject" -WaitMutex -NoHotReload *> $log
if ($LASTEXITCODE -ne 0) {
    Select-String -Path $log -Pattern 'error' | Select-Object -First 10 -ExpandProperty Line
    throw "UBT failed ($LASTEXITCODE), see $log"
}
Write-Output 'compiled'

Write-Output '=== 2. relink against the ModKit DLLs ==='
python "$SRC\make_implibs.py" "$KIT\Binaries\Win64" $IMPLIB $MSVC @MODULES
if ($LASTEXITCODE -ne 0) { throw 'make_implibs failed' }
$rsp = "$HOST_\Plugins\BRMKDev\Intermediate\Build\Win64\UE4Editor\Development\BRMKDev\UE4Editor-BRMKDev.dll.response"
$raw = [IO.File]::ReadAllBytes($rsp)
$enc = if ($raw.Length -ge 2 -and $raw[0] -eq 0xFF -and $raw[1] -eq 0xFE) { [Text.Encoding]::Unicode } else { [Text.Encoding]::UTF8 }
$text = $enc.GetString($raw)
$text = [regex]::Replace($text, '"[^"]*[\\/]UE4Editor-([A-Za-z]+)\.lib"', {
    param($m)
    $n = $m.Groups[1].Value
    if ($n -eq 'BRMKDev') { return $m.Value }
    '"' + $IMPLIB + '\UE4Editor-' + $n + '.lib"'
})
$base = "$OUTDIR\BrickRigsModKitSteam-BRMKDev"
$text = [regex]::Replace($text, '/OUT:"[^"]*"',    '/OUT:"'    + $base + '.dll"')
$text = [regex]::Replace($text, '/IMPLIB:"[^"]*"', '/IMPLIB:"' + $base + '.lib"')
$text = [regex]::Replace($text, '/PDB:"[^"]*"',    '/PDB:"'    + $base + '.pdb"')
$text += "`r`n/PDBALTPATH:%_PDB%"          # no folder names of this computer inside the DLL
New-Item -ItemType Directory -Force $OUTDIR | Out-Null
Remove-Item "$base.dll" -ErrorAction SilentlyContinue
[IO.File]::WriteAllText("$OUTDIR\relink.response", $text, [Text.UTF8Encoding]::new($false))
$mt = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin' -Recurse -Filter 'mt.exe' -ErrorAction SilentlyContinue |
      Where-Object { $_.FullName -match '\\x64\\' } | Select-Object -First 1
$env:PATH = $mt.DirectoryName + ';' + $env:PATH
$linkOut = & "$MSVC\link.exe" "@$OUTDIR\relink.response" 2>&1
if (-not (Test-Path "$base.dll")) {
    $linkOut | Select-Object -Last 12 | ForEach-Object { Write-Output ('  ' + $_) }
    throw 'relink produced no DLL (LNK1181 = a Build.cs module missing from $MODULES)'
}
$imports = & "$MSVC\dumpbin.exe" /imports "$base.dll" | Select-String -Pattern '^\s{4}\S+\.dll' | ForEach-Object { $_.Line.Trim() }
$imports | ForEach-Object { "   $_" }
if ($imports -match '^UE4Editor-') { throw 'the DLL still imports UE4Editor-*.dll' }
if ($NoInstall) { Write-Output "built, not installed: $base.dll"; exit 0 }

Write-Output '=== 3. install ==='
New-Item -ItemType Directory -Force "$DEST\Binaries\Win64" | Out-Null
Get-ChildItem "$DEST\Binaries\Win64" -Filter '*.old_*' -ErrorAction SilentlyContinue | ForEach-Object { try { Remove-Item $_.FullName -Force } catch { } }
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
foreach ($ext in 'dll', 'pdb') {
    $target = "$DEST\Binaries\Win64\BrickRigsModKitSteam-BRMKDev.$ext"
    try { Copy-Item "$base.$ext" $target -Force -ErrorAction Stop }
    catch {
        if (-not $Stage) { throw }
        Rename-Item $target "BrickRigsModKitSteam-BRMKDev.$ext.old_$stamp" -Force
        Copy-Item "$base.$ext" $target -Force
    }
}
'{ "BuildId": "1.0", "Modules": { "BRMKDev": "BrickRigsModKitSteam-BRMKDev.dll" } }' |
    Set-Content "$DEST\Binaries\Win64\BrickRigsModKitSteam.modules" -Encoding ASCII
Copy-Item "$SRC\BRMKDev.uplugin" $DEST -Force
Write-Output "installed into $DEST"
if ($editorRunning) { Write-Output 'NOTE: the open editor still runs the old DLL until restarted.' }
