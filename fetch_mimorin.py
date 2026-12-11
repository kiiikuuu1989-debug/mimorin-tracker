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


def html_to_clean_lines(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for cell in soup.find_all(["td", "th"]):
        cell.append(" ")
    for blk in soup.find_all(["tr", "p", "div", "li", "h1", "h2", "h3", "h4"]):
        blk.append("\n")

    # インラインタグ（span/font/b/a）の境界では改行を入れない
    raw_text = soup.get_text("")
    lines = []
    for line in raw_text.splitlines():
        # &nbsp;(\xa0) や全角スペースを半角スペース1つに正規化
        cleaned = re.sub(r"[\s\xa0\u3000]+", " ", line).strip()
        if cleaned:
            lines.append(cleaned)
    return lines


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
    lines = html_to_clean_lines(html)
    print(f"Clean lines extracted: {len(lines)}")

    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                db = json.load(f)
            except json.JSONDecodeError:
                db = {}
    else:
        db = {}

    header_pattern = re.compile(
        r"（独立系を含む）デイリー合算ランキング(?:（(\d+時中間集計)）)?：(\d{8})\(([日月火水木金土])\)"
    )
    row_pattern = re.compile(
        r"^\**\s*(\d{1,2})\s+\**([\d,]+)\s+\**([\d,]+)\s+\**([\d,]+)\s+\**([\d,]+)\s+(\*+|\**[\d.]+%)\s+(.+)$"
    )

    parsed_blocks = {}
    current_date = None

    for line in lines:
        m_head = header_pattern.search(line)
        if m_head:
            mid_label = m_head.group(1)
            ymd = m_head.group(2)
            dow = m_head.group(3)
            date_key = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
            source_label = mid_label if mid_label else "確定"

            if date_key not in parsed_blocks or (
                source_label == "確定" and parsed_blocks[date_key]["source"] != "確定"
            ):
                parsed_blocks[date_key] = {
                    "dow": dow,
                    "source": source_label,
                    "rank_map": {},
                }
                current_date = date_key
                print(f"Found heading: {date_key} ({source_label})")
            else:
                current_date = None
            continue

        if current_date:
            if ("ランキング：" in line or "前日集計：" in line) and "デイリー上映25分前販売数合計ランキング" not in line:
                current_date = None
                continue

            m_row = row_pattern.match(line)
            if m_row:
                rank = int(m_row.group(1))
                if 1 <= rank <= 25:
                    parsed_blocks[current_date]["rank_map"][rank] = {
                        "rank": rank,
                        "sales": clean_int(m_row.group(2)),
                        "seats": clean_int(m_row.group(3)),
                        "shows": clean_int(m_row.group(4)),
                        "theaters": clean_int(m_row.group(5)),
                        "wow": parse_wow(m_row.group(6)),
                        "title": normalize_title(m_row.group(7)),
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
