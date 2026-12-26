# Build the Windows bundle. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
# 要带数据时先设好环境变量，见 build_app.py 开头。在 Mac 上打包用 tools/pack_mac.py
$ErrorActionPreference = "Stop"

# uv 装同样的包，比 pip 快几倍。constraints.txt 里是全部要用的包，--no-deps 不让它自己再去找别的；少写了哪个，check 会报出来
python -m pip install --quiet uv
uv pip install --system --no-deps -r packaging\constraints.txt
if ($LASTEXITCODE -ne 0) { throw "uv pip install failed" }
uv pip check --system
if ($LASTEXITCODE -ne 0) { throw "packaging\constraints.txt is incomplete" }

python packaging\build_app.py
if ($LASTEXITCODE -ne 0) { throw "build_app.py failed" }
