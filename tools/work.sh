#!/bin/bash
# 开发时要用的几条命令。几个对话同时改的时候，一个对话一个文件夹，进 main 只走 land。
#
#   bash tools/work.sh new feat/round-picker     从最新的 main 开一个分支，放进单独的文件夹
#   bash tools/work.sh list                      谁在改什么，落后多少，有没有和别人改到同一个文件
#   bash tools/work.sh test [文件或目录]          跑测试，不写就是全部，约 10 秒
#   bash tools/work.sh shots                     把每一页画成图片，列出和改之前不一样的，约 10 秒
#   bash tools/work.sh land "一句话说清改了什么"   合进最新的 main，跑一遍全部测试再推送（只改说明的不跑）。不会发布，先攒着
#   bash tools/work.sh done feat/round-picker    合并以后，删掉这个分支和它的文件夹
#
# land 后面可以再写几段，会放进提交说明里。动到了打包或更新的，先在 refactor/ 开头的分支上演练过，再加 --rehearsed。
set -euo pipefail

say() { echo "$*"; }
die() { echo "$*" >&2; exit 1; }
home=$(git worktree list --porcelain | sed -n '1s/^worktree //p')  # 主文件夹
# 改到这些，更新坏了就没法远程修好，一定要先演练
risky='^(packaging/|pyproject\.toml$|\.github/workflows/release\.yml$|src/grandmaster/(system/update|services/update_service|ui/theme/app_icon))'

# 这几个不用演练：坏了会在打包时当场失败，发不出去，伤不到装好的软件
harmless='^packaging/(RELEASE_NOTES\.md|bundle_data\.py|bundle_tft\.py|make_icon\.py)$'
# 只改了这些就不跑测试。README.md 不在里面：有测试会读它
prose='^(docs/|changes/|AGENTS\.md$)'

# 连 GitHub 经常断，多试几次
again() {
  local n
  for n in 1 2 3 4 5; do "$@" && return 0; sleep "${WORK_WAIT:-3}"; done
  return 1
}
fetch() { again git fetch -q --prune origin '+refs/heads/*:refs/remotes/origin/*' || die "连不上 GitHub，等一会儿再试"; }
folder_of() { git worktree list --porcelain | awk -v b="branch refs/heads/$1" '/^worktree /{f=substr($0,10)} $0==b{print f}'; }
joined() { tr '\n' ' ' | sed 's/ $//; s/ /、/g'; }
few() { awk 'NR <= 5 { printf "%s%s", (NR > 1 ? "、" : ""), $0 } END { if (NR > 5) printf " 等 %d 个", NR }'; }  # 挪过很多文件的分支，全列出来没法看

new() {
  local name=${1:-} folder
  [[ $name == */* ]] || die "写上分支名，例如 feat/round-picker、fix/hotkeys；动到打包或更新的用 refactor/ 开头"
  fetch
  ! git show-ref -q "refs/heads/$name" "refs/remotes/origin/$name" || die "已经有 $name 了，换个名字，或者用 list 看看是谁在改"
  folder="$home-${name//\//-}"
  git worktree add -q --no-track -b "$name" "$folder" origin/main
  say "开好了：$folder"
  say "在这个文件夹里开新的对话，别的对话切分支、改文件都不会碰到它"
}

list() {
  local tmp branch ref folder other same n=0
  fetch
  tmp=$(mktemp -d); trap "rm -rf '$tmp'" EXIT
  # 本机的分支，加上只在 GitHub 上有的。已经合并的不列
  { git for-each-ref --format='%(refname:short)' refs/heads
    git for-each-ref --format='%(refname:lstrip=3)' refs/remotes/origin; } | sort -u | grep -vxE 'main|trial|HEAD' > "$tmp/names" || true
  while read -r branch; do
    ref=$branch; git show-ref -q --verify "refs/heads/$branch" || ref=origin/$branch
    folder=$(folder_of "$branch")
    { git diff --name-only --no-renames "origin/main...$ref"
      [ -z "$folder" ] || git -C "$folder" status --porcelain --no-renames | cut -c4-; } | sort -u > "$tmp/files"
    [ -s "$tmp/files" ] || [ -n "$folder" ] || continue
    n=$((n + 1)); mv "$tmp/files" "$tmp/$n"
    printf '%s\n' "$branch" >> "$tmp/open"
    printf '%s 个提交还没合并，落后 main %s 个%s\n' "$(git rev-list --count --no-merges "origin/main..$ref")" "$(git rev-list --count "$ref..origin/main")" \
      "$([ -z "$folder" ] || { printf '，在 %s' "$folder"; [ -z "$(git -C "$folder" status --porcelain)" ] || printf '（有没提交的改动）'; })" > "$tmp/$n.about"
    git diff --name-only --no-renames "$ref...origin/main" | sort -u > "$tmp/$n.main"
  done < "$tmp/names"
  [ "$n" -gt 0 ] || { say "没有别的分支在改"; return; }
  for ((i = 1; i <= n; i++)); do
    say "$(sed -n "${i}p" "$tmp/open")：$(cat "$tmp/$i.about")"
    same=$(comm -12 "$tmp/$i" "$tmp/$i.main" | few); [ -z "$same" ] || say "    main 后来也改了：$same"
    for ((other = 1; other <= n; other++)); do
      [ "$other" -ne "$i" ] || continue
      same=$(comm -12 "$tmp/$i" "$tmp/$other" | few); [ -z "$same" ] || say "    和 $(sed -n "${other}p" "$tmp/open") 都改了：$same"
    done
  done
}

# 单独的文件夹里没有 .venv，都用主文件夹的
python() {
  local which=python3
  [ ! -x "$home/.venv/bin/python" ] || which="$home/.venv/bin/python"
  command "${PYTHON:-$which}" "$@"
}

# 正式发布过的说明都叫什么。再用同样的名字，发布页上不会写
published_notes() {
  local tag
  for tag in $(git tag --list 'v*' | grep -v trial); do git ls-tree -r --name-only "$tag" -- changes/; done | grep -v README | sort -u
}

run_tests() {
  # 测试会连本机的假服务器，开着代理时不能绕出去
  export QT_QPA_PLATFORM=offscreen NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
  python -m pytest -n logical --dist worksteal "$@"
}

land() {
  local rehearsed="" branch top base commit touched reused code turn more=()
  [ "${1:-}" != --rehearsed ] || { rehearsed=1; shift; }
  [ -n "${1:-}" ] || die '写一句话说清改了什么：bash tools/work.sh land "选海克斯时先看第几轮"'
  branch=$(git branch --show-current); top=$(git rev-parse --show-toplevel); cd "$top"
  [ -n "$branch" ] && [ "$branch" != main ] && [ "$branch" != trial ] || die "要在改动所在的分支上运行"
  [ -z "$(git status --porcelain)" ] || die "还有没提交的改动，先提交：
$(git status --short)"
  local subject="合并 ${branch}：$1"; shift
  for part in "$@"; do more+=(-m "$part"); done
  for turn in 1 2 3 4 5; do
    fetch
    base=$(git rev-parse origin/main)
    ! git merge-base --is-ancestor HEAD "$base" || die "$branch 里没有 main 还没有的提交"
    git merge -q --no-edit -m "合并最新的 main" "$base" || die "和 main 有冲突：$(git diff --name-only --diff-filter=U | joined)。在这里改好、提交，再运行一次"
    touched=$(git diff --name-only --no-renames "$base" HEAD | grep -E "$risky" | grep -vE "$harmless" | joined || true)
    [ -z "$touched" ] || [ -n "$rehearsed" ] || die "动到了打包或更新：$touched
先推到 refactor/ 开头的分支演练，全部通过以后加上 --rehearsed 再运行（docs/dev/release.md）"
    reused=$(git diff --name-only --diff-filter=AM --no-renames "$base" HEAD -- changes/ | sort | comm -12 - <(published_notes) | joined)
    [ -z "$reused" ] || die "这个名字的说明以前发布过，发布页上不会再写，另起一个：$reused"
    code=$(git diff --name-only --no-renames "$base" HEAD | grep -vE "$prose" || true)
    if [ -n "$code" ]; then
      if [ -n "${WORK_TEST:-}" ]; then bash -c "$WORK_TEST"; else run_tests; fi || die "测试没过，没有推送"
    else
      say "只改了说明，不跑测试"
    fi
    [ -z "$(git status --porcelain)" ] || die "跑测试的时候文件变了，没有推送：
$(git status --short)"
    # 推上去的内容和刚测过的一模一样，只多一个合并的记录
    commit=$(git commit-tree "HEAD^{tree}" -p "$base" -p HEAD -m "$subject" ${more[@]+"${more[@]}"})
    for _ in 1 2 3 4 5; do
      git push -q origin "$commit:refs/heads/main" 2> /dev/null || sleep "${WORK_WAIT:-3}"
      fetch
      if git merge-base --is-ancestor "$commit" origin/main; then
        say "已经推送到 main：$(git log -1 --format='%h %s' "$commit")"
        say "还没有发布，先在 main 上攒着，作者说发布时再发（docs/dev/release.md）。收拾：bash tools/work.sh done $branch"
        return
      fi
      git merge-base --is-ancestor origin/main HEAD || break  # 测试的时候别人先合并了
    done
    ! git merge-base --is-ancestor origin/main HEAD || die "推不上去，没有合并：可能是连不上 GitHub，等一会儿再运行一次"
    say "测试的时候 main 又有了新的改动，合进来再测一遍"
  done
  die "main 一直在变，等别的对话合并完再试"
}

finish() {
  local name=${1:-} folder ref
  [ -n "$name" ] || die "写上要删的分支名"
  [ "$name" != main ] && [ "$name" != trial ] || die "$name 不能删"
  fetch
  git show-ref -q "refs/heads/$name" "refs/remotes/origin/$name" || die "没有 $name 这个分支"
  for ref in "refs/heads/$name" "refs/remotes/origin/$name"; do
    ! git show-ref -q --verify "$ref" || git merge-base --is-ancestor "$ref" origin/main || die "$name 里还有没合并到 main 的提交，没有删"
  done
  folder=$(folder_of "$name")
  if [ -n "$folder" ]; then
    [ "$folder" != "$home" ] || die "主文件夹还停在 $name 上，先切回 main"
    [ -z "$(git -C "$folder" status --porcelain)" ] || die "$folder 里还有没提交的改动，没有删"
    cd "$home"; git worktree remove "$folder"
  fi
  cd "$home"
  ! git show-ref -q --verify "refs/heads/$name" || git branch -q -D "$name"
  ! git show-ref -q --verify "refs/remotes/origin/$name" || again git push -q origin --delete "$name"
  say "删掉了 $name${folder:+ 和 $folder}"
}

command=${1:-}; [ $# -eq 0 ] || shift
case $command in
  new) new "$@" ;;
  list) list ;;
  test) run_tests "$@" ;;
  shots) python "$(git rev-parse --show-toplevel)/tools/render_ui.py" "$@" ;;
  land) land "$@" ;;
  done) finish "$@" ;;
  *) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
