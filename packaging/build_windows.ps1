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
    packaging\launcher.py

Copy-Item README.md, LICENSE dist\HexAram\

# 设置了 HEXARAM_DATA_REPO（aramhex-data 的本地克隆）时，把最新对局数据打进安装包
if ($env:HEXARAM_DATA_REPO) {
    python packaging\bundle_data.py $env:HEXARAM_DATA_REPO dist\HexAram\data --notes dist\data_notes.md --icons
    if ($LASTEXITCODE -ne 0) { throw "bundle_data.py failed" }
}
Compress-Archive -Path dist\HexAram\* -DestinationPath dist\HexAram-windows.zip -Force
Write-Host "Done: dist\HexAram-windows.zip"
