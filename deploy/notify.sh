#!/bin/sh
# 異常時だけGoogleチャットへ通知する。Webhook URLは /etc/book-select.env の
# GCHAT_WEBHOOK に入れる（このリポジトリには書かない）。未設定なら何もしない。
[ -n "$GCHAT_WEBHOOK" ] || exit 0
curl -s -m 20 -H 'Content-Type: application/json' \
  -d "{\"text\": \"$1\"}" "$GCHAT_WEBHOOK" >/dev/null
