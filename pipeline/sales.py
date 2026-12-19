"""楽天アフィリエイトの成果（期間別・日別のCSV）を読み、ダッシュボード用の data/sales.json にまとめる。

楽天アフィリエイトには成果を取り出すAPIがないため、毎朝の定期実行がサーバーのChrome（楽天にログイン済み）で
「期間別成果」のCSVを bookselect-rakuten-YYYY-MM.csv という名前でダウンロードフォルダに保存する。
ここではそのファイルを探して読み、日ごとの数字を sales.json に上書き・追記する（未確定の数字は日々変わるため）。
"""
from __future__ import annotations

import csv
import glob
import io
import json
import re
from pathlib import Path

DEFAULT_GLOBS = (
    "/home/*/Downloads/bookselect-rakuten-*.csv",
    "/home/*/ダウンロード/bookselect-rakuten-*.csv",
    "/root/Downloads/bookselect-rakuten-*.csv",
)
_DATE = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")


def _num(s: str) -> int:
    s = re.sub(r"[^\d.\-]", "", s or "")
    try:
        return int(float(s)) if s else 0
    except ValueError:
        return 0


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def parse_csv(text: str) -> dict:
    """期間別成果のCSV → {日付: {date, reward, clicks, orders, amount}}。見出しの並びに合わせて読む。"""
    out: dict = {}
    cols: dict | None = None
    for row in csv.reader(io.StringIO(text)):
        cells = [c.strip() for c in row]
        if not cells or not cells[0]:
            continue
        if cells[0] == "発生日":
            cols = {name: i for i, name in enumerate(cells)}
            continue
        m = _DATE.match(cells[0])
        if not m or cols is None:
            continue
        d = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

        def get(name: str) -> int:
            i = cols.get(name)
            return _num(cells[i]) if i is not None and i < len(cells) else 0
        out[d] = {"date": d, "reward": get("成果報酬"), "clicks": get("クリック数"),
                  "orders": get("売上件数"), "amount": get("売上金額")}
    return out


def find_files(patterns=DEFAULT_GLOBS) -> list:
    files: list = []
    for p in patterns:
        files += [Path(f) for f in glob.glob(p)]
    return sorted(files, key=lambda f: f.stat().st_mtime)   # 新しいファイルを後に読んで上書きする


def _cleanup(patterns, keep_days: int = 7) -> None:
    """毎日同じ名前で保存すると「(1)」付きのファイルが増えるので、7日より古いものは消す（中身は sales.json に残っている）。"""
    import time
    limit = time.time() - keep_days * 86400
    for f in find_files(patterns):
        try:
            if f.stat().st_mtime < limit:
                f.unlink()
        except OSError:
            continue


def update(data: Path, patterns=DEFAULT_GLOBS) -> int:
    """見つかったCSVを sales.json に取り込む。取り込んだ日数を返す（ファイルがなければ0で、何も変えない）。"""
    days: dict = {}
    for f in find_files(patterns):
        try:
            days.update(parse_csv(_decode(f.read_bytes())))
        except OSError:
            continue
    _cleanup(patterns)
    if not days:
        return 0
    path = data / "sales.json"
    try:
        old = json.loads(path.read_text()) if path.exists() else []
    except ValueError:
        old = []
    merged = {r["date"]: r for r in old if isinstance(r, dict) and r.get("date")}
    merged.update(days)
    data.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([merged[k] for k in sorted(merged)], ensure_ascii=False))
    return len(days)
