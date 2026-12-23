# Build the Windows bundle. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
$ErrorActionPreference = "Stop"

python -m pip install --upgrade pip
python -m pip install -c packaging\constraints.txt -e ".[gui,winocr]" pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

pyinstaller --noconfirm --clean --windowed `
    --name HexAram `
    --icon packaging\app.ico `
    --paths src `
    --add-data "src\hexaram\ui\assets;hexaram\ui\assets" `
    --collect-submodules winrt `
    --collect-binaries winrt `
    --hidden-import winrt.windows.media.ocr `
    --hidden-import winrt.windows.globalization `
    --hidden-import winrt.windows.graphics.imaging `
    --hidden-import winrt.windows.storage.streams `
    --hidden-import winrt.windows.foundation `
    --hidden-import winrt.windows.foundation.collections `
    --exclude-module PIL._avif `
    --exclude-module PIL.AvifImagePlugin `
    --exclude-module PIL._webp `
    --exclude-module PIL.WebPImagePlugin `
    --exclude-module PIL._imagingcms `
    --exclude-module PIL.ImageCms `
    --exclude-module tkinter `
    packaging\launcher.py

# 删掉用不到的 Qt 组件：软件 OpenGL、QML/Quick（虚拟键盘插件带进来的）、PDF、翻译文件和多余的图片格式
$qt = "dist\HexAram\_internal\PySide6"
$remove = @(
    "opengl32sw.dll", "Qt6Quick.dll", "Qt6Qml.dll", "Qt6QmlModels.dll", "Qt6QmlMeta.dll",
    "Qt6QmlWorkerScript.dll", "Qt6Pdf.dll", "Qt6VirtualKeyboard.dll", "translations",
    "plugins\platforminputcontexts", "plugins\platforms\qdirect2d.dll", "plugins\platforms\qminimal.dll",
    "plugins\imageformats\qpdf.dll", "plugins\imageformats\qtiff.dll", "plugins\imageformats\qwebp.dll",
    "plugins\imageformats\qicns.dll", "plugins\imageformats\qtga.dll", "plugins\imageformats\qwbmp.dll"
)
foreach ($item in $remove) {
    $path = Join-Path $qt $item
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}

Copy-Item README.md, LICENSE dist\HexAram\

# 设置了 HEXARAM_DATA_REPO（aramhex-data 的本地克隆）时，把两个模式的最新数据和图标打进安装包。另外两个可以不设：
# - HEXARAM_TFTSTATS_REPO：tftstats-site 的本地克隆，不设就不带云顶统计
# - HEXARAM_PREVIOUS_DATA：上一个版本的 data 目录，这次下不到的从里面拿
if ($env:HEXARAM_DATA_REPO) {
    $data = "dist\HexAram\data"
    $common = @("--notes", "dist\data_notes.md")
    if ($env:HEXARAM_PREVIOUS_DATA) { $common += @("--previous", $env:HEXARAM_PREVIOUS_DATA) }
    python packaging\bundle_data.py $env:HEXARAM_DATA_REPO $data @common --icons --strict-icons
    if ($LASTEXITCODE -ne 0) { throw "bundle_data.py failed" }
    if ($env:HEXARAM_TFTSTATS_REPO) { $common += @("--tftstats", $env:HEXARAM_TFTSTATS_REPO) }
    python packaging\bundle_tft.py $data @common
    if ($LASTEXITCODE -ne 0) { throw "bundle_tft.py failed" }
}

# 包里的文件名只能用英文：vpk 自带的 zstd 打不开中文名的文件，这种文件一变，增量包就生成不出来
$bad = Get-ChildItem dist\HexAram -Recurse | Where-Object { $_.Name -match "[^\x00-\x7F]" }
if ($bad) { throw "File names in the package must be ASCII: $($bad.FullName)" }

Compress-Archive -Path dist\HexAram\* -DestinationPath dist\HexAram-windows.zip -Force
Write-Host "Done: dist\HexAram-windows.zip"
