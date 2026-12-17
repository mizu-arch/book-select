#!/bin/bash
# サーバーで1回だけ実行する。ダッシュボード（bookselect.jp/d/）をパスワード付きで公開する。
# パスワードはこの画面で本人が入力する（記録や送信はしない）。
set -eu
[ "$(id -u)" = 0 ] || { echo "sudo で実行してください"; exit 1; }
PRIV=/var/www/bookselect-private/d
mkdir -p "$PRIV"
chmod 755 /var/www/bookselect-private "$PRIV"
command -v openssl >/dev/null || apt-get install -y -qq openssl
read -r -p "ダッシュボードのユーザー名（例: bookselect）: " U
read -r -s -p "パスワード: " P; echo
read -r -s -p "もう一度: " P2; echo
[ "$P" = "$P2" ] && [ -n "$P" ] || { echo "一致しません。もう一度やり直してください"; exit 1; }
printf '%s:%s\n' "$U" "$(openssl passwd -apr1 "$P")" > /etc/nginx/.bookselect-htpasswd
chmod 640 /etc/nginx/.bookselect-htpasswd
chgrp www-data /etc/nginx/.bookselect-htpasswd 2>/dev/null || true
CONF=/etc/nginx/sites-available/bookselect
if ! grep -q "location /d/" "$CONF"; then
  # certbotが書き換えたあとでも、全部の server ブロックに入るよう最初の root の直後へ足す
  sed -i '0,/root \/var\/www\/bookselect;/s##root /var/www/bookselect;\n    location /d/ { alias /var/www/bookselect-private/d/; auth_basic "BOOK SELECT"; auth_basic_user_file /etc/nginx/.bookselect-htpasswd; index index.html; }#' "$CONF"
fi
nginx -t
systemctl reload nginx
echo "DASHBOARD_AUTH_OK"
