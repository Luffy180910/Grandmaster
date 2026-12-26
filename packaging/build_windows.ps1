# Build the Windows bundle. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
# 要带数据时先设好环境变量，见 build_app.py 开头。在 Mac 上打包用 tools/pack_mac.py
$ErrorActionPreference = "Stop"

# 依赖装进单独的文件夹，constraints.txt 没变就不用重新装；云端把这个文件夹缓存起来
$deps = "build\deps-" + (Get-FileHash packaging\constraints.txt).Hash.Substring(0, 8)
if (-not (Test-Path $deps)) {
    # uv 装同样的包，比 pip 快一倍。constraints.txt 里写了全部要用的，--no-deps 不让它自己再去找别的；少写了哪个，check 会报出来
    python -m pip install --quiet uv
    uv pip install --system --target "$deps.new" --no-deps -r packaging\constraints.txt
    if ($LASTEXITCODE -ne 0) { throw "uv pip install failed" }
    $env:PYTHONPATH = Resolve-Path "$deps.new"
    python -m pip check
    if ($LASTEXITCODE -ne 0) { throw "packaging\constraints.txt is incomplete" }
    Rename-Item "$deps.new" (Split-Path $deps -Leaf)
}
$env:PYTHONPATH = Resolve-Path $deps

python packaging\build_app.py
if ($LASTEXITCODE -ne 0) { throw "build_app.py failed" }
