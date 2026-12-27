"""本のページの題名・説明文・紹介文に入れる事実（文庫などの形、受賞、映像化）を用意する。

使うのは確かめた事実だけ。
- 形とレーベル: openBD の書誌データのレーベル名（「新潮文庫」など）と、読書メーターの「形式」
- 受賞・映像化: 出典を確かめて書いた config/book_facts.json
- 芥川賞・直木賞の候補作と受賞作: 特集ページの設定（config/features.json）
分からない項目は空のままにし、題名にも紹介文にも入れない。
"""
from __future__ import annotations
import json
import re
import unicodedata
from pathlib import Path

from . import openbd


def load(path: Path) -> dict[str, dict]:
    """isbn → {"author": 表記の直し, "synopsis": 内容紹介があらすじか, "facts": [{"word", "text", "sources"}]}"""
    if not path.exists():
        return {}
    out: dict[str, dict] = {}
    for b in json.loads(path.read_text()).get("books", []):
        for isbn in b.get("isbn", []):
            out[isbn] = {"author": b.get("author", ""), "synopsis": b.get("synopsis", True), "facts": list(b.get("facts", []))}
    return out


def prize_facts(features: list[dict]) -> dict[str, list[dict]]:
    """芥川賞・直木賞の特集（slug が akutagawa-naoki-回数）から、候補作・受賞作の事実を作る。"""
    out: dict[str, list[dict]] = {}
    for f in features or []:
        m = re.fullmatch(r"akutagawa-naoki-(\d+)", f.get("slug", ""))
        if not m:
            continue
        for g in f.get("groups", []):
            name = g.get("name", "")
            prize = next((p for p in ("芥川賞", "直木賞") if p in name), "")
            if not prize or "前回" in name:
                continue
            for it in g.get("items", []):
                isbn = "".join(c for c in it.get("isbn", "") if c.isdigit())
                if not isbn or it.get("none"):
                    continue
                if it.get("winner") or "受賞作" in name:
                    kind = "受賞作"
                elif "候補作" in name:
                    kind = "候補作"
                else:
                    continue
                word = f"第{m.group(1)}回{prize}{kind}"
                fact = {"word": word, "text": f"{word}です。",
                        "sources": [[f"BOOK SELECT {f['title']}", f"https://bookselect.jp/special/{f['slug']}/"]]}
                if kind == "受賞作":     # 候補の一覧と受賞の一覧の両方にあるときは、受賞を優先する
                    out[isbn] = [fact]
                else:
                    out.setdefault(isbn, [fact])
    return out


def merge(book_facts: dict[str, dict], prizes: dict[str, list[dict]]) -> dict[str, dict]:
    out = {k: dict(v, facts=list(v.get("facts", []))) for k, v in book_facts.items()}
    for isbn, fs in prizes.items():
        cur = out.setdefault(isbn, {"author": "", "facts": []})
        have = {x.get("word") for x in cur["facts"]}
        cur["facts"] = [x for x in fs if x["word"] not in have] + cur["facts"]
    return out


def labels(isbns, store: Path, fetch=openbd.default_fetch) -> dict[str, str]:
    """isbn → レーベル名（「新潮文庫」など）。まだ分からない本だけ openBD に聞き、store に残す。失敗しても止めない。"""
    saved: dict[str, str] = {}
    try:
        if store.exists():
            saved = json.loads(store.read_text())
        missing = sorted({i for i in isbns if i and not saved.get(i)})
        for i in range(0, len(missing), 200):
            for rec in json.loads(fetch(openbd.API + ",".join(missing[i:i + 200]))):
                s = (rec or {}).get("summary") or {}
                if s.get("isbn") and s.get("series"):
                    saved[s["isbn"]] = clean_label(s["series"])
        if missing:
            store.parent.mkdir(parents=True, exist_ok=True)
            store.write_text(json.dumps(saved, ensure_ascii=False))
    except Exception as e:
        print("labels failed:", e)
    return saved


def clean_label(series: str) -> str:
    """『朝日新書１０８１』→『朝日新書』、『ハヤカワ文庫 NV』→『ハヤカワ文庫NV』。"""
    t = unicodedata.normalize("NFKC", series)
    t = re.sub(r"\s*[\d\-]+$", "", t.strip())
    return re.sub(r"(?<=[^\x00-\x7f])\s+(?=[A-Z])", "", t).strip()


def form(b: dict, label: str = "") -> str:
    """題名に添える本の形。レーベル名に文庫・新書が入っていればレーベル名、無ければ文庫・新書・単行本・コミック。"""
    if re.search(r"文庫|新書", label):
        return label
    if re.search(r"(文庫|新書)$", b.get("publisher", "")):   # 出版社の欄に『新潮文庫』と入っている本
        return b["publisher"]
    raw = (b.get("rakuten") or {}).get("size") or (b.get("bookmeter") or {}).get("binding") or ""
    for key, name in (("文庫", "文庫"), ("新書", "新書"), ("コミック", "コミック"),
                      ("単行本", "単行本"), ("ハードカバー", "単行本")):
        if key in raw:
            return name
    return ""
