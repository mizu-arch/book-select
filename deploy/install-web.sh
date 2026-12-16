#!/bin/bash
# サーバーで1回だけ実行する。nginx を入れて bookselect.jp の公開ページを配信できるようにする。
set -eu
[ "$(id -u)" = 0 ] || { echo "sudo で実行してください"; exit 1; }
DST=/opt/book-select
WEB=/var/www/bookselect

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nginx certbot python3-certbot-nginx
mkdir -p "$WEB"
chmod 755 "$WEB"

cat > /etc/nginx/sites-available/bookselect <<'NGX'
server {
    listen 80;
    listen [::]:80;
    server_name bookselect.jp www.bookselect.jp;
    root /var/www/bookselect;
    index index.html;
    location / { try_files $uri $uri/ =404; }
}
NGX
ln -sf /etc/nginx/sites-available/bookselect /etc/nginx/sites-enabled/bookselect
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl enable --now nginx
systemctl reload nginx

# 最新のページを一度作る
cd "$DST"
/usr/bin/python3 -m pipeline.run_daily --config config/feeds.json --data data --site "$WEB" || echo "ページ生成は次回の定期実行で行われます"
echo "WEB_INSTALLED"
