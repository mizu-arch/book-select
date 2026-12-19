"""「今日の一冊」に添える、ひとこと紹介（1行）を作る。

材料は出版社のあらすじだけ。あらすじが無い本には作らない（中身を想像で書かせないため）。
キーは /etc/book-select.env の ANTHROPIC_API_KEY。無い・失敗したときは何も付けない。
1冊につき1回だけ作り、data/blurbs.json に残す（毎時の実行で作り直さない）。
"""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Callable

MODEL = "claude-opus-5-5"
MAX_CHARS = 45

SYSTEM = (
    "あなたは本屋の書店員です。渡された出版社のあらすじだけを材料に、"
    "この本がどんな気分の人・どんな時間に合うかを、日本語の1文（40字以内）で書いてください。"
    "あらすじに無い出来事・登場人物・結末・評価は書かないこと。"
    "「必読」「衝撃の」「涙が止まらない」などの大げさな宣伝文句、絵文字、感嘆符は使わないこと。"
    "落ち着いた、ていねいな話し言葉で。文だけを出力し、かぎかっこや前置きは付けないこと。"
)

Generate = Callable[[str, str], str]


def default_generate(title: str, caption: str) -> str:
    import anthropic   # サーバーに入っていなければ、呼び出し側で何もしない扱いになる
    client = anthropic.Anthropic()   # ANTHROPIC_API_KEY を環境変数から読む
    msg = client.beta.messages.create(
        model=MODEL,
        max_tokens=2000,
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        messages=[{"role": "user", "content": f"書名: {title}\nあらすじ: {caption}"}],
    )
    if msg.stop_reason != "end_turn":
        return ""
    return "".join(getattr(b, "text", "") for b in msg.content if b.type == "text")


def clean(text: str) -> str:
    """1行・短さ・記号の決まりを守っているものだけ通す。守っていなければ空文字。"""
    t = re.sub(r"\s+", " ", text or "").strip().strip("「」『』\"")
    if not t or len(t) > MAX_CHARS or "\n" in (text or "").strip() or re.search(r"[!！\U0001F300-\U0001FAFF]", t):
        return ""
    return t


def add_blurb(pick: dict, env: dict, store: Path, generate: Generate = default_generate) -> str:
    """先頭の本に blurb を付ける。付けた文（無ければ空文字）を返す。"""
    isbn = "".join(c for c in pick.get("isbn", "") if c.isdigit())
    caption = (pick.get("rakuten") or {}).get("caption") or pick.get("description") or ""
    saved = json.loads(store.read_text()) if store.exists() else {}
    if isbn in saved:
        if saved[isbn]:
            pick["blurb"] = saved[isbn]
        return saved[isbn]
    if not isbn or len(caption) < 40 or not env.get("ANTHROPIC_API_KEY"):
        return ""
    try:
        line = clean(generate(pick.get("title", ""), caption))
    except Exception as e:   # 失敗してもページ作りは続ける。次の実行でもう一度試す
        print("blurb failed:", e)
        return ""
    saved[isbn] = line   # 決まりを守れなかった本も空で記録し、毎時作り直して料金がかさむのを防ぐ
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps(saved, ensure_ascii=False))
    if line:
        pick["blurb"] = line
    return line
