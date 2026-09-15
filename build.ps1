# Збірка плагіна BRMKBridge і встановлення в модкіт.
#
# Три кроки, кожен з яких колись зламався і тому робиться явно:
#   1. UBT збирає плагін у дереві рушія на E: (у модкіті компілятора нема).
#   2. Перелінковка проти імпортних бібліотек, зроблених із DLL модкіта -
#      інакше в таблиці імпорту лишиться UE4Editor-Core.dll, якого там нема.
#   3. Копіювання DLL і .modules з BuildId "1.0" у модкіт.
#
# Редактор мусить бути закритий: він тримає DLL плагіна.
#
# ...або -Stage. Windows не дає ПЕРЕЗАПИСАТИ завантажену DLL, але дає її
# ПЕРЕЙМЕНУВАТИ. Тому з -Stage стара DLL, яку тримає відкритий редактор,
# переїжджає в *.old_<час>, а нова лягає на її місце: поточний редактор далі
# працює зі старою (вона в нього вже відображена в пам'ять), наступний запуск
# бере нову. Старі копії прибираються при наступній збірці, коли вже вільні.
#
# -MaxProc N тимчасово обмежує паралельність UBT (типово 8 з
# BuildConfiguration.xml): на машині з відкритим редактором на 13 ГБ вісім
# cl.exe зі спільними PCH вичерпують пам'ять. Після збірки значення повертається.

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
    throw 'Редактор запущений - він тримає DLL. Спершу закрий його або збирай з -Stage.'
}
if ($editorRunning) {
    Write-Output 'редактор відкритий: DLL буде підкладена через перейменування (-Stage)'
}

Write-Output '=== 1. синхронізую сирці в дерево рушія ==='
Remove-Item "$ENGPLUG\Source" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "$SRC\Source" "$ENGPLUG\Source" -Recurse -Force
Copy-Item "$SRC\BRMKBridge.uplugin" "$ENGPLUG\BRMKBridge.uplugin" -Force

Write-Output '=== 2. збірка ==='
$log = 'E:\brmk_build.log'
Remove-Item $log -Force -ErrorAction SilentlyContinue
$env:UE_SDKS_ROOT = 'E:\AutoSDK'
$bcfg = 'E:\UE_4.27_src\Engine\Saved\UnrealBuildTool\BuildConfiguration.xml'
$bcfgBackup = $null
if ($MaxProc -gt 0) {
    $bcfgBackup = [IO.File]::ReadAllText($bcfg)
    $limited = [regex]::Replace($bcfgBackup, '<MaxProcessorCount>\d+</MaxProcessorCount>', "<MaxProcessorCount>$MaxProc</MaxProcessorCount>")
    [IO.File]::WriteAllText($bcfg, $limited)
    Write-Output "паралельність UBT обмежено до $MaxProc"
}
try {
    & cmd.exe /c "set UE_SDKS_ROOT=E:\AutoSDK && `"E:\UE_4.27_src\Engine\Build\BatchFiles\Build.bat`" UE4Editor Win64 Development -WaitMutex -FromMsBuild > `"$log`" 2>&1"
} finally {
    if ($null -ne $bcfgBackup) { [IO.File]::WriteAllText($bcfg, $bcfgBackup) }
}
$errs = (Select-String -Path $log -Pattern 'error C|error LNK|LogCompile: Error|: error' -ErrorAction SilentlyContinue | Measure-Object).Count
if ($errs -gt 0) {
    Write-Output "ПОМИЛКИ ЗБІРКИ: $errs"
    Select-String -Path $log -Pattern 'error C|error LNK|LogCompile: Error|: error' | Select-Object -First 8 -ExpandProperty Line
    throw 'збірка не пройшла'
}
Write-Output 'зібрано без помилок'

Write-Output '=== 3. перелінковка під імена модкіта ==='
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

# link потребує mt.exe з Windows SDK, а він не на PATH
$mt = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin' -Recurse -Filter 'mt.exe' -ErrorAction SilentlyContinue |
      Where-Object { $_.FullName -match '\\x64\\' } | Select-Object -First 1
$env:PATH = $mt.DirectoryName + ';' + $env:PATH
# Вивід лінкера НЕ ховати. Раніше тут стояло `| Out-Null`, і коли в Build.cs
# зʼявився модуль без імпортної бібліотеки, лінкер падав із цілком зрозумілим
# LNK1181 - а видно було лише «перелінковка не дала DLL», тобто найменш
# корисне речення з можливих. Одне зайве коло налагодження на рівному місці.
$linkOut = & "$MSVC\link.exe" "@$OUTDIR\relink.response" 2>&1
if (-not (Test-Path "$base.dll")) {
    Write-Output '--- вивід лінкера ---'
    $linkOut | Select-Object -Last 12 | ForEach-Object { Write-Output ('  ' + $_) }
    if ($linkOut -match 'LNK1181') {
        Write-Output ''
        Write-Output 'LNK1181 = бракує імпортної бібліотеки для модуля з Build.cs.'
        Write-Output 'Додай його у MODULES у make_implibs.py і запусти:  python make_implibs.py'
        Write-Output 'MODULES мусить збігатися з залежностями у BRMKBridge.Build.cs.'
    }
    throw 'перелінковка не дала DLL'
}

if ($NoInstall) {
    Write-Output ('зібрано, не встановлено (-NoInstall): {0}' -f "$base.dll")
    & "$MSVC\dumpbin.exe" /imports "$base.dll" 2>$null |
        Select-String -Pattern '^\s{4}\S+\.dll' | ForEach-Object { '   ' + $_.Line.Trim() }
    exit 0
}

Write-Output '=== 4. встановлення в модкіт ==='
New-Item -ItemType Directory -Force -Path $DEST | Out-Null
# Прибрати відкладені старі копії з попередніх -Stage, які вже ніхто не тримає.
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
        # Файл зайнятий редактором: перейменувати дозволено, перезаписати - ні.
        Rename-Item $target "BrickRigsModKitSteam-BRMKBridge.$ext.old_$stamp" -Force
        Copy-Item "$base.$ext" $target -Force
        Write-Output "  $ext був зайнятий - стару копію перейменовано в .old_$stamp"
    }
}
if ($editorRunning) {
    Write-Output 'УВАГА: відкритий редактор досі працює зі СТАРОЮ DLL. Нові функції з''являться після його перезапуску.'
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

Write-Output '=== перевірка залежностей ==='
& "$MSVC\dumpbin.exe" /imports "$DEST\BrickRigsModKitSteam-BRMKBridge.dll" 2>$null |
    Select-String -Pattern '^\s{4}\S+\.dll' | ForEach-Object { '   ' + $_.Line.Trim() }
Write-Output ('готово: {0:N0} КБ' -f ((Get-Item "$DEST\BrickRigsModKitSteam-BRMKBridge.dll").Length/1KB))
