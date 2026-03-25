#!/bin/sh

set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp ".env.example" ".env"
  echo "已自动创建 .env；需要真实生成时请填写 OPENAI_API_KEY。"
fi

exec python3 -m autonovel.webapp "$@"
