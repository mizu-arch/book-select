"""SNS投稿文を作り、認証キーがあれば自動投稿、なければチャットに下書きを送る。

キーは環境変数（/etc/book-select.env）から読む。
  Threads: THREADS_USER_ID, THREADS_ACCESS_TOKEN
Xへの投稿は、クラウドの定期実行「BOOK SELECT 毎朝のX投稿」（サーバーのChrome）の1本だけにする。
二重投稿を防ぐため、このプログラムは既定ではXへ投稿しない（post_x と鍵の読み込みは残してある。
APIへ切り替えるときは publish の targets に "X" を加え、定期実行を止める）。
"""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request
import uuid
from datetime import date

SITE = "https://bookselect.jp"
X_LIMIT = 140  # 日本語は1文字2カウント。余裕を見て全角140字以内ではなく安全側に短くする


def _hook(b: dict, n: int = 38) -> str:
    """紹介文の最初の一文を短くして返す。紹介文がなければ、話題の出どころだけを述べる。"""
    d = " ".join((b.get("description") or "").split())
    if d:
        first = d.split("。")[0]
        if len(first) > n:
            first = first[: n - 1] + "…"
        if len(first) >= 8:
            return first
    media = (b.get("media") or ["読書メーター"])[0]
    return f"{media}で話題になっている一冊です。"


def _title(b: dict, n: int = 30) -> str:
    t = b["title"].split(" : ")[0].split(" = ")[0]
    return "『" + (t if len(t) <= n else t[: n - 1] + "…") + "』"


def post_text(picks: list[dict], today: date, limit: int = 120, kind: str = "x") -> str:
    """今日の掲載から投稿文を作る。kind="x" は1冊＋一言、"threads" は3冊の長め。"""
    if not picks:
        return ""
    if kind == "threads":
        lines = ["みんなが夢中の本、今日の3冊をのぞいてみませんか？", ""]
        for b in picks[:3]:
            lines += [_title(b), _hook(b), ""]
        rest = len(picks) - 3
        if rest > 0:
            lines.append(f"ほか{rest}冊も、なぜ話題かの根拠つきで紹介しています")
        lines.append(SITE)
        return "\n".join(lines)[:480]
    top = picks[0]
    tail = f"\n{SITE}"
    head = "今日のみんなが夢中の本\n"
    title = _title(top) + "\n"
    room = limit - len(head) - len(title) - len(tail)
    hook = _hook(top)
    if len(hook) > room:
        hook = hook[: max(room - 1, 1)] + "…"
    return head + title + hook + tail


def should_post(state_file, today: date, hour: int, at_hour: int = 9) -> bool:
    if hour < at_hour:
        return False
    done = state_file.read_text().strip() if state_file.exists() else ""
    if done == today.isoformat():
        return False
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(today.isoformat())
    return True


def _enc(s: str) -> str:
    return urllib.parse.quote(s, safe="~")


def x_auth_header(method: str, url: str, env: dict, nonce: str | None = None, ts: str | None = None) -> str:
    p = {"oauth_consumer_key": env["X_API_KEY"], "oauth_nonce": nonce or uuid.uuid4().hex,
         "oauth_signature_method": "HMAC-SHA1", "oauth_timestamp": ts or str(int(time.time())),
         "oauth_token": env["X_ACCESS_TOKEN"], "oauth_version": "1.0"}
    base = "&".join([method.upper(), _enc(url), _enc("&".join(f"{_enc(k)}={_enc(v)}" for k, v in sorted(p.items())))])
    key = f"{_enc(env['X_API_SECRET'])}&{_enc(env['X_ACCESS_SECRET'])}"
    p["oauth_signature"] = base64.b64encode(hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{_enc(k)}="{_enc(v)}"' for k, v in sorted(p.items()))


def _http(req: urllib.request.Request) -> dict:
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def post_x(text: str, env: dict, http=_http) -> None:
    url = "https://api.x.com/2/tweets"
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(), method="POST",
                                 headers={"Authorization": x_auth_header("POST", url, env),
                                          "Content-Type": "application/json"})
    http(req)


def post_threads(text: str, env: dict, http=_http) -> None:
    uid, tok = env["THREADS_USER_ID"], env["THREADS_ACCESS_TOKEN"]
    base = f"https://graph.threads.net/v1.0/{uid}"
    q = urllib.parse.urlencode({"media_type": "TEXT", "text": text, "access_token": tok})
    cid = http(urllib.request.Request(f"{base}/threads?{q}", method="POST"))["id"]
    q = urllib.parse.urlencode({"creation_id": cid, "access_token": tok})
    http(urllib.request.Request(f"{base}/threads_publish?{q}", method="POST"))


def publish(text, env: dict, http=_http, targets: tuple[str, ...] = ("Threads",)) -> dict:
    """targets のうちキーが揃っている先へ投稿し、結果（先→ "ok" / "失敗: …" / "未設定"）を返す。"""
    out = {}
    for name, keys, fn in (("X", ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"), post_x),
                           ("Threads", ("THREADS_USER_ID", "THREADS_ACCESS_TOKEN"), post_threads)):
        if name not in targets:
            continue
        if not all(env.get(k) for k in keys):
            out[name] = "未設定"
            continue
        try:
            fn(text.get(name, "") if isinstance(text, dict) else text, env, http)
            out[name] = "ok"
        except Exception as e:
            out[name] = f"失敗: {e}"
    return out


def run_social(picks: list[dict], today: date, env: dict, http=_http) -> str:
    """投稿してチャット用の結果文を返す。"""
    texts = {"Threads": post_text(picks, today, kind="threads")}
    if not picks:
        return ""
    res = publish(texts, env, http)
    status = "、".join(f"{k}:{v}" for k, v in res.items())
    return f"BOOK SELECT SNS投稿（{status}。Xは毎朝のChrome投稿の1本のみ）\n---\n[Threads]\n{texts['Threads']}"
