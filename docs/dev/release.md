# 更新与发布

改 `packaging/`、`.github/workflows/release.yml`、`system/updater.py`、`system/update_ask.py`、`services/update_service.py`、依赖版本或者程序图标之前先看这份。哪些要演练由 `tools/work.sh` 开头的名单决定。每次都要守住的几条在 `AGENTS.md` 第 6 节。

- 版本号 `主.次.数据期数`，例如 `0.21.30`；tag 为 `v0.21.30`。**不用手动改**：发布时由 `packaging/release_plan.py` 算，`changes/` 里有已经发布的版本没有的说明文件，就把「次」加 1，没有就只换期数。要跳大版本（例如 1.0）时才改 `pyproject.toml`。
- **使用者看得出来的改动，在 `changes/` 里加一个说明文件**，写法见 `changes/README.md`。没有说明的不会拦住新一期数据自动发布，会跟着它一起发出去，所以只有整理代码、改测试才能不写。
- 发布页的说明是 `packaging/RELEASE_NOTES.md` 加上这些说明文件，自动填。加了或者去掉了功能，顺手改那里的「功能」和「使用前」。
- **合并到 `main` 不发布，先攒着**（作者 2026-12-24 定的，以前是合并就发）。看攒了哪些：`git fetch --tags && python packaging/release_plan.py --show`。作者说发布时运行 `gh workflow run release.yml --ref main`，或者作者在自己的 Mac 上运行 `python tools/release_mac.py`（见「在 Mac 上发正式版」），攒着的一起发成一个版本。
- 每天北京时间 10:23 左右检查新数据，有新一期就自动发 `v主.次.新期数`；有攒着的改动时不发，因为打包用的是 `main` 现在的代码，会把它们带出去。这时软件一周没等到新版本会自己联网更新数据。同一个分支一次只跑一个，不会算出同一个号。
- 发布用 Velopack：CI 先下载上一个版本，生成增量包，用上一版的更新程序试装一遍（`packaging/check_delta.py`），再上传安装版 `Setup.exe`、免安装版 `Portable.zip`、完整包和增量包。增量包只改代码时几百 KB，带新数据一两 MB，换了大批图标时几 MB。
- 发布以后，`release.yml` 的 `china` 任务把最新版本同步到 CNB。它每次都跑，上次没同步成的第二天会自动补上；没同步成会报错，GitHub 会给作者发邮件。
- **不要删除最新的几个 Release**，已安装的用户靠它们增量更新。当前会话不能删除 Release 和 tag，需要时请作者在 GitHub 网页上操作。
- 仓库 60 天没有任何提交时，GitHub 会停掉每天的定时检查，在 Actions 页面重新启用就行。
- 游戏版本没变时，图标直接用上一个版本安装包里的，不重新下载几百张。版本变了会重新下载，下不到的图标和云顶资料也用上一个版本的；加起来还缺一成以上才中止，多半是 CommunityDragon 或腾讯暂时连不上，重新运行即可。大乱斗的海克斯说明每次都重新拼，拿不到也不中止：上一个安装包里是同一个游戏版本的就用那份，不是就先不带。

## 试用版

给作者在国服真机上先试新功能，好用再发给大家。只有打开了开关的人收得到：在「设置 → 通用 → 更新」里连点五下「当前版本」后面的版本号，开关才会出现，普通使用者看不到。

- **怎么发**：在改动所在的分支上提交好，运行 `bash tools/trial.sh`。它把 `main` 和这个分支合并进 `trial` 再推送，几分钟后作者点「检查更新」就能装上。不用先问作者，发好以后告诉他是「试用」几号（侧栏上显示的就是这个）、要试什么、在哪里看。
- `trial` 是几个对话共用的：别人正在试的改动要留着，不要强推，也不要直接在上面改代码。不要了的改动用 `git revert` 撤掉再推一次。
- 版本号是下一个「次」加上 `-trial.<第几次运行>`，例如 `0.22.30-trial.131`：比已经发布的都新，比下一个正式版旧。`trial` 里缺了已经发布的改动时 CI 会拒绝打包，先合并 `main`。
- **试好了就把改动的分支合并进 `main`**（不是合并 `trial`，里面可能还有别的改动）。试用版里的改动都在正式版里了，CI 会把正式版接在试用版后面，试用的人也是增量更新过去；还有没发布的就先不接，不然正在试的功能会突然不见。
- 文件放在 GitHub 和 CNB 上标签是 `trial-build` 的那一个 Release 里，每次都换掉旧的（`packaging/trial_line.py`）。它必须一直是「预发布」：所有人的软件都看「最新版本」，试用版要是成了最新版本，所有人都会收到。`mirror_cnb.py` 每次都会检查，发现不对就改回来并且报错。
- 关掉开关就装回正式版，只能下完整包：增量包是和上一个正式版比着做的，装在试用版上会拼错。下好以后要删掉本机的试用版安装包，不然下次打开软件时 Velopack 会自己把它装回去。

## 打包

包里放什么写在 `packaging/grandmaster.spec`，先后步骤写在 `packaging/build_app.py`。云端（`build_windows.ps1`）和 Mac 上（`tools/pack_mac.py`）用的是同一份，打出来的文件位置和个数都一样。依赖全部固定在 `packaging/constraints.txt`，软件多用一个包就要加进去，漏了测试会报。

### 在 Mac 上打包

```bash
python tools/pack_mac.py        # 45 秒左右。打好的在 dist/releases，全部输出在 dist/pack.log
```

步骤和云端一样：打包、自检、做安装包和增量包、试装增量包。把 `Grandmaster-windows-Setup.exe` 拷到 Windows 上就能装。只给自己试；发正式版用下一节的 `release_mac.py`。改了打包或更新，先在这里打通了再推去演练。

- **怎么做到的**：PyInstaller 只能打它所在系统的包，所以下载一份 Windows 版的 Python，用 Wine 运行；做安装包的 vpk 有 Mac 能用的。不用装虚拟机，也不往系统里装东西，见 `tools/mac_toolbox.py`。
- **工具放在哪**：`~/Library/Caches/grandmaster-pack`，约 1.6 GB，几个工作目录共用，不要了整个删掉就行。第一次要下载约 480 MB，断了再运行一次会接着下；`constraints.txt` 变了只重新下依赖。Wine 原来会把里面的桌面、文稿、下载连到 Mac 上真正的文件夹，已经断开，里面的程序碰不到自己的文件。
- **版本号**是「次」加 1、最后一位写 0，例如 0.31.29 之后是 0.32.0：以后发了带新功能的正式版，照样会自动更新过去；只换数据的（0.31.30）不会把它换掉。
- **数据**照搬上一个正式版里的，不用下载。加 `--fresh-data` 才重新下载最新的，网顺的时候一共不到 3 分钟。
- **测不了的**：屏幕识别（Wine 里没有 Windows 的文字识别，自检里 `winocr` 开头的几项在 Mac 上不算），窗口真正显示出来的样子。这两样要到 Windows 上看，识别也可以跑云端的 `ocr-check.yml`。Mac 上打的安装包，作者 2026-12-26 在自己的 Windows 上装过，能用。
- **能用到什么时候**：Wine 靠苹果的 Rosetta 运行，苹果说 [macOS 27 是最后一个支持的版本](https://developer.apple.com/news/?id=w5ngl9k2)，以后只留给老游戏。升到 macOS 28 以前先看看 Wine 跟上没有，没有就只能在云端打。macOS 26.4 以后系统可能弹一条提醒，不用管。
- 换 Python 或 vpk 的版本，`mac_toolbox.py` 开头的地址和校验值要一起换；只换了一边测试会报。

### 在 Mac 上发正式版

```bash
python tools/release_mac.py --dry-run   # 先试一次：下最新数据、算版本号、打包、试装增量包，什么都不传
python tools/release_mac.py             # 正式发布，上传前会再问一次
```

打包那几步和 `pack_mac.py` 是同一套（`build`），版本号和更新说明照云端算（`release_plan.py`，等于手动运行 `release.yml`），数据一定下最新的。打好以后和云端一样：`vpk upload github` 传到 GitHub Releases、改发布页的说明、给源码打 `v版本号` 标签、有试用版就接上（`trial_line.py follow`）、同步到 CNB（`mirror_cnb.py`）。

- **会停下**：不在 `main` 上（`--any-branch` 放过）、有没提交的改动、本机和 GitHub 上的不一致、这个版本已经发过、发布仓库看不到或是私有的（使用者的软件不登录下不到更新）。
- **增量包不能用时停下**，不像云端那样退回只发完整包：先查清原因（`AGENTS.md` 第 6 节第 1 条）。真要发加 `--allow-no-delta`。
- **令牌**：GitHub 的读 `GH_TOKEN`，没有就用 `gh auth token`，再没有当场输入；CNB 的读 `CNB_TOKEN`，没有就从这台 Mac 的钥匙串里取（名字 `grandmaster-cnb`，过期了用 `security add-generic-password -U -s grandmaster-cnb -a cnb -w` 换，会让你粘贴新的），再没有就当场输入，回车这次不同步国内。都不写进文件。CNB 没同步成，补一次：`python tools/release_mac.py --mirror-only`，上次没传完的接着传。
- **传到别的仓库**：`--github 组织/仓库`、`--cnb 组织/仓库`，默认是 `update_sources.py` 里软件更新用的。只换这里，装好的软件收不到，要先改 `update_sources.py` 发一版（动到更新代码，照第 6 节演练）。单独的发行版仓库里要先有一个提交，GitHub 才能在上面建 Release；标签还是推回源码仓库，下次的版本号看它算。发到别的仓库时不接试用版：`trial_line.py` 只认软件里写的仓库。CNB 首页的下载说明写着「源码见 GitHub」，闭源以后要改 `mirror_cnb.README`。
- 上传这几步在 Linux 上只拿假的 GitHub 测过判断（`tests/packaging/test_release_mac.py`）；`vpk [win] upload github` 认得这些参数，但还没真的从 Mac 传过。第一次发先跑 `--dry-run`。

### 哪些不要改回去

2026-12-26 量过：不算上传，云端 Windows 那一段从 158 秒降到 87 秒，其中打包那一步从 81 秒降到 20 秒；没有缓存时整段 125 秒。完整包从 58.9 MB 降到 53.1 MB。

- `pefile` 每读一个 DLL 就清理一次内存，在 Mac 上 34 秒里占了 9 秒。`grandmaster.spec` 开头那一行提前把它关掉，升级 PyInstaller 以后看看还要不要。
- 云端把 vpk 和装好依赖的虚拟环境缓存起来，vpk、Python、`constraints.txt` 或 `build_windows.ps1` 变了会自动重做。
- **依赖要装进虚拟环境**，不能用 `--target` 装进普通文件夹。PyInstaller 只认 `site-packages`，别处的 Qt DLL 会从 `PySide6` 里挪到外层：软件照样能用，但那一版的增量包从 0.6 MB 变成 13.9 MB，演练时遇到过。现在增量包超过 5 MB，试装那一步会给一条警告，列出最大的几个文件。
- **DLL 只收 Python 和依赖自带的**。以前会把打包那台机器上装着的也收进来：MySQL 的 OpenSSL、Java 的 `ucrtbase.dll`，共 10 MB，没人用得到，那台机器一更新，增量包还会跟着变大。没收的写在日志里 `left out` 那一行。
- 所以 Qt 下载图标改用 Windows 自带的加密（Schannel）。在 Windows Server 2025 上从 ddragon、CommunityDragon 和腾讯下过 29 张，都成；作者在自己的 Windows 上装过，图标也正常。自检里的 `https` 一项看加密能不能用。`requests` 用的还是 Python 自带的 OpenSSL，没有变。

## 增量包为什么会没有

vpk 1.2 自带的 zstd 打不开中文名的文件，这种文件一变，整个增量包就生成不出来，CI 只能退回发完整包，日志里有一条「增量包不能用」的警告。0.15 和 0.16 的几个版本就是这样断的。

- 安装包里的文件名只能用英文，`build_app.py` 会检查。以前的 `数据说明.txt` 每次换数据都变，已改名 `DATA.txt`。
- 软件显示名改成英文 `Grandmaster` 以后，包里的启动器是 `Grandmaster_ExecutionStub.exe`（早期旧版包里是中文名的启动器），它跟着软件显示名、程序图标和 vpk 的版本变。所以图标用提交在仓库里的 `packaging/app.ico`，打包时不重新画：同样的代码在不同机器上画出来会差十几个像素。它要和上一个已发布版本的一个字节不差，不一致时从那一版的完整包里取出 `setup.ico` 换上。
- 换图标：换掉 `ui/assets/luffy.png`，运行 `packaging/make_icon.py`，推到 `refactor/` 分支演练。启动器改成英文名以后，换图标不会再断增量包：2026-12-24 在 0.29.29 上换图标演练过，增量包 0.7 MB，拼回去 1379 个文件全部一致。
- 升级 vpk 还没这样试过，先当作那一版没有增量包，要先告诉作者这个代价。上游在 1.2.161 之后修好了（velopack 提交 8d2844f），等有正式版再升。
- 断一次影响不止一版：没跟上那一版的人，之后第一次更新都要下完整包。
- 程序 ID 或频道变了的那一版也没有，见下一节。
- 打包用的依赖版本固定在 `packaging/constraints.txt`，隔几个月攒着升一次：Qt 一变，增量包会大十几 MB。

## 程序 ID 和频道

`release.yml` 开头的 `PACK_ID`、`CHANNEL`，要和软件里的 `updater.PACK_ID`、`update_sources.CHANNEL` 一样，有测试看着。

- 一变，那一版就是一个新程序：没有增量包，旧版也不会自动更新过去，要重新装一次。0.30 把程序 ID 从 HaidouAssistant 改成 Grandmaster、频道从 win 改成 windows 就是这样，作者 2026-12-25 同意的。存数据的文件夹在 `config.py`，旧名字的文件夹第一次打开时自动搬过来。
- **频道不是默认的 `win` 时，每条 `vpk` 命令都要写 `--channel`**，漏了就去找 `win` 的包。更新包的名字里也会多出频道：`Grandmaster-0.30.29-windows-full.nupkg`。从包名里取版本号一律用 `update_sources.package_version`，不要自己拆。
- 0.30 第一次发布没成功，就是上传漏了 `--channel`，拆包名的地方又都没算上频道。那次改名没有先演练；测试也没拦住，因为假包名还是旧的样子。测试里的包名要照 vpk 真打出来的写。
- 换了频道，以前的版本就都接不上了。新频道的第一版发布之前，国内同步会跳过（`mirror_cnb.OLD_FEED`）；发布以后没有上一版可装，演练改成装着更早的免安装版、下完整包（`try_update.py`）。
- 演练不会真的上传，也打不出「新频道里前后两版」的增量包。要改这两个名字或者上传那条命令，得另外验：开一个 `probe/` 开头的临时分支，写一个只给只读权限的任务，真的运行上传命令（GitHub 拒绝写入，就说明包找到了），再接着已有的包往下打两版，用 `try_update.attempt` 从本机的服务器更新。0.30 是 2026-12-26 这样验过的：下一版的增量包 0.6 MB，试用版换过去、换回来都对。

## 卸载

软件里的入口在「设置 → 通用」最下面（`ui/pages/settings/uninstall.py`），真正动手的是 Velopack 的 `Update.exe --uninstall`，和 Windows 设置的「应用」里是同一条路（`system/uninstall.py`）。

- 顺序：软件自己先退出（下载好的新版本这时不装，不然装和卸会撞上）→ `Update.exe` 关掉还开着的程序 → 带 `--veloapp-uninstall` 运行一次程序 → 删快捷方式、安装目录和注册表里的卸载项。
- 设置（`%APPDATA%\Grandmaster`）和记录（`%LOCALAPPDATA%\GrandmasterData`）在安装目录外面，默认留着。玩家选了一起删，才用环境变量 `GRANDMASTER_REMOVE_DATA` 告诉那一次运行去删，改名前的 `HexAram` 也算在内。以后软件在别处新建文件夹，要加进 `config.own_dirs`；玩家自己指定的数据目录不能删。
- **免安装版不能调它**：`Update.exe` 会把程序所在的整个文件夹删掉，玩家可能就解压在桌面上。
- 启动 `Update.exe` 时工作目录不能停在安装目录里，不然 Windows 不让删。
- 2026-12-26 用 `pack_mac.py` 打的包在 Wine 里真的装上、卸载过三次：程序开着时从「应用」里卸载、软件里卸载（一起删、不一起删），该删的都删了，该留的都在。Wine 里点不到最后那个「卸载完成」的窗口，点掉以后 `Update.exe` 删掉自己这一步，还没有在真的 Windows 上看过。

## 国内的 CNB

CNB（cnb.cool）是腾讯的代码托管，不登录就能下载，也能断点续传。`packaging/mirror_cnb.py` 用它的接口（https://api.cnb.cool）把文件传上去。

- 地址是 `system/update_sources.py` 里的 `CNB_REPO`，软件和同步脚本都读它。那个仓库只放安装包和一个下载说明，不放源码。
- 仓库改名成 Grandmaster 以后，v0.28 及以前的软件还写死着改名前的 CNB 仓库（名字见 `CNB_OLD_REPOS` 旁的注释），从国内收不到以后的更新，要能连上 GitHub，或者从新仓库手动装一次。作者 2026-12-24 说只有自己用，不再往旧仓库同步；要恢复的话把它写回 `CNB_OLD_REPOS`，`CNB_TOKEN` 也要有旧仓库的读写权限。
- 清单不是照搬 GitHub 的，而是把最近十个版本的合在一起，增量包也都带上：软件只看得到 CNB 上最新的那一个版本，只放一个增量包的话，隔了几个版本没更新的人就要下完整包。
- 仓库首页的下载说明也是 `mirror_cnb.py` 写的，内容变了就在同步完新版本以后换上。不要在网页上改，会被换掉。
- 文件全部传好、核对过，才设为最新版本。旧版本只留 5 个：一个版本约 200 MB，免费空间是 100 GB。
- 令牌存在 GitHub 仓库的 Secret `CNB_TOKEN` 里，要有代码和 Release 的读写权限。日志里出现「CNB 不认这个令牌」就是过期了，请作者重新建一个换上，不要让作者把令牌发到对话里。没有设置时只提醒，不算失败，使用者照常从 GitHub 更新。
- 不用 Gitee：从 GitHub 的机器往那边传，十几 MB 就会超时（AshSuperHell/LitPeriscope 试过，重试三次共 30 分钟都没传上去），我们一个版本有 200 MB。

## 程序里的更新

- 什么时候查、失败后多久再试在 `services/update_service.py`：查到「已是最新」才记进 `checks.json`；失败后隔 2、10、30 分钟再试，都不行等明天。下好了新版本不算查过，万一退出时没装上，下次打开还能查出来。
- 怎么下在 `system/updater.py`，CNB、GitHub 接口、GitHub 的 `releases/latest/download` 同时问，听谁的在 `system/update_ask.py`。打开了试用开关的先听试用版的；装着试用版时只跟着试用版走。Velopack 的请求默认没有超时，国内会永远卡在「正在检查」，所以检查和下载都放在单独的线程里限时等。不要改回一个一个问：接口那条 Velopack 要连着发十来个请求，国内每次都等到超时，v0.26 以前没有新版本时要等十几秒。
- CNB 说没有新版本时还要听 GitHub 的：万一哪次没同步成，软件不会一直停在旧版本。玩家点的检查最多等到第 3 秒，后台自己查的等到第 20 秒。GitHub 连不上就以 CNB 的为准，不算失败。
- Velopack 会先试增量包、装不上再下完整包，`AppUpdater.download` 把后面这步换成断点续传（`prefetch_full_package`），断了可以换另一个地址接着下。免安装版（Portable.zip）里没有完整包，第一次更新只能下完整包；Velopack 看到 packages 目录里已有完整包就直接用。
- 程序只能开一个（`system/single_instance.py`），退出时 `os._exit`，避免后台线程拖住进程导致 Velopack 迟迟不能安装。「立即重启更新」也走同一条退出路：用 `wait_exit_then_apply_updates(..., silent=True, restart=True)` 启动 `Update.exe` 后发 `restartRequested` 让主程序 `app.quit()` 并 `os._exit`，不要直接调 Velopack 的 `apply_updates_and_restart`（它会在 Qt 事件循环里直接调 C 的 `exit(0)`，Windows 上容易卡死或弹出系统报错）。
- `tests/system/test_updater.py` 用真正的 Velopack 库和本机服务器覆盖了连不上、卡住、国内那份落后、增量包坏了这些情况；`tests/packaging/` 用假的 GitHub 和 CNB 覆盖版本号、试用版和同步。排查使用者的更新问题，先让他点设置里的「复制更新日志」，里面有每个地址的结果。
