#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
공공입찰 정보 수집·분류기

  ▶ 처음 한 번만: 아래 [인증키] 칸에 공공데이터포털 인증키를 붙여넣고 저장하세요.
  ▶ 실행: nara_app.pyw 더블클릭 (또는 run_nara.bat)
  ▶ 다른 기관 API는 프로그램의 [수집 자료 관리] → [API 추가]에서 호출 주소만 붙여넣어 등록
     (등록 내용은 apis.json, 분류는 categories.json 에 저장되어 이 파일을 바꿔도 유지됩니다)
"""

# =============================================================================
# [인증키]  ★ 권장: 이 파일 말고 같은 폴더의 api_keys.txt 에 넣으세요.
#            (그냥 메모장 파일이라 잘못 지워도 프로그램이 고장나지 않습니다)
#
#   아래 칸에 직접 넣어도 되지만, 맨 위와 맨 아래의 큰따옴표 세 개(""")를
#   실수로 지우면 프로그램이 아예 실행되지 않으니 조심하세요.
#   - 키 하나로 나라장터·LH·직접 등록한 API 전부를 검색합니다.
#   - ※ 인증키는 비밀번호와 같습니다. 이 파일이나 api_keys.txt 를
#     다른 사람에게 보내거나 깃허브 등 인터넷에 올리지 마세요.
# =============================================================================
KEYS = """
인증키 =
"""

# =============================================================================
# 아래부터는 프로그램 코드입니다 (수정하지 않아도 됩니다)
# =============================================================================
import argparse
import html
import json
import os
import re
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

import requests

APP_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = APP_DIR / "output"

NARA_BASE_URL = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService"
NARA_ROWS = 300
# 나라장터는 한 번에 7일 이상을 조회하면 "입력범위값 초과 에러(07)"를 돌려준다.
# 그래서 긴 기간은 6일씩 나눠서 조회한다.
CHUNK_DAYS = 6
NARA_JOBS = {"용역": "Servc", "물품": "Thng", "공사": "Cnstwk", "외자": "Frgcpt"}

LH_SWAGGER_URL = "https://infuser.odcloud.kr/oas/docs?namespace=15122735/v1"
LH_ODCLOUD_BASE = "https://api.odcloud.kr/api"
LH_POST_FALLBACK = ("/15122735/v1/uddi:4339af36-76c1-480d-adb5-fbae6ce3746c", "20260427")
LH_HOME = "https://www.lh.or.kr"
LH_POST_ROWS = 1000

BUILTIN_SOURCES = {"nara": "나라장터 입찰공고", "lh_post": "LH 홈페이지 게시물"}
API_FILE = APP_DIR / "apis.json"
CUSTOM_MAX_PAGES = 30

# ── 분류(카테고리) ───────────────────────────────────────────────────────
# fallback=True 인 분류는 '다른 분류에 하나도 안 걸릴 때만' 적용됩니다 (기타용)
CATEGORY_FILE = APP_DIR / "categories.json"
UNCATEGORIZED = "미분류"
PRESET_CATEGORIES = [
    {"name": "법률자문·고문", "include": ["법률자문", "법률고문", "고문변호사", "자문변호사", "법률서비스", "법률지원", "법률상담"]},
    {"name": "소송대리", "include": ["소송대리", "소송수행", "소송위임", "소송사무", "소송업무"]},
    {"name": "등기", "include": ["등기대행", "등기촉탁", "등기신청", "등기업무", "소유권이전등기", "소유권보존등기", "말소등기"],
     "exclude": ["등기우편", "우편발송"]},
    {"name": "채권추심", "include": ["채권추심", "채권회수", "구상금", "체납액징수"]},
    {"name": "기타 법무", "include": ["변호사", "법무법인", "법무사", "법률"], "fallback": True},
    {"name": "노무·인사", "include": ["노무", "노무사", "인사제도", "직무분석", "채용대행", "임금체계"]},
    {"name": "세무·회계", "include": ["세무", "세무사", "회계감사", "회계법인", "결산", "원가계산", "재무진단"]},
    {"name": "감정평가·보상", "include": ["감정평가", "손실보상", "보상업무", "지장물조사", "토지보상"]},
    {"name": "연구·컨설팅", "include": ["연구용역", "학술용역", "컨설팅", "타당성조사", "기본계획수립", "정책연구", "실태조사"]},
    {"name": "IT·소프트웨어", "include": ["소프트웨어", "정보시스템", "정보화", "시스템구축", "홈페이지", "전산", "서버", "데이터베이스", "클라우드", "앱개발", "SW"]},
    {"name": "홍보·디자인·영상", "include": ["홍보", "디자인", "영상제작", "광고", "브랜드", "콘텐츠제작", "간행물"]},
    {"name": "교육·행사", "include": ["교육운영", "위탁교육", "교육용역", "연수", "행사", "축제", "워크숍", "세미나", "박람회"]},
    {"name": "시설관리·청소·경비", "include": ["청소", "미화", "경비", "시설관리", "방역", "소독", "보안요원"]},
    {"name": "건설·설계·감리", "include": ["설계용역", "감리", "건설사업관리", "측량", "안전진단", "건설공사", "보수공사", "신축공사", "정비공사"]},
    {"name": "조경·환경", "include": ["조경", "수목", "폐기물", "환경영향평가", "수질", "대기질"]},
    {"name": "여행·운송·차량", "include": ["여행", "전세버스", "운송", "차량임차", "렌터카"]},
]


def _norm(text):
    return re.sub(r"\s+", "", str(text or "")).lower()


def load_categories():
    """categories.json 읽기 (없으면 추천 분류로 새로 만듦)"""
    try:
        cats = json.loads(CATEGORY_FILE.read_text(encoding="utf-8"))
        if isinstance(cats, list) and cats:
            return cats
    except (OSError, ValueError):
        pass
    cats = [dict(c, enabled=True, exclude=c.get("exclude", []), fallback=c.get("fallback", False))
            for c in PRESET_CATEGORIES]
    save_categories(cats)
    return cats


def save_categories(cats):
    CATEGORY_FILE.write_text(json.dumps(cats, ensure_ascii=False, indent=1), encoding="utf-8")


def classify(title, categories):
    """제목에 해당하는 분류 이름 목록 (여러 개 가능)"""
    t = _norm(title)
    hits, fallbacks = [], []
    for c in categories:
        if not c.get("enabled", True):
            continue
        if any(_norm(x) and _norm(x) in t for x in c.get("exclude", [])):
            continue
        if any(_norm(k) and _norm(k) in t for k in c.get("include", [])):
            (fallbacks if c.get("fallback") else hits).append(c["name"])
    return hits or fallbacks



# ── 공통 도구 ────────────────────────────────────────────────────────────
class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"API 오류 {code}: {msg}")
        self.code = str(code)


def normalize_key(key):
    key = (key or "").strip().strip('"').strip("'")
    return unquote(key) if "%" in key else key


def mask_key(text):
    return re.sub(r"((?:service|Service)Key=)[^&\s'\"]+", r"\1****", str(text))


KEY_NAMES = ("인증키", "NARA_KEY", "SERVICE_KEY", "KEY", "LH_KEY")
KEY_BACKUP = APP_DIR / "api_keys.txt"


def parse_key_block(text):
    """키 칸 읽기: 줄이 넘어가 있어도 이어 붙이고, 따옴표·공백은 제거"""
    keys, cur = {}, None
    pattern = r"\s*(" + "|".join(KEY_NAMES) + r")\s*[=:]\s*(.*)$"
    for line in str(text or "").splitlines():
        m = re.match(pattern, line, re.I)
        if m:
            cur = m.group(1).upper()
            keys[cur] = m.group(2)
        elif cur and line.strip() and not line.strip().startswith("#"):
            keys[cur] += line
    return {k: re.sub(r"[\s\"']", "", v) for k, v in keys.items()}


def _first_key(parsed):
    return next((parsed[n.upper()] for n in KEY_NAMES if parsed.get(n.upper())), "")


def load_key():
    """인증키 하나.
    ① 환경변수 NARA_API_KEY (깃허브 Actions 등 자동 실행용)
    ② 이 파일 맨 위 인증키 칸
    ③ 같은 폴더의 api_keys.txt (보관본)
    """
    env_key = (os.environ.get("NARA_API_KEY") or "").strip()
    if env_key:
        return normalize_key(env_key)
    key = _first_key(parse_key_block(KEYS))
    if key:
        try:   # 파일을 덮어써도 다시 넣지 않도록 보관
            backup = f"# 공공데이터포털 인증키 보관본 (외부에 공유하지 마세요)\n인증키 = {key}\n"
            if not KEY_BACKUP.exists() or _first_key(parse_key_block(_read_text(KEY_BACKUP))) != key:
                KEY_BACKUP.write_text(backup, encoding="utf-8")
        except OSError:
            pass
    elif KEY_BACKUP.exists():
        key = _first_key(parse_key_block(_read_text(KEY_BACKUP)))
    return normalize_key(key)


def _read_text(path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def load_keys():
    """이전 버전 호환용"""
    k = load_key()
    return k, k


# 숫자만 있는 날짜는 자릿수로 형식을 정한다.
# (strptime은 자릿수를 느슨하게 맞춰서, 그냥 순서대로 시도하면
#  20261101 이 %Y%m%d%H%M 으로 걸려 2026-01-01 00:01 이 되어버린다)
DIGIT_FORMATS = {6: "%Y%m", 8: "%Y%m%d", 12: "%Y%m%d%H%M", 14: "%Y%m%d%H%M%S"}
TEXT_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S",
                "%Y/%m/%d %H:%M", "%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M",
                "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d")


def parse_dt(value):
    """다양한 형식의 날짜 문자열을 datetime 으로. 못 읽으면 None"""
    s = str(value or "").strip()
    if not s:
        return None
    digits = s.isdigit()
    if digits:
        fmt = DIGIT_FORMATS.get(len(s))
        if not fmt:
            return None
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            return None
    for fmt in TEXT_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    # "20261101 1030" 처럼 섞인 형태는 숫자만 뽑아 다시 시도
    only = re.sub(r"\D", "", s)
    fmt = DIGIT_FORMATS.get(len(only))
    if fmt:
        try:
            return datetime.strptime(only, fmt)
        except ValueError:
            pass
    return None


def won(value):
    try:
        n = int(float(str(value).replace(",", "")))
        return f"{n:,}원" if n > 0 else ""
    except (ValueError, TypeError):
        return ""


def get_with_retry(url, params, timeout=30, retries=3):
    for attempt in range(retries):
        try:
            return requests.get(url, params=params, timeout=timeout)
        except requests.RequestException:
            if attempt == retries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def empty_record(source, source_name):
    return {"source": source, "source_name": source_name, "title": "",
            "org": "", "sub_org": "", "kind": "", "posted": "", "deadline": "",
            "price": "", "partner": "", "ref": "", "url": "", "raw": "",
            "job": "", "correction": False}


# ── 1) 나라장터 ──────────────────────────────────────────────────────────
def call_nara(operation, params):
    r = get_with_retry(f"{NARA_BASE_URL}/{operation}", params)
    if r.status_code in (401, 403):
        raise ApiError(r.status_code, "인증 거부. 나라장터 인증키와 활용신청 상태를 확인하세요.")
    if r.status_code >= 400:
        raise ApiError(r.status_code, "나라장터 서버 오류. 잠시 후 다시 시도하세요.")
    text = r.text.strip()
    if text.startswith("<"):
        code = re.search(r"<(?:resultCode|returnReasonCode)>(.*?)<", text)
        msg = re.search(r"<(?:resultMsg|returnAuthMsg)>(.*?)<", text)
        raise ApiError(code.group(1) if code else "?", msg.group(1) if msg else text[:200])
    data = r.json()
    # 정상 응답은 {"response": {...}} 지만, 오류는
    # {"nkoneps.com.response.ResponseError": {"header": {...}}} 로 오기도 한다.
    # 이 경우를 놓치면 오류를 '0건'으로 잘못 읽게 된다.
    envelope = data.get("response")
    if not isinstance(envelope, dict):
        envelope = next((v for v in data.values()
                         if isinstance(v, dict) and isinstance(v.get("header"), dict)), None)
        if envelope is None:
            raise ApiError("형식", f"알 수 없는 응답입니다: {str(data)[:150]}")
    header = envelope.get("header") or {}
    if header.get("resultCode") not in (None, "00"):
        raise ApiError(header.get("resultCode"), header.get("resultMsg"))
    return envelope.get("body") or {}


def fetch_nara(key, days, log, jobs=("용역",)):
    now = datetime.now()
    records = []
    for job in jobs:
        code = NARA_JOBS[job]
        ops = [f"getBidPblancListInfo{code}PPSSrch", f"getBidPblancListInfo{code}"]
        log(f"  ─ {job} 공고")
        cur, results = now - timedelta(days=days), []
        while cur < now:
            chunk_end = min(cur + timedelta(days=CHUNK_DAYS), now)
            page = 1
            while True:
                params = {"serviceKey": key, "pageNo": page, "numOfRows": NARA_ROWS,
                          "type": "json", "inqryDiv": "1",
                          "inqryBgnDt": cur.strftime("%Y%m%d%H%M"),
                          "inqryEndDt": chunk_end.strftime("%Y%m%d%H%M")}
                try:
                    body = call_nara(ops[0], params)
                except ApiError as e:
                    if e.code == "08" and len(ops) > 1:
                        ops.pop(0)
                        continue
                    raise
                items = body.get("items") or []
                if isinstance(items, dict):
                    items = items.get("item", [])
                if isinstance(items, dict):
                    items = [items]
                results.extend(items)
                total = int(body.get("totalCount") or 0)
                log(f"    {cur:%m/%d}~{chunk_end:%m/%d} {page}쪽: {len(items)}건 (전체 {total}건)")
                if not items or page * NARA_ROWS >= total:
                    break
                page += 1
                time.sleep(0.3)
            cur = chunk_end
        for it in results:
            rec = empty_record("nara", BUILTIN_SOURCES["nara"])
            ord_ = str(it.get("bidNtceOrd") or "")
            rec.update(title=it.get("bidNtceNm", ""), org=it.get("ntceInsttNm", ""),
                       sub_org=it.get("dminsttNm", ""), kind=it.get("cntrctCnclsMthdNm", ""),
                       posted=it.get("bidNtceDt", ""), deadline=it.get("bidClseDt", ""),
                       price=won(it.get("presmptPrce") or it.get("asignBdgtAmt")),
                       ref=f"{it.get('bidNtceNo', '')}-{ord_}",
                       url=it.get("bidNtceDtlUrl", ""), job=job,
                       source_name=f"{BUILTIN_SOURCES['nara']}({job})",
                       correction=ord_.isdigit() and int(ord_) > 0)
            records.append(rec)
    return records, None



# ── 2) LH 홈페이지 게시물 (odcloud) ───────────────────────────────────────
def fetch_lh_post(key, days, log):
    url, data_date = LH_ODCLOUD_BASE + LH_POST_FALLBACK[0], LH_POST_FALLBACK[1]
    try:
        spec = requests.get(LH_SWAGGER_URL, timeout=20).json()
        found = []
        for path, ops in spec.get("paths", {}).items():
            m = re.search(r"(\d{8})", (ops.get("get") or {}).get("summary", ""))
            found.append((m.group(1) if m else "", path))
        if found:
            data_date, path = max(found)
            url = LH_ODCLOUD_BASE + path
    except (requests.RequestException, ValueError, AttributeError):
        log("  최신 자료 주소 확인 실패 → 기본 주소 사용")
    rows, page = [], 1
    while True:
        r = get_with_retry(url, {"serviceKey": key, "page": page,
                                 "perPage": LH_POST_ROWS, "returnType": "JSON"})
        if r.status_code in (401, 403):
            try:
                msg = r.json().get("msg", "")
            except ValueError:
                msg = ""
            raise ApiError(r.status_code, msg or "인증 거부. LH 인증키를 확인하세요.")
        if r.status_code >= 400:
            raise ApiError(r.status_code, "LH 자료 서버 오류")
        data = r.json()
        chunk = data.get("data") or []
        rows.extend(chunk)
        total = int(data.get("matchCount") or data.get("totalCount") or 0)
        log(f"  {page}쪽: {len(chunk)}건 (전체 {total}건)")
        if not chunk or page * LH_POST_ROWS >= total:
            break
        page += 1
        time.sleep(0.3)
    records = []
    for it in rows:
        rec = empty_record("lh_post", BUILTIN_SOURCES["lh_post"])
        link = str(it.get("링크URL") or "")
        rec.update(title=it.get("제목", ""), org="한국토지주택공사",
                   sub_org=it.get("본지사", ""), kind=it.get("분류", ""),
                   posted=it.get("등록일시", ""), ref=str(it.get("게시물 번호", "")),
                   url=LH_HOME + link if link.startswith("/") else link)
        records.append(rec)
    d = parse_dt(data_date)
    note = f"LH 홈페이지 게시물은 {d:%Y.%m.%d} 기준 자료입니다." if d else None
    return records, note



# ── 3) 직접 등록한 API (호출 주소 붙여넣기 방식) ──────────────────────────
ROLE_LABELS = {
    "fixed": "그대로 사용",
    "start": "조회 시작일 (과거 N일)",
    "end": "조회 종료일 (오늘)",
    "each_day": "하루씩 반복 조회",
    "month_start": "이번 달",
    "month_end": "몇 달 뒤 달",
    "page": "페이지 번호",
    "rows": "한 페이지 건수",
}
FIELD_LABELS = {"title": "제목(필수)", "org": "기관·부서", "deadline": "입찰마감일",
                "posted": "게시·공고일", "price": "금액", "url": "원문 링크", "ref": "공고번호"}
FIELD_GUESS = {
    "title": (["bidNtceNm", "bidnmKor", "bidNm", "bidPblancNm", "pblancNm", "ntceNm", "bidAnnoNm",
               "caseNm", "cntrctNm", "ordrNm", "bsnsNm", "title", "subject", "공고명", "제목", "건명"],
              ["ntcenm", "bidnm", "pblancnm", "casenm", "title", "subject", "공고명", "제목"]),
    "org": (["ntceInsttNm", "dminsttNm", "orderInsttNm", "insttNm", "gdeptNm", "ordrDeptNm", "deptNm",
             "기관명", "발주기관", "공고기관", "담당부서"],
            ["insttnm", "deptnm", "orgnm", "agency", "기관", "부서"]),
    "deadline": (["bidClseDt", "bidClseDate", "bidEndDt", "clseDt", "closeDt", "endDt", "rcptClseDt",
                  "입찰마감일시", "마감일시", "입찰마감"],
                 ["clse", "close", "enddt", "end_date", "enddate", "마감"]),
    "posted": (["bidNtceDt", "bidNtceDate", "pblancDt", "ntceDt", "regDt", "rgstDt", "regiDt",
                "공고일자", "공고일", "등록일"],
               ["ntcedt", "pblanc", "regdt", "reg_date", "regdate", "rgst", "regidt", "공고일", "등록일", "date", "일자"]),
    "price": (["presmptPrce", "asignBdgtAmt", "bdgtAmt", "estmtPrce", "bssamt", "designPrc",
               "추정가격", "배정예산", "예산금액"],
              ["prce", "amt", "prc", "price", "금액", "가격", "예산"]),
    "url": (["bidNtceDtlUrl", "bidNtceUrl", "dtlUrl", "url", "link", "링크"], ["url", "link", "링크"]),
    "ref": (["bidNtceNo", "bidNo", "bidAnnoNo", "bidNum", "pblancNo", "ntceNo", "공고번호"],
            ["ntceno", "bidno", "annono", "bidnum", "pblancno", "번호"]),
}


def load_apis():
    try:
        apis = json.loads(API_FILE.read_text(encoding="utf-8"))
        return apis if isinstance(apis, list) else []
    except (OSError, ValueError):
        return []


def save_apis(apis):
    API_FILE.write_text(json.dumps(apis, ensure_ascii=False, indent=1), encoding="utf-8")


def new_api_id():
    return uuid.uuid4().hex[:8]


def all_sources():
    """출처 코드 → 표시 이름 (기본 + 직접 등록)"""
    out = dict(BUILTIN_SOURCES)
    for a in load_apis():
        out[f"custom:{a['id']}"] = a["name"]
    return out


def _is_end_name(name):
    n = name.lower()
    return "end" in n or "last" in n or n.startswith("to") or n.endswith("to")


def date_format_of(value):
    v = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return "%Y-%m-%d"
    return {6: "%Y%m", 8: "%Y%m%d", 12: "%Y%m%d%H%M", 14: "%Y%m%d%H%M%S"}.get(
        len(v) if v.isdigit() else 0)


def guess_role(name, value):
    n = name.lower()
    if n in ("pageno", "page", "pageindex", "curpage"):
        return "page"
    if n in ("numofrows", "rows", "perpage", "pagesize", "listsize"):
        return "rows"
    v = str(value).strip()
    fmt = date_format_of(v)
    if fmt and v[:2] in ("19", "20"):
        if fmt == "%Y%m":
            return "month_end" if _is_end_name(name) else "month_start"
        return "end" if _is_end_name(name) else "start"
    return "fixed"


def analyze_url(raw_url):
    """붙여넣은 호출 주소 → (기본주소, 인증키 파라미터 이름, [{name, value, role}])"""
    raw_url = raw_url.strip().replace("\n", "").replace(" ", "")
    parts = urlsplit(raw_url)
    if not parts.scheme or not parts.netloc:
        raise ValueError("http:// 또는 https:// 로 시작하는 전체 주소를 붙여넣어 주세요.")
    base = f"{parts.scheme}://{parts.netloc}{parts.path}"
    key_name, params = "serviceKey", []
    for name, value in parse_qsl(parts.query, keep_blank_values=True):
        if name.lower() == "servicekey":
            key_name = name
            continue
        params.append({"name": name, "value": value, "role": guess_role(name, value)})
    if not any(p["role"] == "page" for p in params):
        params.append({"name": "pageNo", "value": "1", "role": "page"})
    if not any(p["role"] == "rows" for p in params):
        params.append({"name": "numOfRows", "value": "100", "role": "rows"})
    return base, key_name, params


def _month_add(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return d.replace(year=d.year + y, month=m + 1, day=1)


def _fmt_date(d, sample, is_end):
    fmt = date_format_of(sample) or "%Y%m%d"
    if is_end and fmt in ("%Y%m%d%H%M", "%Y%m%d%H%M%S"):
        d = d.replace(hour=23, minute=59, second=59)
    elif not is_end:
        d = d.replace(hour=0, minute=0, second=0)
    return d.strftime(fmt)


def build_param_sets(api, days, now=None):
    now = now or datetime.now()
    params = api["params"]
    fixed = {p["name"]: p["value"] for p in params if p["role"] == "fixed"}
    rows = int(api.get("rows") or 100)
    for p in params:
        if p["role"] == "rows":
            fixed[p["name"]] = str(rows)
        elif p["role"] == "page":
            fixed[p["name"]] = "1"
    month_first = now.replace(day=1)
    for p in params:
        if p["role"] == "month_start":
            fixed[p["name"]] = month_first.strftime("%Y%m")
        elif p["role"] == "month_end":
            fixed[p["name"]] = _month_add(month_first, int(api.get("months_ahead") or 3)).strftime("%Y%m")

    start = now - timedelta(days=days)
    each = [p for p in params if p["role"] == "each_day"]
    if each:
        sets, d = [], start
        while d.date() <= now.date():
            s = dict(fixed)
            for p in each:
                s[p["name"]] = _fmt_date(d, p["value"], False)
            sets.append(s)
            d += timedelta(days=1)
        return sets

    range_params = [p for p in params if p["role"] in ("start", "end")]
    if not range_params:
        return [fixed]
    max_days = int(api.get("max_days") or 0)
    chunks, cur = [], start
    while cur < now:
        nxt = min(cur + timedelta(days=max_days), now) if max_days > 0 else now
        chunks.append((cur, nxt))
        cur = nxt + timedelta(seconds=1) if max_days > 0 else now
    sets = []
    for a, b in chunks:
        s = dict(fixed)
        for p in range_params:
            s[p["name"]] = _fmt_date(b if p["role"] == "end" else a, p["value"], p["role"] == "end")
        sets.append(s)
    return sets


SUCCESS_CODES = {"", "00", "0", "000", "200", "INFO-000", "INFO-200", "NORMAL_SERVICE"}


def _find_dict_list(obj):
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj):
            return obj
        for x in obj:
            found = _find_dict_list(x)
            if found:
                return found
    elif isinstance(obj, dict):
        for k in ("items", "item", "data", "list", "row", "rows", "result"):
            if k in obj:
                v = obj[k]
                if isinstance(v, dict) and all(not isinstance(x, (dict, list)) for x in v.values()):
                    return [v]
                found = _find_dict_list(v)
                if found:
                    return found
        for v in obj.values():
            found = _find_dict_list(v)
            if found:
                return found
    return None


def _find_value(obj, names):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in names and not isinstance(v, (dict, list)):
                return v
        for v in obj.values():
            r = _find_value(v, names)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_value(v, names)
            if r is not None:
                return r
    return None


def parse_any(text):
    """JSON/XML 응답 → (항목 목록, 전체 건수)"""
    text = (text or "").strip()
    if text.startswith("{") or text.startswith("["):
        data = json.loads(text)
        code = _find_value(data, {"resultcode", "returnreasoncode"})
        msg = _find_value(data, {"resultmsg", "returnauthmsg", "errmsg"})
        items = _find_dict_list(data) or []
        items = [{k: ("" if v is None else v) for k, v in it.items() if not isinstance(v, (dict, list))}
                 for it in items]
        if code is not None and str(code).strip() not in SUCCESS_CODES and not items:
            raise ApiError(code, msg or "")
        total = _find_value(data, {"totalcount", "matchcount", "total_count", "totcnt"})
        return items, int(str(total)) if str(total or "").isdigit() else len(items)
    root = ET.fromstring(text.encode("utf-8"))
    code = (root.findtext(".//returnReasonCode") or root.findtext(".//resultCode") or "").strip()
    items = [{c.tag: (c.text or "").strip() for c in el} for el in root.iter("item")]
    if not items:   # <item> 이 없으면 가장 많이 반복되는 자식 있는 태그를 목록으로 봄
        counts = {}
        for el in root.iter():
            if len(el):
                counts[el.tag] = counts.get(el.tag, 0) + 1
        repeated = [t for t, n in sorted(counts.items(), key=lambda x: -x[1]) if n > 1]
        if repeated:
            items = [{c.tag: (c.text or "").strip() for c in el} for el in root.iter(repeated[0])
                     if all(len(c) == 0 for c in el)]
    if code not in SUCCESS_CODES and not items:
        msg = root.findtext(".//returnAuthMsg") or root.findtext(".//resultMsg") or ""
        raise ApiError(code, msg)
    total = (root.findtext(".//totalCount") or "").strip()
    return items, int(total) if total.isdigit() else len(items)


def call_custom(api, key, params):
    p = dict(params)
    p[api.get("key_param") or "serviceKey"] = key
    r = get_with_retry(api["url"], p)
    if r.status_code in (401, 403):
        raise ApiError(r.status_code, "인증 거부. 인증키와 이 API의 활용신청 상태를 확인하세요.")
    if r.status_code >= 400:
        raise ApiError(r.status_code, "서버 오류 또는 잘못된 주소입니다.")
    try:
        return parse_any(r.text)
    except (ET.ParseError, ValueError):
        raise ApiError("형식", f"응답을 읽을 수 없습니다: {r.text[:150]}")


def api_key_for(api):
    return load_key()


def fetch_custom_items(api, days, log=print, max_pages=CUSTOM_MAX_PAGES):
    key = api_key_for(api)
    if not key:
        raise ApiError("키없음", "인증키가 비어 있습니다.")
    page_name = next((p["name"] for p in api["params"] if p["role"] == "page"), None)
    rows = int(api.get("rows") or 100)
    items = []
    for params in build_param_sets(api, days):
        page = 1
        while True:
            if page_name:
                params[page_name] = str(page)
            chunk, total = call_custom(api, key, params)
            items.extend(chunk)
            period = ", ".join(f"{v}" for k, v in params.items()
                               if re.fullmatch(r"\d{6}|\d{8}|\d{12}|\d{4}-\d{2}-\d{2}", str(v)))
            log(f"    {period or '조회'} {page}쪽: {len(chunk)}건 (전체 {total}건)")
            if not page_name or not chunk or len(chunk) < rows or page * rows >= total or page >= max_pages:
                break
            page += 1
            time.sleep(0.2)
    return items


def item_keys(items, limit=30):
    keys = []
    for it in items[:limit]:
        for k in it:
            if k not in keys:
                keys.append(k)
    return keys


def guess_fields(items):
    keys = item_keys(items)
    sample = {k: next((str(it.get(k)) for it in items[:30] if str(it.get(k) or "").strip()), "") for k in keys}
    lower = {k.lower(): k for k in keys}
    fields, used = {}, set()
    for field, (exact, hints) in FIELD_GUESS.items():
        found = next((lower[e.lower()] for e in exact if e.lower() in lower and lower[e.lower()] not in used), "")
        if not found and field == "url":
            found = next((k for k in keys if sample[k].startswith("http") and k not in used), "")
        if not found:
            found = next((k for h in hints for k in keys
                          if h in k.lower() and k not in used and sample[k]), "")
        if not found and field == "title":
            cands = [k for k in keys if k not in used]
            found = max(cands, key=lambda k: len(re.findall(r"[가-힣]", sample[k])), default="")
        if field in ("deadline", "posted") and found and not parse_dt(sample[found]):
            found = ""
        if field == "price" and found and not won(sample[found]):
            found = ""
        fields[field] = found
        if found:
            used.add(found)
    return fields


def custom_record(api, it):
    f = api.get("fields", {})
    get = lambda name: str(it.get(f.get(name) or "", "") or "").strip()
    rec = empty_record(f"custom:{api['id']}", api["name"])
    ref = get("ref")
    ordv = str(it.get("bidNtceOrd") or it.get("bidDegree") or it.get("bidChasu") or "")
    if ref and ordv:
        ref = f"{ref}-{ordv}"
    title = get("title")
    rec.update(title=title, org=get("org"), deadline=get("deadline"), posted=get("posted"),
               price=won(get("price")), url=get("url") if get("url").startswith("http") else "",
               ref=ref or f"{title}|{get('posted')}"[:120],
               correction=ordv.isdigit() and int(ordv) > (0 if len(ordv) >= 3 else 1),
               raw=json.dumps(it, ensure_ascii=False))
    return rec


def fetch_custom(api, days, log):
    items = fetch_custom_items(api, days, log)
    return [custom_record(api, it) for it in items if str(it.get(api["fields"].get("title", ""), "")).strip()], None


# ── 수집·저장 ────────────────────────────────────────────────────────────
CACHE_FILE = OUTPUT_DIR / "last_results.json"
POSTED_FILE = OUTPUT_DIR / "posted.json"


def record_key(rec):
    return f"{rec['source']}:{rec['ref']}"


def source_status():
    """출처 코드 → (이름, 사용 가능 여부, 사유)"""
    key = load_key()
    out = {"nara": (BUILTIN_SOURCES["nara"], bool(key), "" if key else "인증키 없음"),
           "lh_post": (BUILTIN_SOURCES["lh_post"], bool(key), "" if key else "인증키 없음")}
    for a in load_apis():
        ok = bool(key and a.get("url") and a.get("fields", {}).get("title"))
        out[f"custom:{a['id']}"] = (a["name"], ok, "" if ok else ("인증키 없음" if not key else "설정 미완료"))
    return out


def collect(days=7, sources=("nara",), log=print, nara_jobs=("용역",)):
    key = load_key()
    apis = {f"custom:{a['id']}": a for a in load_apis()}
    status = source_status()
    records, errors, notes, keys = [], [], [], set()
    for src in sources:
        if src not in status:
            continue
        name, ok, reason = status[src]
        if not ok:
            errors.append(f"{name} - 건너뜀 ({reason})")
            log(f"[{name}] 건너뜀: {reason}")
            continue
        log(f"[{name}] 조회 중...")
        try:
            if src == "nara":
                recs, note = fetch_nara(key, days, log, nara_jobs)
            elif src == "lh_post":
                recs, note = fetch_lh_post(key, days, log)
            else:
                recs, note = fetch_custom(apis[src], days, log)
            added = 0
            for r in recs:
                k = record_key(r)
                if k in keys:
                    continue
                keys.add(k)
                r["key"] = k
                records.append(r)
                added += 1
            if note:
                notes.append(note)
            log(f"  → {added}건")
        except (ApiError, requests.RequestException, ValueError, ET.ParseError) as e:
            errors.append(f"{name} - {mask_key(e)}")
            log(f"  [실패] {mask_key(e)}")
    if not records and errors:
        raise ApiError("수집실패", "\n".join(errors))
    result = {"collected_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "days": days,
              "records": records, "errors": errors, "notes": notes}
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    log(f"완료: 전체 {len(records)}건")
    return result


def load_cache():
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_posted():
    try:
        return set(json.loads(POSTED_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def save_posted(keys):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    POSTED_FILE.write_text(json.dumps(sorted(keys), ensure_ascii=False), encoding="utf-8")


def is_closed(rec, now=None):
    d = parse_dt(rec.get("deadline"))
    return bool(d and d < (now or datetime.now()))


# ── 블로그 글 만들기 ─────────────────────────────────────────────────────
def record_lines(r):
    s = r["source"]
    if s == "nara":
        rows = [("발주기관", r["org"]), ("수요기관", r["sub_org"]), ("입찰마감", r["deadline"]),
                ("추정가격", r["price"]), ("계약방법", r["kind"]), ("공고번호", r["ref"])]
    elif s == "lh_post":
        rows = [("본지사", r["sub_org"]), ("분류", r["kind"]), ("등록일", r["posted"])]
    else:
        rows = [("기관", r["org"]), ("입찰마감", r["deadline"]), ("공고일", r["posted"]),
                ("금액", r["price"]), ("공고번호", r["ref"] if "|" not in r["ref"] else "")]
    return [(k, v) for k, v in rows if v]


def source_credit(r):
    if r["source"] == "nara":
        return "조달청 나라장터"
    if r["source"] == "lh_post":
        return "한국토지주택공사"
    return r.get("source_name", "")


def default_blog_title(records):
    today = datetime.now()
    cats = []
    for r in records:
        if r.get("blog_cat") and r["blog_cat"] not in cats:
            cats.append(r["blog_cat"])
    topic = cats[0] if len(cats) == 1 else "공공입찰"
    return f"{today.month}월 {today.day}일 {topic} 정보 {len(records)}건 정리"


DEFAULT_INTRO = ("공공기관에서 올라온 입찰·발주·계약 정보를 분야별로 정리했습니다.\n"
                 "관심 있는 공고는 원문에서 자격요건과 일정을 꼭 확인하세요.")


def make_blog(records, fmt="naver", title=None, intro=None, cat_order=None):
    """records 각 항목의 blog_cat(없으면 '기타') 기준으로 묶어 글 생성"""
    title = title or default_blog_title(records)
    intro = DEFAULT_INTRO if intro is None else intro
    order = []
    for c in list(cat_order or []) + [r.get("blog_cat") or "기타" for r in records]:
        if c not in order:
            order.append(c)
    groups = [(cat, [r for r in records if (r.get("blog_cat") or "기타") == cat]) for cat in order]
    groups = [(c, g) for c, g in groups if g]
    credits = sorted({source_credit(r) for r in records})
    notes = []
    if any(r["source"] == "lh_post" for r in records):
        notes.append("LH 홈페이지 게시물은 공공데이터포털에 공개된 기준일 자료입니다.")

    L = []
    if fmt == "markdown":
        L += [f"# {title}", "", intro, ""]
        for cat, group in groups:
            L += [f"## {cat} ({len(group)}건)", ""]
            for r in group:
                tag = " [정정·재공고]" if r.get("correction") else ""
                L.append(f"### [{r['source_name']}] {r['title']}{tag}")
                L += [f"- {k}: {v}" for k, v in record_lines(r)]
                if r["url"]:
                    L.append(f"- [원문 보기]({r['url']})")
                L.append("")
        L += ["---", f"출처: {', '.join(credits)}"] + [f"※ {n}" for n in notes]
    else:   # 네이버 블로그 등 일반 텍스트
        line = "━━━━━━━━━━━━━━━━━━━━"
        L += [title, "", intro, ""]
        no = 1
        for cat, group in groups:
            L += [line, f"■ {cat} ({len(group)}건)", line, ""]
            for r in group:
                tag = " (정정·재공고)" if r.get("correction") else ""
                L.append(f"{no}. {r['title']}{tag}")
                L.append(f"   · 출처: {r['source_name']}")
                L += [f"   · {k}: {v}" for k, v in record_lines(r)]
                if r["url"]:
                    L.append(f"   · 원문: {r['url']}")
                L.append("")
                no += 1
        L += [line, f"출처: {', '.join(credits)}"] + [f"※ {n}" for n in notes]
        L.append("※ 본 글은 공개된 공공데이터를 정리한 것으로, 입찰 참가 전 반드시 원문 공고를 확인하시기 바랍니다.")
    return "\n".join(L)


# ── 자동 실행(깃허브 Actions 등)용 결과 페이지 ───────────────────────────
PAGE_CSS = """
:root { --bg:#f6f7f9; --card:#fff; --line:#e3e6ea; --text:#1b1f24; --dim:#6b7280;
        --accent:#1f6feb; --warn:#c2410c; }
* { box-sizing:border-box; }
body { margin:0; padding:0 16px 48px; background:var(--bg); color:var(--text);
       font-family:"맑은 고딕","Malgun Gothic",-apple-system,"Apple SD Gothic Neo",sans-serif;
       line-height:1.55; }
.wrap { max-width:960px; margin:0 auto; }
header { padding:28px 0 12px; }
h1 { font-size:22px; margin:0 0 6px; }
.meta { color:var(--dim); font-size:13px; }
.chips { display:flex; flex-wrap:wrap; gap:6px; margin:16px 0 8px; }
.chip { border:1px solid var(--line); background:var(--card); color:var(--text);
        border-radius:999px; padding:5px 12px; font-size:13px; cursor:pointer; }
.chip.on { background:var(--accent); border-color:var(--accent); color:#fff; }
section { margin-top:22px; }
h2 { font-size:16px; margin:0 0 10px; padding-bottom:6px; border-bottom:2px solid var(--line); }
.item { background:var(--card); border:1px solid var(--line); border-radius:10px;
        padding:12px 14px; margin-bottom:8px; }
.item .t { font-weight:600; font-size:15px; margin-bottom:6px; word-break:keep-all; }
.item .t a { color:var(--text); text-decoration:none; }
.item .t a:hover { color:var(--accent); text-decoration:underline; }
.row { color:var(--dim); font-size:13px; display:flex; flex-wrap:wrap; gap:4px 14px; }
.soon { color:var(--warn); font-weight:600; }
.src { display:inline-block; font-size:11px; color:var(--dim); border:1px solid var(--line);
       border-radius:4px; padding:1px 6px; margin-right:6px; vertical-align:2px; }
footer { margin-top:32px; padding-top:14px; border-top:1px solid var(--line);
         color:var(--dim); font-size:12px; }
@media (prefers-color-scheme:dark) {
  :root { --bg:#0d1117; --card:#161b22; --line:#30363d; --text:#e6edf3; --dim:#9198a1;
          --accent:#4493f8; --warn:#f0883e; }
}
"""

PAGE_JS = """
document.querySelectorAll('.chip').forEach(function (c) {
  c.addEventListener('click', function () {
    document.querySelectorAll('.chip').forEach(function (x) { x.classList.remove('on'); });
    c.classList.add('on');
    var k = c.dataset.cat;
    document.querySelectorAll('section').forEach(function (s) {
      s.style.display = (k === '*' || s.dataset.cat === k) ? '' : 'none';
    });
  });
});
"""


def _esc(v):
    return html.escape(str(v or ""))


def group_by_category(records, categories):
    """분류 이름 → 공고 목록 (분류 순서 유지, 미분류는 마지막)"""
    groups, order = {}, []
    for c in categories:
        if c.get("enabled", True):
            order.append(c["name"])
    order.append(UNCATEGORIZED)
    for r in records:
        for name in (classify(r["title"], categories) or [UNCATEGORIZED]):
            groups.setdefault(name, []).append(r)
    for g in groups.values():
        g.sort(key=lambda r: parse_dt(r["deadline"]) or datetime.max)
    return [(n, groups[n]) for n in order if groups.get(n)]


def write_page(records, categories, path, collected_at=None, days=None):
    """수집 결과를 볼 수 있는 HTML 한 장 (깃허브 Pages용)"""
    now = datetime.now()
    grouped = group_by_category(records, categories)
    chips = ['<button class="chip on" data-cat="*">전체 ({})</button>'.format(len(records))]
    body = []
    for name, group in grouped:
        chips.append('<button class="chip" data-cat="{0}">{1} ({2})</button>'.format(
            _esc(name), _esc(name), len(group)))
        rows = []
        for r in group:
            close = parse_dt(r["deadline"])
            left = (close - now).days if close else None
            dl = ""
            if r["deadline"]:
                shown = f"{close:%m월 %d일 %H:%M}" if close else r["deadline"]
                mark = ' class="soon"' if left is not None and left <= 3 else ""
                tail = f" · D-{left}" if left is not None and 0 <= left <= 7 else ""
                dl = f'<span{mark}>마감 {_esc(shown)}{tail}</span>'
            bits = [x for x in (dl, _esc(r["org"] or r["sub_org"]), _esc(r["price"]),
                                _esc(r["kind"])) if x]
            title = _esc(r["title"])
            if r["url"]:
                title = f'<a href="{_esc(r["url"])}" target="_blank" rel="noopener">{title}</a>'
            rows.append('<div class="item"><div class="t">'
                        f'<span class="src">{_esc(r.get("source_name", ""))}</span>{title}</div>'
                        f'<div class="row">{"".join(f"<span>{b}</span>" for b in bits)}</div></div>')
        body.append(f'<section data-cat="{_esc(name)}"><h2>{_esc(name)} ({len(group)}건)</h2>'
                    + "".join(rows) + "</section>")

    credits = sorted({source_credit(r) for r in records if source_credit(r)})
    meta = f"{collected_at or now:%Y-%m-%d %H:%M} 기준"
    if days:
        meta += f" · 최근 {days}일 수집"
    meta += f" · 전체 {len(records)}건"
    page = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>공공입찰 공고 모음</title>
<style>{PAGE_CSS}</style></head>
<body><div class="wrap">
<header><h1>공공입찰 공고 모음</h1><div class="meta">{_esc(meta)}</div></header>
<div class="chips">{"".join(chips)}</div>
{"".join(body) or "<p>수집된 공고가 없습니다.</p>"}
<footer>출처: {_esc(", ".join(credits))}<br>
입찰 참가 전 반드시 원문 공고를 확인하세요. 이 페이지는 공개된 공공데이터를 자동으로 정리한 것입니다.</footer>
</div><script>{PAGE_JS}</script></body></html>"""
    Path(path).write_text(page, encoding="utf-8")
    return len(records)


def write_summary_md(records, categories, path, collected_at=None):
    """깃허브에서 바로 읽히는 요약 (분류별 목록)"""
    now = collected_at or datetime.now()
    L = [f"# 공공입찰 공고 모음 ({now:%Y-%m-%d %H:%M} 기준)", "",
         f"전체 {len(records)}건. 입찰 참가 전 반드시 원문 공고를 확인하세요.", ""]
    for name, group in group_by_category(records, categories):
        L += [f"## {name} ({len(group)}건)", "",
              "| 공고명 | 기관 | 마감 | 금액 |", "| --- | --- | --- | --- |"]
        for r in group:
            title = r["title"].replace("|", "｜")
            if r["url"]:
                title = f"[{title}]({r['url']})"
            L.append(f"| {title} | {r['org'] or r['sub_org']} | {r['deadline'] or '-'} "
                     f"| {r['price'] or '-'} |")
        L.append("")
    credits = sorted({source_credit(r) for r in records if source_credit(r)})
    L += ["---", f"출처: {', '.join(credits)}"]
    Path(path).write_text("\n".join(L), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description="공공입찰 정보 수집 (명령줄·자동 실행용)")
    p.add_argument("--days", type=int, default=7, help="최근 며칠치")
    p.add_argument("--out", default="results", help="결과를 저장할 폴더")
    p.add_argument("--legal-only", action="store_true",
                   help="분류에 걸린 공고만 남기고 미분류는 제외")
    a = p.parse_args()
    if not load_key():
        sys.exit("[중단] 인증키가 없습니다. 환경변수 NARA_API_KEY 를 설정하거나 "
                 "nara_legal_bids.py 의 인증키 칸을 채우세요.")
    try:
        res = collect(a.days, list(all_sources()))
    except ApiError as e:
        sys.exit(f"[중단] {e}")
    for e in res["errors"]:
        print("[경고]", e)

    cats = load_categories()
    records = res["records"]
    if a.legal_only:
        records = [r for r in records if classify(r["title"], cats)]
        print(f"분류에 걸린 공고만 남김: {len(records)}건")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write_page(records, cats, out / "index.html", days=a.days)
    write_summary_md(records, cats, out / "README.md")
    (out / "data.json").write_text(
        json.dumps({"collected_at": res["collected_at"], "days": a.days,
                    "count": len(records), "records": records},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"결과 저장: {out.resolve()} (index.html, README.md, data.json)")


if __name__ == "__main__":
    main()
