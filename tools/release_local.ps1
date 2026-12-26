# 在自己的 Windows 电脑上发布 Grandmaster，一条命令走完 .github/workflows/release.yml 里正式发布的步骤：
# 取最新数据 → 算版本号和更新说明 → 下载上一个版本 → 打包 → 冒烟测试 → 生成安装包、免安装包、增量包并试装 → 上传 → 同步到 CNB。
#
# 在仓库根目录运行（用法和每个开关的说明见 docs/dev/release-local.md）：
#   powershell -ExecutionPolicy Bypass -File tools\release_local.ps1 -PackOnly   只打包、自检、试装增量包，什么都不传
#   powershell -ExecutionPolicy Bypass -File tools\release_local.ps1             正式发布，上传前会再问一次
#
# 令牌只从环境变量（GH_TOKEN、CNB_TOKEN）、gh 的登录或者当场输入里拿，不写进任何文件，脚本结束时从环境里清掉。
[CmdletBinding()]
param(
    [switch]$PackOnly,       # 只打包、自检、试装增量包，不上传、不打标签、不同步
    [string]$GithubRepo = "", # 安装包传到哪个 GitHub 仓库（组织/仓库），默认是软件更新用的那个（update_sources.GITHUB_REPO）
    [string]$CnbRepo = "",    # 同步到哪个 CNB 仓库，默认是软件更新用的那个（update_sources.CNB_REPO）
    [switch]$SkipCnb,        # 这次不同步到国内
    [string]$WorkDir = "",    # 下载的数据和打好的包放在哪里，默认 %LOCALAPPDATA%\Grandmaster-release
    [switch]$AnyBranch,      # 允许从 main 以外的分支正式发布
    [switch]$AllowArmHost,   # 在 ARM 版 Windows 上用 x64 的 Python 打包（默认不让，见说明）
    [switch]$Yes             # 上传前不再问
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$script:SavedEnv = @{}
$script:BuildFile = Join-Path $Root "src\grandmaster\_build.py"
$script:BuildBackup = $null
$script:BuildTouched = $false
$script:SkipCnbNow = $false

function Step([string]$Text) { Write-Host ""; Write-Host "== $Text" -ForegroundColor Cyan }
function Warn([string]$Text) { Write-Host "注意：$Text" -ForegroundColor Yellow }

# 只在这次运行里改环境变量，结束时改回去：脚本跑在你的终端里，不改回去令牌会一直留在这个窗口
function Set-Env([string]$Name, $Value) {
    if (-not $script:SavedEnv.ContainsKey($Name)) {
        $script:SavedEnv[$Name] = [Environment]::GetEnvironmentVariable($Name, "Process")
    }
    [Environment]::SetEnvironmentVariable($Name, $Value, "Process")
}

# 运行一个命令，失败就停
function Run([string]$What, [string]$Exe, [string[]]$ArgList) {
    & $Exe @ArgList
    if ($LASTEXITCODE -ne 0) { throw "$What 失败（退出码 $LASTEXITCODE）" }
}

# 运行一个命令，只要它的输出，失败时返回 $null。PowerShell 5 里把报错输出重定向时会当成异常，这里临时不停
function Get-Output([string]$Exe, [string[]]$ArgList) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $out = & $Exe @ArgList 2>$null; $code = $LASTEXITCODE } catch { $code = 1 } finally { $ErrorActionPreference = $old }
    if ($code -ne 0) { return $null }
    return (@($out) -join "`n").Trim()
}

# 运行一个命令，失败了只返回退出码，不停
function Try-Run([string]$Exe, [string[]]$ArgList) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Exe @ArgList; $code = $LASTEXITCODE } catch { Write-Host $_; $code = 1 } finally { $ErrorActionPreference = $old }
    return $code
}

function Read-Secret([string]$Prompt) {
    $secure = Read-Host -AsSecureString $Prompt
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

function Repo-Of([string]$Url) {
    if ($Url -match "github\.com[:/]+(.+?)(\.git)?/?$") { return $Matches[1] }
    return ""
}

function Check-Tools {
    Step "检查工具"
    if ($env:OS -ne "Windows_NT") { throw "只能在 Windows 上打包" }

    # ARM 版 Windows（比如 Mac 上 UTM 里装的）：x64 的 PowerShell 也会说自己是 AMD64，所以看注册表里机器本身的
    $machine = (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment").PROCESSOR_ARCHITECTURE
    if ($machine -eq "ARM64") {
        if (-not $AllowArmHost) {
            throw "这是 ARM 版 Windows。用 ARM 的 Python 打出来的是 ARM 程序，普通的 x64 电脑运行不了；用 x64 的 Python 在模拟下打包没有试过。请换一台 x64 的 Windows 电脑。一定要在这台上打包时加 -AllowArmHost，并且装 x64 版的 Python 3.12"
        }
        Warn "这是 ARM 版 Windows，按你的 -AllowArmHost 继续。只要 Python 是 x64 的，打出来的就是 x64 程序，但这样打包没有试过，先用 -PackOnly 在一台 x64 电脑上装一下"
    }

    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "找不到 python，先装 x64 版的 Python 3.12" }
    $py = Get-Output python @("-c", "import sys, sysconfig; print(sysconfig.get_platform(), '%d.%d' % sys.version_info[:2], int(sys.prefix != sys.base_prefix))")
    if (-not $py) { throw "python 运行不了。Windows 自带的「应用执行别名」也叫 python，装好 Python 3.12 以后在设置里把它关掉" }
    $platform, $pyVersion, $inVenv = $py -split " "
    if ($platform -ne "win-amd64") { throw "Python 是 $platform 的，要用 x64（win-amd64）版的 Python 3.12，不然打出来的程序别的电脑用不了" }
    if ($pyVersion -ne "3.12") { throw "Python 是 $pyVersion，要用 3.12：和 GitHub 上打包用的一样，换了版本增量包会大很多" }
    if ($inVenv -ne "1") { Warn "没有在虚拟环境里：打包会把依赖装进这个 Python。建议先 py -3.12 -m venv .venv，再 .venv\Scripts\Activate.ps1" }

    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "找不到 git，先装 Git for Windows" }
    # tools/get_data.sh 要 bash。不能直接写 bash：装了 WSL 的电脑上那是 WSL 的 bash，认不得 Windows 的路径
    $dir = Split-Path -Parent (Get-Command git).Source
    $script:Bash = $null
    while ($dir) {
        $candidate = Join-Path $dir "bin\bash.exe"
        if (Test-Path $candidate) { $script:Bash = $candidate; break }
        $parent = Split-Path -Parent $dir
        if ($parent -eq $dir) { break }
        $dir = $parent
    }
    if (-not $script:Bash) { throw "找不到 Git Bash（Git for Windows 自带的 bin\bash.exe）" }

    if (-not (Get-Command dotnet -ErrorAction SilentlyContinue) -or -not (Get-Output dotnet @("--list-sdks"))) {
        throw "找不到 .NET SDK，先装 .NET 8 SDK"
    }
    $tools = Get-Output dotnet @("tool", "list", "-g")
    $have = if ($tools -match "(?m)^vpk\s+(\S+)") { $Matches[1] } else { "" }
    if ($have -ne $script:Info.vpk) {
        $cmd = if ($have) { "dotnet tool update -g vpk --version $($script:Info.vpk)" } else { "dotnet tool install -g vpk --version $($script:Info.vpk)" }
        throw "vpk 要是 $($script:Info.vpk)（和软件里的 velopack 一样），现在是「$have」。运行：$cmd"
    }
    if (-not (Get-Command vpk -ErrorAction SilentlyContinue)) {
        $dotnetTools = Join-Path $env:USERPROFILE ".dotnet\tools"
        if (-not (Test-Path (Join-Path $dotnetTools "vpk.exe"))) { throw "vpk 装了但找不到，重开一个终端再试" }
        Set-Env "PATH" "$dotnetTools;$env:PATH"
    }

    if (-not $PackOnly -and -not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "正式发布要用 gh（GitHub CLI），先装上并 gh auth login" }
    Write-Host "Python $pyVersion $platform，vpk $have，Git Bash：$($script:Bash)"
}

function Check-Git {
    Step "检查代码"
    Run "从 GitHub 拉取标签" git @("fetch", "--tags", "--force", "origin")  # 版本号接着已经发布的标签算
    $script:Head = Get-Output git @("rev-parse", "HEAD")
    $script:Branch = Get-Output git @("rev-parse", "--abbrev-ref", "HEAD")
    $script:SourceRepo = Repo-Of (Get-Output git @("remote", "get-url", "origin"))
    $dirty = Get-Output git @("status", "--porcelain")
    $remote = Get-Output git @("rev-parse", "--verify", "--quiet", "origin/$($script:Branch)")
    Write-Host "分支 $($script:Branch)，提交 $($script:Head.Substring(0, 8))，源码仓库 $($script:SourceRepo)"
    if ($PackOnly) {
        if ($dirty) { Warn "有没提交的改动，会一起打进包里（只是试打，没关系）" }
        return
    }
    if ($script:Branch -ne "main" -and -not $AnyBranch) { throw "正式版要从 main 发，现在在 $($script:Branch)。真要从这个分支发，加 -AnyBranch" }
    if ($dirty) { throw "有没提交的改动。先提交并推送：发出去的要和仓库里的一模一样，以后才查得清" }
    if ($remote -ne $script:Head) { throw "本机的 $($script:Branch) 和 GitHub 上的不一样。先 git pull 或 git push，让两边一致再发" }
}

function Get-Token {
    if ($env:GH_TOKEN) { return }
    $token = Get-Output gh @("auth", "token")
    if (-not $token -and -not $PackOnly) { $token = Read-Secret "GitHub 令牌（要能写 $GithubRepo 的 Release）" }
    if ($token) { Set-Env "GH_TOKEN" $token }
    elseif (-not $PackOnly) { throw "没有 GitHub 令牌，传不了 Release" }
}

function Check-Target {
    Step "检查发布到哪里"
    if ($GithubRepo -ne $script:Info.github) {
        Warn "软件现在从 GitHub 的 $($script:Info.github) 更新，这次传到 $GithubRepo。装好的软件收不到，除非 update_sources.py 里也改过去并且发了一版"
    }
    if (-not $SkipCnb -and $CnbRepo -ne $script:Info.cnb) {
        Warn "软件现在从 CNB 的 $($script:Info.cnb) 更新，这次同步到 $CnbRepo"
    }
    if ($PackOnly) { return }
    # origin 可能还是改名前的地址，问一下 GitHub 现在叫什么，才知道是不是发到源码仓库
    $canonical = Get-Output gh @("api", "repos/$($script:SourceRepo)", "--jq", ".full_name")
    if ($canonical) { $script:SourceRepo = $canonical }
    $private = Get-Output gh @("api", "repos/$GithubRepo", "--jq", ".private")
    if (-not $private) { throw "看不到 GitHub 仓库 $GithubRepo：没有这个仓库，或者令牌没有它的权限" }
    if ($private -eq "true") {
        throw "$GithubRepo 是私有仓库：使用者的软件不登录下载不到更新，同步到 CNB 时也下载不到文件。安装包要发到一个公开的仓库，用 -GithubRepo 指定"
    }
    if (-not $SkipCnb -and -not $env:CNB_TOKEN) {
        $cnb = Read-Secret "CNB 令牌（要有 $CnbRepo 的代码和 Release 读写权限；直接回车就这次不同步国内）"
        if ($cnb) { Set-Env "CNB_TOKEN" $cnb } else { $script:SkipCnbNow = $true; Warn "这次不同步到国内，使用者还是能从 GitHub 更新" }
    }
    $where = if ($SkipCnb -or $script:SkipCnbNow) { "不同步国内" } else { "国内：$CnbRepo" }
    Write-Host "GitHub：$GithubRepo，$where"
}

function Main {
    Set-Location $Root
    Set-Env "PYTHONUTF8" "1"
    Set-Env "PYTHONIOENCODING" "utf-8"
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

    $info = Get-Output python @("tools\release_local.py", "info")
    if (-not $info) { throw "读不出软件的更新地址。先确认 python 能运行：python tools\release_local.py info" }
    $script:Info = $info | ConvertFrom-Json
    if (-not $GithubRepo) { $script:GithubRepo = $script:Info.github }
    if (-not $CnbRepo) { $script:CnbRepo = $script:Info.cnb }
    $channel = $script:Info.channel
    $packId = $script:Info.pack_id

    Check-Tools
    Check-Git
    Get-Token
    Check-Target

    # 每次一个新文件夹，留最近两次的，更早的删掉（一次几百 MB）
    if (-not $WorkDir) { $WorkDir = Join-Path $env:LOCALAPPDATA "Grandmaster-release" }
    New-Item -ItemType Directory -Force $WorkDir | Out-Null
    Get-ChildItem $WorkDir -Directory -Filter "run-*" | Sort-Object Name -Descending | Select-Object -Skip 2 |
        ForEach-Object { Remove-Item -Recurse -Force $_.FullName }
    $run = Join-Path $WorkDir ("run-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    $releases = Join-Path $run "releases"
    New-Item -ItemType Directory -Force $releases | Out-Null
    Write-Host "这次的文件放在 $run"

    Step "获取最新对局数据"
    $data = Join-Path $run "aramhex-data"
    Run "下载 aramhex-data" $script:Bash @("tools/get_data.sh", ($data -replace "\\", "/"))
    $tft = Join-Path $run "tftstats-site"
    # 云顶统计，作者同意放进安装包。拿不到就用上一个版本里的，不耽误大乱斗发新数据
    if ((Try-Run git @("clone", "--depth", "1", "https://github.com/carsonhu/tftstats-site.git", $tft)) -ne 0) {
        Warn "没有拿到 tftstats 的数据，云顶统计用上一个版本里的"
        $tft = $null
    }

    Step "算版本号和更新说明"
    $notes = Join-Path $run "release_notes.md"
    $planJson = & python tools\release_local.py plan $data $notes  # 提醒和出错的原因直接显示出来
    if ($LASTEXITCODE -ne 0) { throw "算版本号失败" }
    $plan = $planJson | ConvertFrom-Json
    $version = $plan.version
    $packVersion = $version
    if (Get-Output git @("tag", "--list", "v$version")) {
        if (-not $PackOnly) { throw "v$version 已经发布过了：没有新的说明文件，也没有新一期数据" }
        $packVersion = "99.0.0"  # 和 CI 演练一样，随便用一个比已发布的都新的
        Warn "v$version 已经发布过，这次试打用版本号 $packVersion"
    }
    if (-not $PackOnly) {
        if (Get-Output gh @("release", "view", "v$version", "-R", $GithubRepo, "--json", "tagName")) {
            throw "$GithubRepo 上已经有 v$version 了"
        }
    }
    Write-Host "版本号 $version（$($plan.patch) 数据第 $($plan.seq) 期）"

    Step "下载上一个版本"
    # 两个用处：和它比着生成增量包；这次下载不到的图标和云顶资料从它里面拿
    $download = @("download", "github", "--repoUrl", "https://github.com/$GithubRepo", "--channel", $channel, "-o", $releases)
    if ($env:GH_TOKEN) { $download += @("--token", $env:GH_TOKEN) }
    foreach ($wait in 10, 30, 0) {
        if ((Try-Run vpk $download) -eq 0) { break }
        if ($wait) { Start-Sleep $wait }
    }
    $previous = $null
    $old = Get-ChildItem $releases -Filter "*-full.nupkg" -ErrorAction SilentlyContinue | Select-Object -Last 1
    if ($old) {
        $previous = Join-Path $run "previous"
        Run "解开上一个版本" python @("-m", "zipfile", "-e", $old.FullName, $previous)
        Write-Host "上一个版本：$($old.Name)"
    } else {
        Warn "没有下载到上一个版本，这次没有增量包"
    }

    Step "打包（含数据）"
    if (Test-Path $script:BuildFile) { $script:BuildBackup = [IO.File]::ReadAllText($script:BuildFile) }
    $script:BuildTouched = $true
    $builtAt = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $build = "BUILD_VERSION = `"$version`"`nDATA_SEQ = $($plan.seq)`nBUILT_AT = $builtAt`n"
    [IO.File]::WriteAllText($script:BuildFile, $build, (New-Object System.Text.UTF8Encoding $false))
    Set-Env "GRANDMASTER_DATA_REPO" $data
    Set-Env "GRANDMASTER_TFTSTATS_REPO" $tft
    Set-Env "GRANDMASTER_PREVIOUS_DATA" $(if ($previous) { Join-Path $previous "lib\app\data" } else { $null })
    $dist = Join-Path $Root "dist\Grandmaster"
    if (Test-Path $dist) { Remove-Item -Recurse -Force $dist }  # 打包失败时不要拿上次的程序去测
    & (Join-Path $Root "packaging\build_windows.ps1")
    $exe = Join-Path $dist "Grandmaster.exe"
    if (-not (Test-Path $exe)) { throw "没有打出 Grandmaster.exe，看上面 PyInstaller 的输出" }

    Step "冒烟测试（命令行 + 界面自检）"
    # 窗口程序不会阻塞终端，用 Start-Process 等待并检查退出码
    $p = Start-Process $exe -ArgumentList "--data", "`"$dist\data`"", "champs", "--top", "3" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Grandmaster.exe 命令行退出码 $($p.ExitCode)" }
    $log = Join-Path $run "selftest.json"
    $p = Start-Process $exe -ArgumentList "--selftest", "`"$log`"" -Wait -PassThru
    if (Test-Path $log) { Get-Content -Encoding UTF8 $log }
    if ($p.ExitCode -ne 0) { throw "界面自检失败：$($p.ExitCode)" }

    Step "生成安装包、免安装包和增量包，试装增量包"
    $text = @([IO.File]::ReadAllText($notes)) + @(Get-Content -Encoding UTF8 (Join-Path $Root "dist\data_notes.md"))
    [IO.File]::WriteAllText($notes, ($text -join "`n") + "`n", (New-Object System.Text.UTF8Encoding $false))
    $pack = @("pack", "-u", $packId, "-v", $packVersion, "-p", $dist, "-e", "Grandmaster.exe", "--channel", $channel,
        "--packTitle", "Grandmaster", "--packAuthors", "Luffy180910", "-i", (Join-Path $Root "packaging\app.ico"),
        "--releaseNotes", $notes, "-o", $releases)
    $ok = (Try-Run vpk $pack) -eq 0
    if ($ok) { $ok = (Try-Run python @("packaging\check_delta.py", $releases)) -eq 0 }
    $deltaOk = $ok
    if (-not $ok) {
        # 多半是「*_ExecutionStub.exe」变了：换过软件名、图标，或者升级了 vpk（见 docs/dev/release.md）。
        # 改为只发完整包，使用者仍然能更新，只是要多下载几十 MB
        Warn "增量包不能用，改为只发完整包。发之前最好先查清原因（AGENTS.md 第 6 节第 1 条）"
        Get-ChildItem $releases -Filter "*$packVersion*" | ForEach-Object { Remove-Item -Force $_.FullName }
        Run "vpk pack" vpk ($pack + @("--delta", "none"))
    }
    Get-ChildItem $releases | ForEach-Object { "{0,-60} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB) }

    if ($PackOnly) {
        Step "试打完成，什么都没有上传"
        Write-Host "安装包和更新包在 $releases"
        Write-Host "程序在 $dist"
        return
    }

    Step "确认"
    $what = if ($deltaOk) { "" } else { "（没有增量包）" }
    Write-Host "要把 v$version 发布到 https://github.com/$GithubRepo/releases$what"
    if ($SkipCnb -or $script:SkipCnbNow) { Write-Host "不同步国内" } else { Write-Host "然后同步到 https://cnb.cool/$CnbRepo" }
    Write-Host "发出去以后使用者的软件会自动下载，没法收回。"
    if (-not $Yes) {
        $answer = Read-Host "确定发布吗？输入 y 发布，其他任意键取消"
        if ($answer -ne "y") { Write-Host "取消了，什么都没有上传。打好的包在 $releases"; return }
    }

    Step "发布到 GitHub Releases"
    # 频道每条 vpk 命令都要写，不写就当成默认的 win，找不到打好的包
    $upload = @("upload", "github", "--repoUrl", "https://github.com/$GithubRepo", "--token", $env:GH_TOKEN, "--channel", $channel,
        "-o", $releases, "--publish", "--releaseName", "Grandmaster v$version（$($plan.patch) 数据第 $($plan.seq) 期）", "--tag", "v$version")
    # 发到源码仓库时标签打在这次的提交上；发到单独的发行版仓库时那边没有这个提交，用它默认分支的
    if ($GithubRepo -eq $script:SourceRepo) { $upload += @("--targetCommitish", $script:Head) }
    if ((Try-Run vpk $upload) -ne 0) { throw "vpk upload 失败。已经传上去的文件在 GitHub 的草稿或 Release 里，查看后再重跑" }
    if ((Try-Run gh @("release", "edit", "v$version", "-R", $GithubRepo, "--notes-file", $notes)) -ne 0) {
        Warn "发布说明没写上，版本已经发出去了。手动运行：gh release edit v$version -R $GithubRepo --notes-file `"$notes`""
    }

    # 下一次的版本号是看源码仓库里的标签算的，标签必须回到源码仓库
    Step "给源码打标签 v$version"
    Run "拉取标签" git @("fetch", "--tags", "--force", "origin")
    if (-not (Get-Output git @("tag", "--list", "v$version"))) {
        Run "打标签" git @("tag", "v$version", $script:Head)
        if ((Try-Run git @("push", "origin", "refs/tags/v$version")) -ne 0) {
            Warn "标签没推上去，下次算版本号会出错。手动运行：git push origin refs/tags/v$version"
        }
    }

    if ($plan.follow) {
        Step "让试用的人也更新到这个正式版"
        if ($GithubRepo -ne $script:Info.github) {
            Warn "试用版在 $($script:Info.github)，这次发到了 $GithubRepo，不接；trial_line.py 只认软件里写的仓库"
        } elseif ((Try-Run python @("packaging\trial_line.py", "follow", $releases, $version)) -ne 0) {
            Warn "没接上，不影响正式版，下次发布会再试"
        }
    }

    if ($SkipCnb -or $script:SkipCnbNow) {
        Warn "没有同步到国内。以后要补：设好 CNB_TOKEN，运行 python tools\release_local.py mirror --github $GithubRepo --cnb $CnbRepo"
    } else {
        Step "同步到国内（CNB）"
        if ((Try-Run python @("tools\release_local.py", "mirror", "--github", $GithubRepo, "--cnb", $CnbRepo)) -ne 0) {
            Warn "没有同步成。上次没传完的会接着传，再运行一次：python tools\release_local.py mirror --github $GithubRepo --cnb $CnbRepo（要先设好 CNB_TOKEN）"
        }
    }

    Step "发布完成：v$version"
    Write-Host "https://github.com/$GithubRepo/releases/tag/v$version"
}

$code = 0
$location = Get-Location
$encoding = [Console]::OutputEncoding
try {
    Main
} catch {
    Write-Host ""
    Write-Host "停下了：$($_.Exception.Message)" -ForegroundColor Red
    $code = 1
} finally {
    # _build.py 只给这次打包用，改回原来的样子，平时在本机运行时版本号照旧
    if ($script:BuildTouched) {
        if ($null -ne $script:BuildBackup) { [IO.File]::WriteAllText($script:BuildFile, $script:BuildBackup) }
        elseif (Test-Path $script:BuildFile) { Remove-Item -Force $script:BuildFile }
    }
    foreach ($name in @($script:SavedEnv.Keys)) { [Environment]::SetEnvironmentVariable($name, $script:SavedEnv[$name], "Process") }
    [Console]::OutputEncoding = $encoding
    Set-Location $location
}
exit $code
