import json
import os
import re
import unicodedata
import urllib.request
from bs4 import BeautifulSoup

URL = "https://mimorin2014.com/?pc"
DATA_FILE = "data/mimorin_daily.json"


def normalize_title(title: str) -> str:
    t = unicodedata.normalize("NFKC", title).strip()
    return re.sub(r"\s+", " ", t)


def clean_int(val: str) -> int:
    digits = re.sub(r"[^\d]", "", val)
    return int(digits) if digits else 0


def decode_html(raw_bytes: bytes, header_charset: str | None) -> str:
    for enc in [header_charset, "utf-8", "euc_jp", "cp932"]:
        if not enc:
            continue
        try:
            text = raw_bytes.decode(enc)
            if "興行収入" in text or "ランキング" in text:
                return text
        except Exception:
            continue
    return raw_bytes.decode("utf-8", errors="ignore")


def extract_rows_from_table(table) -> list[dict]:
    items = []
    for tr in table.find_all("tr"):
        cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
        if len(cells) < 7:
            continue
        rank_str = cells[0].replace("*", "").strip()
        if not rank_str.isdigit():
            continue
        rank = int(rank_str)
        if rank < 1 or rank > 25:
            continue

        wow_raw = cells[5].replace("*", "").replace("%", "").strip()
        wow_val = float(wow_raw) if re.match(r"^\d+(\.\d+)?$", wow_raw) else None

        items.append(
            {
                "rank": rank,
                "sales": clean_int(cells[1]),
                "seats": clean_int(cells[2]),
                "shows": clean_int(cells[3]),
                "theaters": clean_int(cells[4]),
                "wow": wow_val,
                "title": normalize_title(cells[6]),
            }
        )
    return items


def fetch_and_parse():
    req = urllib.request.Request(
        URL,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        raw_bytes = res.read()
        header_charset = res.headers.get_content_charset()

    html = decode_html(raw_bytes, header_charset)
    soup = BeautifulSoup(html, "html.parser")

    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                db = json.load(f)
            except json.JSONDecodeError:
                db = {}
    else:
        db = {}

    final_re = re.compile(r"（独立系を含む）デイリー合算ランキング：(\d{8})\(([日月火水木金土])\)")
    mid_re = re.compile(r"（独立系を含む）デイリー合算ランキング（(\d+時中間集計)）：(\d{8})\(([日月火水木金土])\)")
    any_heading_re = re.compile(r"(デイリー合算ランキング|週間合算ランキング|座席数・上映回数・館数前日集計)")

    # 記事見出しノードを順番に走査し、次の見出しが現れるまでのテーブルから1〜25位を集約
    candidates = soup.find_all(["h1", "h2", "h3", "h4", "div", "p", "a", "b", "strong"])
    seen_anchors = []
    for el in candidates:
        txt = el.get_text(" ", strip=True)
        if not txt or len(txt) > 120:
            continue
        if any_heading_re.search(txt):
            # 親要素との重複を避けるため、最小単位のノードを採用
            if not any(el in prev.descendants for prev in seen_anchors):
                seen_anchors.append(el)

    updated_dates = []
    for idx, anchor in enumerate(seen_anchors):
        title_txt = anchor.get_text(" ", strip=True)
        m_final = final_re.search(title_txt)
        m_mid = mid_re.search(title_txt)

        if m_final:
            ymd, dow = m_final.group(1), m_final.group(2)
            source_label = "確定"
        elif m_mid:
            ymd, dow = m_mid.group(2), m_mid.group(3)
            source_label = m_mid.group(1)
        else:
            continue

        next_anchor = seen_anchors[idx + 1] if idx + 1 < len(seen_anchors) else None

        # この見出しから次の記事見出しまでの間にあるテーブルをすべて収集
        rank_map = {}
        for tbl in anchor.find_all_next("table"):
            if next_anchor and next_anchor in tbl.find_all_previous():
                break
            rows = extract_rows_from_table(tbl)
            for r in rows:
                if r["rank"] not in rank_map:
                    rank_map[r["rank"]] = r

        items = [rank_map[k] for k in sorted(rank_map.keys())][:25]
        if not items:
            continue

        date_key = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
        existing_entry = db.get(date_key)
        if existing_entry:
            old_items = existing_entry.get("items", [])
            # 確定版がある日は中間集計で上書きしない
            if existing_entry.get("source") == "確定" and source_label != "確定":
                continue
            # 既存より作品数が少なくなる上書きは防止
            if len(items) < len(old_items) and source_label == existing_entry.get("source"):
                continue

        db[date_key] = {
            "dow": dow,
            "source": source_label,
            "items": items,
        }
        updated_dates.append(f"{date_key}({source_label}:{len(items)}件)")

    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

    print(f"Updated dates: {updated_dates}")


if __name__ == "__main__":
    fetch_and_parse()
