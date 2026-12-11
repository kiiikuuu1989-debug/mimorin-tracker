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


def parse_wow(val: str):
    cleaned = re.sub(r"[^\d.]", "", val)
    if re.match(r"^\d+(\.\d+)?$", cleaned):
        return float(cleaned)
    return None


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


def fetch_and_parse():
    req = urllib.request.Request(
        URL,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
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
    section_re = re.compile(r"(デイリー合算ランキング|週間合算ランキング|前日集計)")

    tables = soup.find_all("table")
    print(f"Total tables found: {len(tables)}")

    parsed_blocks = {}

    for tbl in tables:
        prev_strings = tbl.find_all_previous(string=section_re)
        if not prev_strings:
            continue

        parent_txt = prev_strings[0].parent.get_text(" ", strip=True) if prev_strings[0].parent else ""
        nearest_heading = parent_txt if 0 < len(parent_txt) < 150 else prev_strings[0].strip()

        m_final = final_re.search(nearest_heading)
        m_mid = mid_re.search(nearest_heading)

        if m_final:
            ymd, dow = m_final.group(1), m_final.group(2)
            source_label = "確定"
        elif m_mid:
            ymd, dow = m_mid.group(2), m_mid.group(3)
            source_label = m_mid.group(1)
        else:
            continue

        date_key = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"

        if date_key not in parsed_blocks or (source_label == "確定" and parsed_blocks[date_key]["source"] != "確定"):
            parsed_blocks[date_key] = {
                "dow": dow,
                "source": source_label,
                "rank_map": {},
            }
        elif parsed_blocks[date_key]["source"] != source_label:
            continue

        for tr in tbl.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if len(cells) < 7:
                continue

            rank = clean_int(cells[0])
            if rank < 1 or rank > 25:
                continue

            title = normalize_title(cells[6])
            if not title or title == "映画（作品名）":
                continue

            parsed_blocks[date_key]["rank_map"][rank] = {
                "rank": rank,
                "sales": clean_int(cells[1]),
                "seats": clean_int(cells[2]),
                "shows": clean_int(cells[3]),
                "theaters": clean_int(cells[4]),
                "wow": parse_wow(cells[5]),
                "title": title,
            }

    updated_dates = []
    for date_key, blk in parsed_blocks.items():
        items = [blk["rank_map"][k] for k in sorted(blk["rank_map"].keys())][:25]
        print(f"Parsed {date_key} ({blk['source']}): {len(items)} items")
        if not items:
            continue

        existing = db.get(date_key)
        if existing:
            if existing.get("source") == "確定" and blk["source"] != "確定":
                continue
            if len(items) < len(existing.get("items", [])) and blk["source"] == existing.get("source"):
                continue

        db[date_key] = {
            "dow": blk["dow"],
            "source": blk["source"],
            "items": items,
        }
        updated_dates.append(f"{date_key}({blk['source']}:{len(items)}件)")

    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

    print(f"Updated dates saved: {updated_dates}")


if __name__ == "__main__":
    fetch_and_parse()
