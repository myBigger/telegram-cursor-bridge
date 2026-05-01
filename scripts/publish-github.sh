#!/usr/bin/env bash
# 在本机执行：先确保已 gh auth login，再创建公开仓库并推送。
set -euo pipefail
cd "$(dirname "$0")/.."

if ! gh auth status >/dev/null 2>&1; then
  echo "请先运行: gh auth login -h github.com" >&2
  exit 1
fi

NAME="${1:-telegram-cursor-bridge}"
DESC="${2:-Telegram bot gateway for local Cursor agent CLI (strict security model)}"

if git remote get-url origin >/dev/null 2>&1; then
  echo "remote origin 已存在，直接推送..."
  git push -u origin main
else
  gh repo create "$NAME" --public --source=. --remote=origin --push --description "$DESC"
fi

echo "完成。仓库: https://github.com/$(gh api user -q .login)/$NAME"
