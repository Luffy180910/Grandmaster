# 在自己的电脑上发布

`tools/release_local.ps1` 在本机的 Windows 上一条命令走完 `.github/workflows/release.yml` 里正式发布的步骤，不用 GitHub Actions：

取最新数据 → 算版本号和更新说明（`packaging/release_plan.py`）→ 下载上一个版本 → 打包（`packaging/build_windows.ps1`）→ 冒烟测试 → 生成安装包、免安装包和增量包并试装（`packaging/check_delta.py`）→ 上传到 GitHub Releases → 给源码打标签 → 让试用的人接上（`packaging/trial_line.py`）→ 同步到 CNB（`packaging/mirror_cnb.py`）。

每一步都是调这些现成的脚本，改发布流程时改它们就行，这里不另写一套。试用版和演练（`refactor/` 分支）还是走 GitHub Actions。

## 第一次用之前

要一台 **x64** 的 Windows 10/11。ARM 版 Windows（比如 Mac 上 UTM 里装的）默认不让打包，见下面。

1. 装 [Python 3.12 的 x64 版](https://www.python.org/downloads/windows/)、.NET 8 SDK、Git for Windows（带 Git Bash）、GitHub CLI（`gh`）。
2. 装和软件里 velopack 同一个版本的 vpk（版本号看 `release.yml` 开头的 `VPK_VERSION`）：
   ```powershell
   dotnet tool install -g vpk --version 1.2.161
   ```
3. 登录 GitHub：`gh auth login`。脚本用它的令牌下载上一个版本、上传 Release。
4. 建议在仓库根目录建一个虚拟环境，打包时的依赖装在里面：
   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

## 用法

在仓库根目录，先试打一次，什么都不上传：

```powershell
powershell -ExecutionPolicy Bypass -File tools\release_local.ps1 -PackOnly
```

打好的安装包和更新包在 `%LOCALAPPDATA%\Grandmaster-release\run-<时间>\releases`，程序在 `dist\Grandmaster`，可以先装一下看看。

正式发布：

```powershell
powershell -ExecutionPolicy Bypass -File tools\release_local.ps1
```

打包、自检、试装增量包都过了以后，会列出要传的文件，再问一次「确定发布吗」，输入 `y` 才上传。发出去以后使用者的软件会自动下载，没法收回。

| 开关 | 做什么 |
|---|---|
| `-PackOnly` | 只打包、自检、试装增量包，不上传、不打标签、不同步 |
| `-GithubRepo 组织/仓库` | 安装包传到哪个 GitHub 仓库，默认是软件更新用的那个（`update_sources.GITHUB_REPO`） |
| `-CnbRepo 组织/仓库` | 同步到哪个 CNB 仓库，默认是 `update_sources.CNB_REPO` |
| `-SkipCnb` | 这次不同步到国内 |
| `-WorkDir 文件夹` | 数据和打好的包放在哪里，默认 `%LOCALAPPDATA%\Grandmaster-release`，只留最近三次 |
| `-AnyBranch` | 允许从 `main` 以外的分支正式发布 |
| `-AllowArmHost` | 在 ARM 版 Windows 上用 x64 的 Python 打包 |
| `-Yes` | 上传前不再问 |

## 令牌

- **GitHub**：先看环境变量 `GH_TOKEN`，没有就用 `gh auth token`，再没有就当场输入。要能写发布仓库的 Release。
- **CNB**：先看环境变量 `CNB_TOKEN`，没有就当场输入，直接回车就这次不同步国内。要有那个 CNB 仓库的代码和 Release 读写权限。

令牌不写进任何文件。脚本跑在你的终端里，结束时会把它设过的环境变量改回原来的样子。

## 会停下来的情况

- 不是 Windows；是 ARM 版 Windows 又没加 `-AllowArmHost`；Python 不是 x64 的 3.12；vpk 版本不对。
- 正式发布时：不在 `main` 上；有没提交的改动；本机和 GitHub 上的分支不一致（先 `git pull` 或 `git push`）。
- 这个版本已经发布过（没有新的说明文件，也没有新一期数据）。`-PackOnly` 时不停，改用版本号 99.0.0 试打，和 CI 的演练一样。
- 发布仓库看不到，或者是私有的：使用者的软件不登录下不到更新，同步到 CNB 时也下不到文件。
- 打包、冒烟测试、上传失败。增量包不能用时和 CI 一样退回只发完整包，会提醒一句，最好先查清原因（`AGENTS.md` 第 6 节第 1 条）。

上传以后没做成的（标签没推上去、试用版没接上、CNB 没同步成）只提醒，不算失败，提醒里有补做的命令。CNB 没同步成可以单独再跑，上次没传完的会接着传：

```powershell
$env:CNB_TOKEN = "..."   # 或者在新开的终端里设
python tools\release_local.py mirror --github Luffy180910/Grandmaster --cnb Luffy180910/Grandmaster
```

## 发到单独的发行版仓库

源码仓库设成私有以后，安装包要发到一个公开的仓库，软件才下得到更新。用 `-GithubRepo` 指过去即可，注意：

- 软件从哪里更新写在 `src/grandmaster/system/update_sources.py` 里。只用 `-GithubRepo` 换地方，已经装好的软件收不到；要先改那里并照常发一版（会动到更新代码，按 `AGENTS.md` 第 6 节先演练）。脚本发现两边不一样会提醒。
- 发行版仓库里要先有一个提交（比如一个 README），GitHub 才能在上面建 Release 和标签。
- 版本号是看**源码仓库**的标签算的，所以发完以后脚本会把 `v版本号` 标签打在这次的提交上，推回源码仓库。
- 试用版（`trial_line.py`）只认软件里写的仓库，发到别的仓库时不接试用版。
- CNB 首页的下载说明由 `mirror_cnb.py` 写，现在说「源码见 GitHub」，闭源以后要改那句。

## 没有在 Windows 上跑过

脚本是照 `release.yml` 写的，在 Linux 上只检查过 PowerShell 语法、`tools/release_local.py` 和它的测试（`tests/packaging/test_release_local.py`）。第一次用先跑 `-PackOnly`，装一下打出来的安装包，再正式发布。
