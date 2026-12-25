#!/usr/bin/env bash
cd "$(dirname "$0")"
echo "============================================================"
echo "  大富翁 Monopoly 一键公网联机（手机 / iPad 跨网直接玩）"
echo "============================================================"
if ! command -v cloudflared >/dev/null 2>&1 && [ ! -x "./cloudflared" ]; then
  echo "未检测到 cloudflared，请先运行: brew install cloudflared"
  read -r -p "按回车键退出..."
  exit 1
fi
python3 -u server.py --lan --public
