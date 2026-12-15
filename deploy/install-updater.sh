#!/bin/bash
# 1回だけ実行する。自動更新の仕組み(git と timer)を入れ、すぐ1回更新する。
set -e
apt-get install -y git >/dev/null
rm -rf /opt/book-select-repo
git clone --depth 1 https://github.com/mizu-arch/book-select /opt/book-select-repo
mkdir -p /opt/book-select/deploy
cp /opt/book-select-repo/deploy/update.sh /opt/book-select-repo/deploy/bookselect-update.service \
   /opt/book-select-repo/deploy/bookselect-update.timer /opt/book-select/deploy/
chmod +x /opt/book-select/deploy/update.sh
cp /opt/book-select/deploy/bookselect-update.service /opt/book-select/deploy/bookselect-update.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now bookselect-update.timer
systemctl start bookselect-update.service || true
sleep 3
tail -n 8 /var/log/bookselect-update.log
echo "UPDATER_INSTALLED"
