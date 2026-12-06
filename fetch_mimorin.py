import json
import os
import re
import unicodedata
import urllib.request
from bs4 import BeautifulSoup

URL = "https://mimorin2014.com/?pc"
DATA_FILE = "data/mimorin_daily.json"

def normalize_title(title: str) -> str:
    # 全角英数字・記号を半角に揃えて作品名表記ゆれを防止
    t = unicodedata.normalize("NFKC", title).strip()
    t = re.sub(r"\s+", " ", t)
    return t

def fetch_and_parse():
    req = urllib.request.Request(
        URL,
        headers={"User-Agent": "Mozilla/5.0 (compatible; BoxOfficeTracker/1.0)"}
    )
    with urllib.request.urlopen(req, timeout=25) as res:
        html = res.read().decode("utf-8", errors="ignore")

    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n")

    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                db = json.load(f)
            except json.JSONDecodeError:
                db = {}
    else:
        db = {}

    # 「（独立系を含む）デイリー合算ランキング：YYYYMMDD(曜)」のみ対象（中間集計は除外）
    header_pattern = re.compile(
        r"（独立系を含む）デイリー合算ランキング：(\d{8})\(([日月火水木金土])\)"
    )
    row_pattern = re.compile(
        r"^\*?(\d+)\s+\*?([\d]+)\s+\*?([\d]+)\s+\*?([\d]+)\s+\*?([\d]+)\s+(\*{6}|\*?[\d.]+%)\s+(.+)$"
    )

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    current_date = None
    updated_dates = []

    for line in lines:
        m_head = header_pattern.search(line)
        if m_head:
            ymd = m_head.group(1)
            dow = m_head.group(2)
            current_date = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
            if current_date not in db:
                db[current_date] = {"dow": dow, "source": "確定", "items": []}
            continue

        if current_date:
            if "ランキング：" in line and "デイリー上映25分前販売数合計ランキング：" not in line:
                current_date = None
                continue

            m_row = row_pattern.match(line)
            if m_row:
                rank = int(m_row.group(1))
                if rank <= 25:
                    item = {
                        "rank": rank,
                        "sales": int(m_row.group(2)),
                        "seats": int(m_row.group(3)),
                        "shows": int(m_row.group(4)),
                        "theaters": int(m_row.group(5)),
                        "wow": None if "*" in m_row.group(6) else float(m_row.group(6).replace("%", "")),
                        "title": normalize_title(m_row.group(7)),
                    }
                    existing = [x for x in db[current_date]["items"] if x["rank"] != rank]
                    existing.append(item)
                    existing.sort(key=lambda x: x["rank"])
                    db[current_date]["items"] = existing
                    if current_date not in updated_dates:
                        updated_dates.append(current_date)

    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

    print(f"Updated dates: {updated_dates}")

if __name__ == "__main__":
    fetch_and_parse()
