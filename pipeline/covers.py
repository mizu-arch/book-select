"""書影の取得先を決める。Google Books が「白紙の画像」を返す本があるので、大きさで見分けて国会図書館に切り替える。"""
from __future__ import annotations
import urllib.request

MIN_BYTES = 3000   # これより小さい画像は、白紙や「画像なし」の表示とみなす


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BOOK SELECT)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def isbn13_to_10(isbn: str) -> str | None:
    """978で始まるISBN-13を、ISBN-10にする（Amazonの画像のURLに使う）。"""
    if len(isbn) != 13 or not isbn.isdigit() or not isbn.startswith("978"):
        return None
    core = isbn[3:12]
    total = sum((10 - i) * int(c) for i, c in enumerate(core))
    check = (11 - total % 11) % 11
    return core + ("X" if check == 10 else str(check))


def amazon_url(isbn: str) -> str:
    """Amazonの書影。ISBN-10がわからない・画像が無い本は、使えない（空）か小さな画像になる。"""
    i10 = isbn13_to_10(isbn)
    return f"https://m.media-amazon.com/images/P/{i10}.09.LZZZZZZZ.jpg" if i10 else ""


def google_url(isbn: str) -> str:
    return f"https://books.google.com/books/content?vid=ISBN{isbn}&printsec=frontcover&img=1&zoom=1"


def ndl_url(isbn: str) -> str:
    return f"https://ndlsearch.ndl.go.jp/thumbnail/{isbn}.jpg"


def resolve_cover(isbn: str, get=_get) -> str:
    """使える書影のURLを返す。どれも使えなければ空文字（サイト側が頭文字の表示にする）。"""
    for url in (amazon_url(isbn), google_url(isbn), ndl_url(isbn)):
        if not url:
            continue
        try:
            if len(get(url)) >= MIN_BYTES:
                return url
        except Exception:
            continue
    return ""
