#!/bin/sh
# 「今日の一冊」のひとこと紹介に使う Anthropic の公式ライブラリを入れる（1回だけ実行）。
# キーは /etc/book-select.env に ANTHROPIC_API_KEY=... と書く（このファイルには書かない）。
set -e
command -v pip3 >/dev/null || apt-get install -y -qq python3-pip
pip3 install -q --break-system-packages --upgrade anthropic
python3 -c "import anthropic; print('anthropic', anthropic.__version__, 'OK')"
