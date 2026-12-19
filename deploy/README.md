# VPSへの設置（試運転）
1. /opt/book-select にこのフォルダ一式を置く（data/ は実行時に作られる）
2. /etc/book-select.env に GCHAT_WEBHOOK=（通知先のURL）を書く。パーミッションは600
3. deploy/bookselect-daily.service と .timer を /etc/systemd/system/ に置く
4. systemctl daemon-reload && systemctl enable --now bookselect-daily.timer
5. 1時間ごとに動く。最初の1週間は試運転: 候補の記録のみ（公開しない）。data/log.jsonl と data/日付/ を見る
   - candidates が 0 件続く → 読書メーター・国会図書館の読み取りを実ページに合わせて直す

## 本の紹介を厚くする（任意のキー）
/etc/book-select.env に次を足すと、毎時の実行で自動的に使われる（無ければその機能だけ休む）。
- RAKUTEN_APP_ID / RAKUTEN_ACCESS_KEY: 楽天ウェブサービスのアプリIDとアクセスキー。あらすじ・判型・発売日・レビュー評価を表示する。
- ANTHROPIC_API_KEY: 「今日の一冊」にひとこと紹介（あらすじだけを材料にした1行）を付ける。先に `sh deploy/install-blurb.sh` を1回実行する。
