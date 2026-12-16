"""
마라톤 일정 수집기

데이터 출처: 마라톤 온라인(marathon.pe.kr) 일정 화면이 불러오는 roadrun.co.kr
    목록 : POST http://www.roadrun.co.kr/schedule/list.php   (syear_key=연도 → 그 해 전체 일정)
           ※ 파라미터 없이 GET 하면 '이번 달' 대회만 나옴
    상세 : http://www.roadrun.co.kr/schedule/view.php?no=XXXX  (접수기간은 여기에만 있음)

목록 한 줄 구조
    [날짜칸: (연도) 12/5 (토) (+goingon.gif = 접수중)]
    [대회명 <a view.php?no=..> + 종목 <font>하프,10km</font>]
    [장소]
    [주최 <br> ☎연락처 <br> 홈페이지 링크(home.gif) ...]

실행
    python scraper.py            → races.json 생성 (index.html 이 이 파일을 읽음)
"""

from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass, asdict, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

LIST_URL = "http://www.roadrun.co.kr/schedule/list.php"
DETAIL_URL = "http://www.roadrun.co.kr/schedule/view.php?no={no}"

HERE = Path(__file__).parent
OUT_FILE = HERE / "races.json"              # 웹페이지가 읽는 결과 파일
DETAIL_CACHE_FILE = HERE / "detail_cache.json"
DEBUG_DIR = HERE / "debug"                  # 파싱 실패 시 원본 저장

KST = timezone(timedelta(hours=9))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) personal-marathon-calendar",
    "Accept-Language": "ko-KR,ko;q=0.9",
    "Referer": "http://www.marathon.pe.kr/",
}

YEARS_AHEAD = 1             # 올해 + 내년까지 수집
DETAIL_DELAY_SEC = 0.7      # 상세 페이지 요청 간격
DETAIL_MAX_PER_RUN = 120    # 한 번 실행에 새로 읽을 상세 페이지 최대 수
DETAIL_RECHECK_DAYS = 7     # 접수기간을 못 찾은 대회는 며칠 뒤 재확인


@dataclass
class Race:
    name: str
    date: str                       # YYYY-MM-DD
    weekday: str = ""
    location: str = ""
    courses: list[str] = field(default_factory=list)
    organizer: str = ""
    phone: str = ""
    no: str | None = None
    url: str | None = None          # 상세 페이지
    homepage: str | None = None     # 대회 홈페이지 (목록의 집 아이콘 링크)
    open_now: bool = False          # 목록에 '접수중' 표시(goingon.gif)가 있는지
    reg_start: str | None = None
    reg_end: str | None = None


# ------------------------------------------------------------------ 네트워크

def _decode(resp: requests.Response) -> str:
    resp.raise_for_status()
    return resp.content.decode("cp949", errors="replace")   # 사이트는 EUC-KR


def fetch_year(year: int) -> str:
    """해당 연도 전체 일정 (사이트의 '년도' 검색과 같은 요청)."""
    form = {
        "course1_key": "", "syoil_key": "", "take_key": "", "area_key": "",
        "syear_key": str(year), "smonth_key": "", "search_f": "", "search_k": "",
        "search": "검색",
    }
    body = {k: v.encode("cp949") for k, v in form.items()}
    return _decode(requests.post(LIST_URL, data=body, headers=HEADERS, timeout=20))


def fetch_detail(no: str) -> str:
    return _decode(requests.get(DETAIL_URL.format(no=no), headers=HEADERS, timeout=15))


# ------------------------------------------------------------------ 날짜 유틸

def _mk_date(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


DATE_FULL = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
DATE_SHORT = re.compile(r"(?<![\d.\-])(\d{1,2})\s*[./월]\s*(\d{1,2})(?!\d)")
ROW_DATE = re.compile(r"(?:(20\d{2})\s+)?(\d{1,2})\s*/\s*(\d{1,2})")
WEEKDAY_RE = re.compile(r"\(([월화수목금토일])\)")
NO_RE = re.compile(r"view\.php\?no=(\d+)")


def find_dates(text: str, default_year: int) -> list[str]:
    found, spans = [], []
    for m in DATE_FULL.finditer(text):
        iso = _mk_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if iso:
            found.append((m.start(), iso)); spans.append(m.span())
    for m in DATE_SHORT.finditer(text):
        if any(s <= m.start() < e for s, e in spans):
            continue
        iso = _mk_date(default_year, int(m.group(1)), int(m.group(2)))
        if iso:
            found.append((m.start(), iso))
    return [iso for _, iso in sorted(found)]


def _fix_year(reg: str | None, race_date: str) -> str | None:
    """연도 없이 적힌 접수일이 대회일보다 늦으면 전년도로 보정."""
    if reg and reg > race_date:
        return _mk_date(int(reg[:4]) - 1, int(reg[5:7]), int(reg[8:10])) or reg
    return reg


# ------------------------------------------------------------------ 목록 파싱

def parse_list(html: str, year: int) -> list[Race]:
    soup = BeautifulSoup(html, "html.parser")
    races = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) != 4:
            continue
        date_text = tds[0].get_text(" ", strip=True)
        m = ROW_DATE.search(date_text)
        if not m or not NO_RE.search(str(tds[1])):
            continue
        y = int(m.group(1)) if m.group(1) else year      # 연도 검색 화면은 날짜칸에 연도가 있음
        race_date = _mk_date(y, int(m.group(2)), int(m.group(3)))
        if not race_date:
            continue

        link = tds[1].find("a")
        name = link.get_text(" ", strip=True) if link else ""
        if not name or "대회취소" in name:
            continue
        course_font = tds[1].find("font", attrs={"size": "2"})
        course_text = course_font.get_text(",", strip=True) if course_font else ""
        courses = [c.strip() for c in course_text.split(",") if c.strip()]

        info_lines = [s.strip() for s in tds[3].get_text("\n", strip=True).split("\n") if s.strip()]
        organizer = info_lines[0] if info_lines else ""
        phone = next((l.replace("☎", "").strip() for l in info_lines if "☎" in l), "")
        home = next((a["href"] for a in tds[3].find_all("a", href=True)
                     if a.find("img", src=re.compile("home"))), None)

        no = NO_RE.search(str(tds[1])).group(1)
        wd = WEEKDAY_RE.search(date_text)
        races.append(Race(
            name=name,
            date=race_date,
            weekday=wd.group(1) if wd else "",
            location=tds[2].get_text(" ", strip=True),
            courses=courses,
            organizer=organizer,
            phone=phone,
            no=no,
            url=DETAIL_URL.format(no=no),
            homepage=home if home and home.startswith("http") and len(home) > 12 else None,
            open_now=bool(tds[0].find("img", src=re.compile("goingon"))),
        ))
    return races


# ------------------------------------------------------------------ 상세 파싱 (접수기간)

REG_LABEL = re.compile(r"(접수\s*기간|신청\s*기간|접수\s*일정|참가\s*신청|접수)\s*[:：]?\s*(.{0,80})")


def parse_detail(html: str, race_date: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    race_year = int(race_date[:4])
    reg = []
    for cell in soup.find_all(["td", "th"]):          # 1) 표: [접수기간][값]
        if re.fullmatch(r"\s*(접수\s*기간|신청\s*기간|접수\s*일정|접수)\s*", cell.get_text(" ", strip=True)):
            nxt = cell.find_next_sibling(["td", "th"])
            if nxt and (reg := find_dates(nxt.get_text(" ", strip=True), race_year)):
                break
    if not reg:                                       # 2) 문장: 접수기간 : ~
        for m in REG_LABEL.finditer(soup.get_text(" ", strip=True)):
            if reg := find_dates(m.group(2), race_year):
                break
    start = reg[0] if reg else None
    end = reg[1] if len(reg) > 1 else None
    return {"reg_start": _fix_year(start, race_date), "reg_end": _fix_year(end, race_date)}


def enrich_with_details(races: list[Race], today: date) -> None:
    cache = json.loads(DETAIL_CACHE_FILE.read_text(encoding="utf-8")) if DETAIL_CACHE_FILE.exists() else {}
    fetched = 0
    for r in sorted((r for r in races if r.date >= today.isoformat()), key=lambda r: r.date):
        c = cache.get(r.no)
        stale = c and not c.get("reg_start") and \
            (today - date.fromisoformat(c["checked"])).days >= DETAIL_RECHECK_DAYS
        if (c is None or stale) and fetched < DETAIL_MAX_PER_RUN:
            try:
                c = parse_detail(fetch_detail(r.no), r.date)
                c["checked"] = today.isoformat()
                cache[r.no] = c
                fetched += 1
                time.sleep(DETAIL_DELAY_SEC)
            except requests.RequestException as e:
                print(f"[detail] {r.no} 실패: {e}")
        if c:
            r.reg_start, r.reg_end = c.get("reg_start"), c.get("reg_end")
    DETAIL_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[detail] 새로 읽음 {fetched}건 / 저장된 상세 {len(cache)}건")


# ------------------------------------------------------------------ 실행

def run() -> dict:
    today = datetime.now(KST).date()
    races: dict[str, Race] = {}
    for y in range(today.year, today.year + YEARS_AHEAD + 1):
        html = fetch_year(y)
        found = parse_list(html, y)
        print(f"[list] {y}년 {len(found)}건")
        if not found:
            DEBUG_DIR.mkdir(exist_ok=True)
            (DEBUG_DIR / f"list_{y}.html").write_text(html, encoding="utf-8")
        for r in found:
            races[r.no] = r
        time.sleep(1)
    if not races:
        raise SystemExit("대회를 하나도 찾지 못했습니다. debug 폴더의 원본 HTML을 확인하세요.")

    race_list = sorted(races.values(), key=lambda r: (r.date, r.name))
    enrich_with_details(race_list, today)
    data = {
        "updated": datetime.now(KST).isoformat(timespec="minutes"),
        "count": len(race_list),
        "races": [asdict(r) for r in race_list],
    }
    OUT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[done] {OUT_FILE.name} 저장 ({len(race_list)}건)")
    return data


if __name__ == "__main__":
    data = run()
    if "-v" in sys.argv:
        today = datetime.now(KST).date().isoformat()
        upcoming = [r for r in data["races"] if r["date"] >= today]
        found = sum(1 for r in upcoming if r["reg_start"] or r["reg_end"])
        print(f"\n오늘 이후 대회 {len(upcoming)}건 중 접수기간 찾음 {found}건 / 접수중 표시 {sum(r['open_now'] for r in upcoming)}건\n")
        for r in upcoming[:30]:
            print(f"{r['date']}({r['weekday']}) {r['name']} | {','.join(r['courses'])} | {r['location']} "
                  f"| 접수 {r['reg_start'] or '?'}~{r['reg_end'] or '?'}{' [접수중]' if r['open_now'] else ''}")
