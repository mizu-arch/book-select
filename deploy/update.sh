#!/bin/bash
# GitHub の main を取り込み、テストが通ったときだけ /opt/book-select のプログラムを入れ替える。
# データ(data/)と秘密(/etc/book-select.env)には触れない。失敗したら何も変えず通知する。
set -u
REPO_URL="https://github.com/mizu-arch/book-select"
SRC=/opt/book-select-repo
DST=/opt/book-select
LOG=/var/log/bookselect-update.log
exec >>"$LOG" 2>&1
echo "== $(date -Is) update start"

fail() { echo "FAILED: $1"; [ -x "$DST/deploy/notify.sh" ] && "$DST/deploy/notify.sh" "BOOK SELECT: 自動更新に失敗しました（$1）"; exit 1; }

if [ ! -d "$SRC/.git" ]; then
  git clone --depth 1 "$REPO_URL" "$SRC" || fail "clone"
else
  git -C "$SRC" fetch --depth 1 origin main || fail "fetch"
  git -C "$SRC" reset --hard origin/main || fail "reset"
fi

# 画像などの素材は、コードの更新の有無にかかわらず毎回そろえる（ヘッダーの写真・共有画像用）
mkdir -p "$DST/assets" && cp -a "$SRC/assets/." "$DST/assets/" 2>/dev/null

NEW=$(git -C "$SRC" rev-parse HEAD)
OLD=$(cat "$DST/.deployed_commit" 2>/dev/null || echo none)
if [ "$NEW" = "$OLD" ]; then echo "no change ($NEW)"; exit 0; fi

(cd "$SRC" && python3 -m unittest discover -s tests -t . >/tmp/bs-update-test.log 2>&1) \
  || { tail -5 /tmp/bs-update-test.log; fail "テスト不合格 ${NEW:0:7}"; }

BACKUP=/opt/book-select-backup
rm -rf "$BACKUP" && mkdir -p "$BACKUP"
for d in pipeline config deploy tests; do [ -d "$DST/$d" ] && cp -a "$DST/$d" "$BACKUP/"; done
for d in pipeline config deploy tests; do
  rm -rf "$DST/$d.new" && cp -a "$SRC/$d" "$DST/$d.new" && rm -rf "$DST/$d" && mv "$DST/$d.new" "$DST/$d" || fail "copy $d"
done
chmod +x "$DST/deploy/"*.sh
cp "$DST/deploy/bookselect-daily.service" "$DST/deploy/bookselect-daily.timer" \
   "$DST/deploy/bookselect-update.service" "$DST/deploy/bookselect-update.timer" /etc/systemd/system/ 2>/dev/null
systemctl daemon-reload
echo "$NEW" > "$DST/.deployed_commit"
echo "updated $OLD -> $NEW"
"$DST/deploy/notify.sh" "BOOK SELECT: プログラムを更新しました（${NEW:0:7}）" || true
