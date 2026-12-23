# Installs everything into this folder and puts a shortcut on the desktop. Run install.bat.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$root = $PSScriptRoot
Set-Location $root
$python = $null
foreach ($v in '3.12', '3.11', '3.10', '3.13') {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $list = (py -0) -join ' '
        if ($list -match [regex]::Escape($v)) { $python = @('py', "-$v"); break }
    }
}
if (-not $python) { Write-Host 'Нужен Python 3.10-3.13: https://www.python.org/downloads/windows/'; exit 1 }
if (-not (Test-Path .venv)) { & $python[0] $python[1] -m venv .venv; if ($LASTEXITCODE) { exit 1 } }
$pip = "$root\.venv\Scripts\python.exe"
Write-Host 'Ставлю библиотеки, около 600 МБ...'
& $pip -m pip install -q --disable-pip-version-check torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE) { exit 1 }
& $pip -m pip install -q --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE) { exit 1 }
$model = "$root\model\v5_6_ru.pt"
$hash = '04CC9B1D08CE38BCAA9D02C488D80D3E6806D17F7EAA7C95982F36A3CBF50B2E'
if (-not (Test-Path $model) -or (Get-FileHash $model).Hash -ne $hash) {
    Write-Host 'Скачиваю голос Silero, 148 МБ (лицензия CC BY-NC 4.0, только некоммерческое использование)...'
    New-Item -ItemType Directory -Force model | Out-Null
    # This server sometimes stops sending and cannot resume, so a stalled download starts again.
    & curl.exe -L --fail --progress-bar --retry 8 --retry-all-errors --retry-delay 5 --connect-timeout 30 --speed-limit 5000 --speed-time 40 -o "$model.part" 'https://models.silero.ai/models/tts/ru/v5_6_ru.pt'
    if ($LASTEXITCODE) { Write-Host 'Сервер с голосом не отвечает, запусти установку позже: сделанное сохранится.'; exit 1 }
    if ((Get-FileHash "$model.part").Hash -ne $hash) { Write-Host 'Голос скачался не полностью, запусти установку ещё раз.'; exit 1 }
    Move-Item -Force "$model.part" $model
}
$link = (New-Object -ComObject WScript.Shell).CreateShortcut([IO.Path]::Combine([Environment]::GetFolderPath('Desktop'), 'Аудиокниги.lnk'))
$link.TargetPath = "$root\.venv\Scripts\pythonw.exe"
$link.Arguments = "`"$root\app.pyw`""
$link.WorkingDirectory = $root
$link.IconLocation = "$root\book.ico,0"
$link.Save()
Write-Host 'Готово. На рабочем столе появился ярлык "Аудиокниги".'
