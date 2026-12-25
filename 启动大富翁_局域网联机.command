#!/usr/bin/env bash
cd "$(dirname "$0")"
echo "=================================================="
echo "  大富翁 Monopoly 一键启动（支持同 Wi-Fi 手机扫码）"
echo "=================================================="
if command -v python3 >/dev/null 2>&1; then
  python3 server.py --lan
elif command -v python >/dev/null 2>&1; then
  python server.py --lan
else
  echo "未检测到 Python 3，请先安装 Python 3。"
  read -r -p "按回车键退出..."
fi
