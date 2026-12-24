#!/bin/bash
# 把一个分支做成试用版：bash tools/trial.sh [分支，默认是当前分支]
# 合并到 trial 分支再推送，几分钟后打开了试用开关的人点「检查更新」就能装上。别的对话正在试的改动会留着。
# 合并在临时目录里做，不动你手上的文件。先提交再运行。
set -euo pipefail
branch=${1:-$(git branch --show-current)}
[ -n "$branch" ] && [ "$branch" != trial ] || { echo "要在改动所在的分支上运行，或者写上分支名" >&2; exit 1; }
# 写明要哪两个分支：有的仓库副本只拉了 main，直接 git fetch 看不到别的对话推上去的 trial
git fetch -q origin +refs/heads/main:refs/remotes/origin/main
if git ls-remote --exit-code --heads origin trial > /dev/null; then
  git fetch -q origin +refs/heads/trial:refs/remotes/origin/trial
  start=origin/trial
else
  start=origin/main
fi
tmp=$(mktemp -d)
trap 'git worktree remove --force "$tmp" 2>/dev/null || true' EXIT
git worktree add -q --detach "$tmp" "$start"
for from in origin/main "$branch"; do
  git -C "$tmp" merge -q --no-edit -m "试用：合并 $from" "$from" || {
    echo "合并 $from 时有冲突：$(git -C "$tmp" diff --name-only --diff-filter=U | tr '\n' ' ')。自己切到 trial 上合并好再推送" >&2; exit 1; }
done
git -C "$tmp" push -q origin HEAD:refs/heads/trial
echo "已经推送到 trial：$(git -C "$tmp" log --oneline -1)"
