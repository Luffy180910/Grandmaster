# Build the Windows bundle. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
# 要带数据时先设好环境变量，见 build_app.py 开头。在 Mac 上打包用 tools/pack_mac.py
$ErrorActionPreference = "Stop"

# 依赖装进单独的虚拟环境，不动电脑上的 Python。Python 和 constraints.txt 没变就不用重新装，云端把它缓存起来。
# 只能是虚拟环境：装进普通文件夹的话，PyInstaller 会把 Qt 的 DLL 换个地方放，那一版的增量包要大十几 MB
$version = python -c "import platform; print(platform.python_version())"
$venv = "build\venv-$version-" + (Get-FileHash packaging\constraints.txt).Hash.Substring(0, 8)
$python = "$venv\Scripts\python.exe"
if (-not (Test-Path "$venv\ready")) {
    python -m venv --clear --without-pip $venv
    if ($LASTEXITCODE -ne 0) { throw "python -m venv failed" }
    # uv 装同样的包，比 pip 快一倍。constraints.txt 里写了全部要用的，--no-deps 不让它自己再去找别的；少写了哪个，check 会报出来
    python -m pip install --quiet uv
    python -m uv pip install --python $python --no-deps -r packaging\constraints.txt
    if ($LASTEXITCODE -ne 0) { throw "uv pip install failed" }
    python -m uv pip check --python $python
    if ($LASTEXITCODE -ne 0) { throw "packaging\constraints.txt is incomplete" }
    New-Item "$venv\ready" | Out-Null
}

& $python packaging\build_app.py
if ($LASTEXITCODE -ne 0) { throw "build_app.py failed" }
