[CmdletBinding()]
param(
    [switch]$RebuildPayload
)

$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$InstallerDir = $PSScriptRoot
$PayloadDir = Join-Path $ProjectRoot "dist_candidate\Tingyin"
$SetupPath = Join-Path $ProjectRoot "dist_candidate\Tingyin-Setup.exe"

# 中间文件与缓存全部留在仓库内，不写系统盘。
$BuildTemp = Join-Path $ProjectRoot "build\tmp"
New-Item -ItemType Directory -Path $BuildTemp -Force | Out-Null
$PreviousTemp = $env:TEMP
$PreviousTmp = $env:TMP
$env:TEMP = $BuildTemp
$env:TMP = $BuildTemp
$env:PYINSTALLER_CONFIG_DIR = Join-Path $ProjectRoot "build\pyinstaller-cache"
$NsisCandidates = @(
    (Join-Path $ProjectRoot "build\installer-tools\NSIS\Bin\makensis.exe"),
    (Join-Path $ProjectRoot "build\installer-tools\NSIS\makensis.exe")
)

function Fail([string]$Message) {
    Write-Host "错误：$Message" -ForegroundColor Red
    exit 1
}

$Makensis = $NsisCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Makensis) {
    Fail "找不到 makensis.exe。请恢复 build\installer-tools\NSIS。"
}

if ($RebuildPayload) {
    Write-Host "重新生成 dist_candidate\Tingyin ..."
    Push-Location $ProjectRoot
    try {
        python -m PyInstaller --noconfirm --clean `
            --distpath (Join-Path $ProjectRoot "dist_candidate") `
            --workpath (Join-Path $ProjectRoot "build\pyinstaller") `
            (Join-Path $ProjectRoot "watermark.spec")
        if ($LASTEXITCODE -ne 0) {
            Fail "PyInstaller 生成程序目录失败。"
        }
    } finally {
        Pop-Location
    }
}

if (-not (Test-Path -LiteralPath (Join-Path $PayloadDir "Tingyin.exe"))) {
    Fail "缺少 dist_candidate\Tingyin\Tingyin.exe。请使用 -RebuildPayload 重新生成。"
}

$PayloadRuntime = Join-Path $PayloadDir "runtime"
if (-not (Test-Path -LiteralPath (Join-Path $PayloadRuntime "audiowmark.exe"))) {
    $SourceRuntime = Join-Path $ProjectRoot "runtime"
    if (-not (Test-Path -LiteralPath (Join-Path $SourceRuntime "audiowmark.exe"))) {
        Fail "缺少 runtime\audiowmark.exe。"
    }
    Copy-Item -LiteralPath $SourceRuntime -Destination $PayloadRuntime -Recurse -Force
}

Copy-Item -LiteralPath (Join-Path $ProjectRoot "LICENSE") `
    -Destination (Join-Path $PayloadDir "COPYING") -Force

$SourceBundle = Get-ChildItem -LiteralPath $PayloadDir -Filter "audiowmark-*-src.tar.gz" -File -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $SourceBundle) {
    $Audiowmark = Join-Path $ProjectRoot "audiowmark"
    if (-not (Test-Path -LiteralPath (Join-Path $Audiowmark "COPYING"))) {
        Fail "缺少已固定的 audiowmark 源码，无法生成 GPL 源码包。"
    }
    $SourceBundlePath = Join-Path $PayloadDir "audiowmark-0.6.5-src.tar.gz"
    $env:TINGYIN_AWM = $Audiowmark
    $env:TINGYIN_AWM_TAR = $SourceBundlePath
    @'
import os, tarfile
root = os.environ["TINGYIN_AWM"]
dest = os.environ["TINGYIN_AWM_TAR"]
prefix = "audiowmark-0.6.5/"
with tarfile.open(dest, "w:gz", format=tarfile.GNU_FORMAT) as tar:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name != ".git"]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            tar.add(full, arcname=prefix + rel, recursive=False)
'@ | python -
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $SourceBundlePath)) {
        Fail "生成 audiowmark 源码包失败。"
    }
}

$RequiredFiles = @(
    "Tingyin.exe",
    "COPYING",
    "runtime\audiowmark.exe",
    "runtime\ffmpeg.exe",
    "runtime\ffprobe.exe",
    "runtime\videowmark.exe",
    "audiowmark-0.6.5-src.tar.gz"
)
foreach ($RelativePath in $RequiredFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $PayloadDir $RelativePath))) {
        Fail "安装内容缺少 $RelativePath。"
    }
}

Write-Host "正在生成 Tingyin-Setup.exe ..."
Push-Location $InstallerDir
try {
    & $Makensis /V2 "Tingyin.nsi"
    if ($LASTEXITCODE -ne 0) {
        Fail "NSIS 打包失败。"
    }
} finally {
    Pop-Location
    $env:TEMP = $PreviousTemp
    $env:TMP = $PreviousTmp
}

if (-not (Test-Path -LiteralPath $SetupPath)) {
    Fail "NSIS 结束但没有找到 $SetupPath。"
}

$Setup = Get-Item -LiteralPath $SetupPath
$Hash = (Get-FileHash -LiteralPath $SetupPath -Algorithm SHA256).Hash
Write-Host ""
Write-Host "安装包已生成" -ForegroundColor Green
Write-Host "路径：$($Setup.FullName)"
Write-Host "大小：$($Setup.Length) 字节"
Write-Host "SHA-256：$Hash"
