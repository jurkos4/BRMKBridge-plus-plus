# Builds the BRMKBridge plugin and installs it into the ModKit.
#
# Three steps, each of which once broke and is therefore done explicitly:
#   1. UBT builds the plugin in the engine tree on E: (the ModKit has no compiler).
#   2. Relink against import libraries made from the ModKit's DLLs -
#      otherwise the import table keeps UE4Editor-Core.dll, which is not there.
#   3. Copy the DLL and a .modules file with BuildId "1.0" into the ModKit.
#
# The editor must be closed: it holds the plugin DLL.
#
# ...or -Stage. Windows will not let you OVERWRITE a loaded DLL, but it will let
# you RENAME it. So with -Stage the old DLL, held by the open editor, moves to
# *.old_<time> and the new one takes its place: the running editor keeps using
# the old one (it is already mapped into its memory), the next launch picks
# up the new one. Old copies are removed by the next build, once they are free.
#
# -MaxProc N temporarily limits UBT parallelism (8 by default, from
# BuildConfiguration.xml): on a machine with a 13 GB editor open, eight cl.exe
# with shared PCHs exhaust the memory. The value is restored after the build.

param(
    [switch]$Stage,
    [switch]$NoInstall,
    [int]$MaxProc = 0
)

$ErrorActionPreference = 'Stop'

$SRC     = 'C:\BRMK\BrickRigs\Plugins\BRMKBridge'
$ENGPLUG = 'E:\UE_4.27_src\Engine\Plugins\BRMKBridge'
$MSVC    = 'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.29.30133\bin\Hostx64\x64'
$IMPLIB  = 'E:\brmk_implib'
$OUTDIR  = 'E:\brmk_out'
$DEST    = "$SRC\Binaries\Win64"

$editorRunning = [bool](Get-Process -Name BrickRigsModKitSteam -ErrorAction SilentlyContinue)
if ($editorRunning -and -not $Stage -and -not $NoInstall) {
    throw 'The editor is running - it holds the DLL. Close it first or build with -Stage.'
}
if ($editorRunning) {
    Write-Output 'editor is open: the DLL will be swapped in by renaming (-Stage)'
}

Write-Output '=== 1. syncing sources into the engine tree ==='
Remove-Item "$ENGPLUG\Source" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "$SRC\Source" "$ENGPLUG\Source" -Recurse -Force
Copy-Item "$SRC\BRMKBridge.uplugin" "$ENGPLUG\BRMKBridge.uplugin" -Force

Write-Output '=== 2. build ==='
$log = 'E:\brmk_build.log'
Remove-Item $log -Force -ErrorAction SilentlyContinue
$env:UE_SDKS_ROOT = 'E:\AutoSDK'
$bcfg = 'E:\UE_4.27_src\Engine\Saved\UnrealBuildTool\BuildConfiguration.xml'
$bcfgBackup = $null
if ($MaxProc -gt 0) {
    $bcfgBackup = [IO.File]::ReadAllText($bcfg)
    $limited = [regex]::Replace($bcfgBackup, '<MaxProcessorCount>\d+</MaxProcessorCount>', "<MaxProcessorCount>$MaxProc</MaxProcessorCount>")
    [IO.File]::WriteAllText($bcfg, $limited)
    Write-Output "UBT parallelism limited to $MaxProc"
}
try {
    & cmd.exe /c "set UE_SDKS_ROOT=E:\AutoSDK && `"E:\UE_4.27_src\Engine\Build\BatchFiles\Build.bat`" UE4Editor Win64 Development -WaitMutex -FromMsBuild > `"$log`" 2>&1"
} finally {
    if ($null -ne $bcfgBackup) { [IO.File]::WriteAllText($bcfg, $bcfgBackup) }
}
$errs = (Select-String -Path $log -Pattern 'error C|error LNK|LogCompile: Error|: error' -ErrorAction SilentlyContinue | Measure-Object).Count
if ($errs -gt 0) {
    Write-Output "BUILD ERRORS: $errs"
    Select-String -Path $log -Pattern 'error C|error LNK|LogCompile: Error|: error' | Select-Object -First 8 -ExpandProperty Line
    throw 'build failed'
}
Write-Output 'built without errors'

Write-Output '=== 3. relink against the ModKit DLL names ==='
$rsp = "$ENGPLUG\Intermediate\Build\Win64\UE4Editor\Development\BRMKBridge\UE4Editor-BRMKBridge.dll.response"
$raw = [IO.File]::ReadAllBytes($rsp)
$enc = if ($raw.Length -ge 2 -and (($raw[0] -eq 0xFF -and $raw[1] -eq 0xFE) -or ($raw[0] -eq 0xFE -and $raw[1] -eq 0xFF))) { [Text.Encoding]::Unicode } else { [Text.Encoding]::UTF8 }
$text = $enc.GetString($raw)
$text = [regex]::Replace($text, '"[^"]*[\\/]UE4Editor-([A-Za-z]+)\.lib"', { param($m) '"' + $IMPLIB + '\UE4Editor-' + $m.Groups[1].Value + '.lib"' })
$base = "$OUTDIR\BrickRigsModKitSteam-BRMKBridge"
$text = [regex]::Replace($text, '/OUT:"[^"]*"',    '/OUT:"'    + $base + '.dll"')
$text = [regex]::Replace($text, '/IMPLIB:"[^"]*"', '/IMPLIB:"' + $base + '.lib"')
$text = [regex]::Replace($text, '/PDB:"[^"]*"',    '/PDB:"'    + $base + '.pdb"')
New-Item -ItemType Directory -Force -Path $OUTDIR | Out-Null
[IO.File]::WriteAllText("$OUTDIR\relink.response", $text, [Text.UTF8Encoding]::new($false))

# link needs mt.exe from the Windows SDK, and it is not on PATH
$mt = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin' -Recurse -Filter 'mt.exe' -ErrorAction SilentlyContinue |
      Where-Object { $_.FullName -match '\\x64\\' } | Select-Object -First 1
$env:PATH = $mt.DirectoryName + ';' + $env:PATH
# Do NOT hide linker output. This used to say `| Out-Null`, and when Build.cs
# got a module with no import library, the linker failed with a perfectly clear
# LNK1181 - yet all you could see was "relink produced no DLL", the least
# useful sentence possible. One extra round of debugging for no reason at all.
$linkOut = & "$MSVC\link.exe" "@$OUTDIR\relink.response" 2>&1
if (-not (Test-Path "$base.dll")) {
    Write-Output '--- linker output ---'
    $linkOut | Select-Object -Last 12 | ForEach-Object { Write-Output ('  ' + $_) }
    if ($linkOut -match 'LNK1181') {
        Write-Output ''
        Write-Output 'LNK1181 = missing import library for a module from Build.cs.'
        Write-Output 'Add it to MODULES in make_implibs.py and run:  python make_implibs.py'
        Write-Output 'MODULES must match the dependencies in BRMKBridge.Build.cs.'
    }
    throw 'relink produced no DLL'
}

if ($NoInstall) {
    Write-Output ('built, not installed (-NoInstall): {0}' -f "$base.dll")
    & "$MSVC\dumpbin.exe" /imports "$base.dll" 2>$null |
        Select-String -Pattern '^\s{4}\S+\.dll' | ForEach-Object { '   ' + $_.Line.Trim() }
    exit 0
}

Write-Output '=== 4. installing into the ModKit ==='
New-Item -ItemType Directory -Force -Path $DEST | Out-Null
# Remove old set-aside copies from earlier -Stage runs once nothing holds them.
Get-ChildItem $DEST -Filter '*.old_*' -ErrorAction SilentlyContinue | ForEach-Object {
    try { Remove-Item $_.FullName -Force -ErrorAction Stop } catch { }
}
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
foreach ($ext in @('dll', 'pdb')) {
    $target = Join-Path $DEST "BrickRigsModKitSteam-BRMKBridge.$ext"
    if (-not (Test-Path "$base.$ext")) { continue }
    try {
        Copy-Item "$base.$ext" $target -Force -ErrorAction Stop
    } catch {
        if (-not $Stage) { throw }
        # File held by the editor: renaming is allowed, overwriting is not.
        Rename-Item $target "BrickRigsModKitSteam-BRMKBridge.$ext.old_$stamp" -Force
        Copy-Item "$base.$ext" $target -Force
        Write-Output "  $ext was in use - the old copy was renamed to .old_$stamp"
    }
}
if ($editorRunning) {
    Write-Output 'WARNING: the open editor is still running the OLD DLL. The new functions will appear after it is restarted.'
}
@'
{
	"BuildId": "1.0",
	"Modules":
	{
		"BRMKBridge": "BrickRigsModKitSteam-BRMKBridge.dll"
	}
}
'@ | Set-Content "$DEST\BrickRigsModKitSteam.modules" -Encoding UTF8

Write-Output '=== dependency check ==='
& "$MSVC\dumpbin.exe" /imports "$DEST\BrickRigsModKitSteam-BRMKBridge.dll" 2>$null |
    Select-String -Pattern '^\s{4}\S+\.dll' | ForEach-Object { '   ' + $_.Line.Trim() }
Write-Output ('done: {0:N0} KB' -f ((Get-Item "$DEST\BrickRigsModKitSteam-BRMKBridge.dll").Length/1KB))
