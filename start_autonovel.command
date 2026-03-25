#!/bin/zsh

set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

echo "Autonovel Studio 正在启动..."
echo "项目目录: $SCRIPT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo ""
  echo "未找到 python3，请先安装 Python 3.9+。"
  echo "macOS 可先执行: xcode-select --install"
  echo ""
  read "?按回车键退出..."
  exit 1
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp ".env.example" ".env"
  echo ""
  echo "已自动创建 .env。"
  echo "如果要使用真实模型，请把 OPENAI_API_KEY 填进 .env。"
fi

echo ""
echo "浏览器将打开本地 GUI；按 Ctrl+C 可停止服务。"
echo ""

python3 -m autonovel.webapp "$@"
STATUS=$?

if [ $STATUS -ne 0 ]; then
  echo ""
  echo "启动失败，退出码: $STATUS"
  read "?按回车键退出..."
  exit $STATUS
fi
