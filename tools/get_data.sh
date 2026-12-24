#!/bin/bash
# 下载 aramhex-data 最新一期数据：bash tools/get_data.sh <目录>
# 整个仓库有 200 MB，全部克隆要半分钟；这里只取最新一期，几秒就好。
set -euo pipefail
git clone -q --depth 1 --filter=blob:none --sparse https://github.com/czgreat/aramhex-data.git "$1"
latest=$(python -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8-sig"))["path"])' "$1/latest.json" | tr -d '\r')
git -C "$1" sparse-checkout add "$latest"
