# Build the Windows bundle. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
$ErrorActionPreference = "Stop"

python -m pip install --upgrade pip
python -m pip install -e ".[gui,winocr]" pyinstaller
python packaging\make_icon.py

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

# 设置了 HEXARAM_DATA_REPO（aramhex-data 的本地克隆）时，把最新对局数据打进安装包
if ($env:HEXARAM_DATA_REPO) {
    python packaging\bundle_data.py $env:HEXARAM_DATA_REPO dist\HexAram\data --notes dist\data_notes.md --icons --strict-icons
    if ($LASTEXITCODE -ne 0) { throw "bundle_data.py failed" }
}
# 设置了 HEXARAM_TFT_REPO（tftstats-site 的本地克隆）时，再放一份云顶数据。要在上面那步之后：它会清空 data 目录
if ($env:HEXARAM_TFT_REPO) {
    python packaging\bundle_tft.py $env:HEXARAM_TFT_REPO dist\HexAram\data --notes dist\data_notes.md
    if ($LASTEXITCODE -ne 0) { throw "bundle_tft.py failed" }
}
Compress-Archive -Path dist\HexAram\* -DestinationPath dist\HexAram-windows.zip -Force
Write-Host "Done: dist\HexAram-windows.zip"
