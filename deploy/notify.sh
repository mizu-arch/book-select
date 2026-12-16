#!/bin/sh
# Googleチャットへ通知する。Webhook URLは /etc/book-select.env の
# GCHAT_WEBHOOK に入れる（このリポジトリには書かない）。未設定なら何もしない。
[ -n "$GCHAT_WEBHOOK" ] || exit 0
# 改行・引用符・円記号をJSON用にエスケープする
MSG=$(printf '%s' "$1" | sed ':a;N;$!ba;s/\\/\\\\/g;s/"/\\"/g;s/\n/\\n/g')
curl -s -m 20 -H 'Content-Type: application/json' \
  -d "{\"text\": \"$MSG\"}" "$GCHAT_WEBHOOK" >/dev/null
