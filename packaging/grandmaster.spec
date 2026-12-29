# PyInstaller 的打包清单：包里放什么、不放什么。云端（build_windows.ps1）和本机（tools/pack_mac.py）用的是同一份，
# 打出来的才会一样。在仓库根目录运行：pyinstaller --noconfirm --clean packaging/grandmaster.spec
import sys
from pathlib import Path

import PyInstaller
from PyInstaller.depend import bindepend
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent

# 读 DLL 的 pefile 每读一个就做一次很慢的内存清理。PyInstaller 知道，会关掉它，但关得晚了：那时 Qt 的文件已经读完
bindepend._no_op_pefile_gc()

# Windows 自带的文字识别，程序里是用到时才导入的，PyInstaller 自己找不全
WINRT = ["media.ocr", "globalization", "graphics.imaging", "storage.streams", "foundation", "foundation.collections"]

# 用不到的模块。urllib3 会试着导入 backports.zstd，PyInstaller 因此把整个 setuptools 收进来，每次启动还要先加载它
EXCLUDES = ["PIL._avif", "PIL.AvifImagePlugin", "PIL._webp", "PIL.WebPImagePlugin", "PIL._imagingcms", "PIL.ImageCms",
            "tkinter", "setuptools"]

# 用不到的 Qt 组件：软件 OpenGL、QML/Quick（虚拟键盘插件带进来的）、PDF、翻译文件、多余的图片格式和窗口插件。
# OpenSSL 那个也不要：里面没有 OpenSSL，留着就要看电脑上碰巧装没装；Qt 会改用 Windows 自带的加密（qschannelbackend）
UNUSED = ("opengl32sw.dll", "Qt6OpenGL.dll", "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard", "translations/",
          "plugins/platforminputcontexts/", "plugins/platforms/qdirect2d.dll", "plugins/platforms/qminimal.dll",
          "plugins/imageformats/qpdf.dll", "plugins/imageformats/qtiff.dll", "plugins/imageformats/qwebp.dll",
          "plugins/imageformats/qicns.dll", "plugins/imageformats/qtga.dll", "plugins/imageformats/qwbmp.dll",
          "plugins/tls/qopensslbackend.dll")

# DLL 只收 Python 和固定了版本的依赖里的，打包的机器上碰巧装着的不要。GitHub 的机器会多带进来 MySQL 的 OpenSSL、Java 的
# ucrtbase.dll，共 10 MB：没人用得到，那台机器一更新，增量包还会跟着变大
HOMES = [Path(folder).resolve() for folder in (sys.prefix, sys.base_prefix, Path(PyInstaller.__file__).parents[1])]


def unused(name):
    return name.replace("\\", "/").removeprefix("PySide6/").startswith(UNUSED)


def ours(source):
    return any(Path(source).resolve().is_relative_to(home) for home in HOMES)


a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=collect_dynamic_libs("winrt") + collect_dynamic_libs("onnxruntime"),
    datas=[(str(ROOT / "src" / "grandmaster" / "ui" / "assets"), "grandmaster/ui/assets")],
    hiddenimports=[f"winrt.windows.{name}" for name in WINRT] + collect_submodules("winrt") + ["tft_sim", "onnxruntime", "numpy"],
    excludes=EXCLUDES,
)
print("left out, not from Python or a pinned package:", sorted(source for _, source, _ in a.binaries if not ours(source)))
a.binaries = [entry for entry in a.binaries if not unused(entry[0]) and ours(entry[1])]
a.datas = [entry for entry in a.datas if not unused(entry[0])]
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="Grandmaster", console=False,
          icon=str(ROOT / "packaging" / "app.ico"))
COLLECT(exe, a.binaries, a.datas, name="Grandmaster")
