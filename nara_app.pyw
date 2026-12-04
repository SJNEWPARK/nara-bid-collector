"""
공공입찰 정보 관리 프로그램 (창 버전)
- [전체 수집] → 왼쪽 분류 선택 → 목록에서 공고 체크 → [블로그 글 만들기]
- 분류는 [분류 설정]에서 자유롭게 추가·수정
- 인증키는 nara_legal_bids.py 맨 위 "인증키 =" 뒤에 한 번만 적어둡니다.
"""
import copy
import json
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = Path.home() / ".nara_legal_bids.json"
FONT = "맑은 고딕"
MAX_ROWS = 5000

sys.path.insert(0, str(APP_DIR))


def _fatal(title, msg):
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror(title, msg)
    sys.exit(1)


try:
    import nara_legal_bids as core
except ImportError as e:
    if "requests" in str(e):
        _fatal("준비 필요", "requests 도구가 없습니다.\n\ncmd에서 한 번만 입력하세요:\npip install requests")
    _fatal("파일 없음", "nara_legal_bids.py 를 이 프로그램과 같은 폴더에 넣어주세요.\n\n" + str(e))
except SyntaxError as e:
    line = re.sub(r'(["\'])[^"\']{6,}', r"\1****", (e.text or "").strip())[:80]
    hint = ("인증키 칸의 큰따옴표 세 개(\"\"\")가 지워졌거나, 글자가 잘못 들어간 것 같습니다.\n\n"
            "가장 쉬운 해결 방법:\n"
            "  1. nara_legal_bids.py 를 새로 받은 파일로 덮어쓰세요 (인증키 칸은 비워둔 채로).\n"
            "  2. 같은 폴더의 api_keys.txt 를 메모장으로 열어\n"
            "     '인증키 =' 뒤에 인증키를 붙여넣고 저장하세요.\n"
            "  → api_keys.txt 는 그냥 메모장 파일이라 이런 오류가 생기지 않습니다.")
    if "utf-8" in str(e).lower() or "decode" in str(e).lower():
        hint = ("파일이 UTF-8이 아닌 형식으로 저장됐습니다.\n"
                "  → 메모장 [파일 → 다른 이름으로 저장]에서 인코딩을 UTF-8로 골라 같은 이름으로 저장하세요.")
    _fatal("설정 파일 오류",
           f"nara_legal_bids.py 의 {e.lineno or '?'}번째 줄 때문에 실행할 수 없습니다.\n\n"
           f"문제 줄: {line}\n\n{hint}\n\n"
           "고치기 어려우면 nara_legal_bids.py 를 새로 받아 덮어쓴 뒤 키를 다시 넣으세요.")
except Exception as e:
    _fatal("실행 오류", f"nara_legal_bids.py 를 불러오지 못했습니다.\n\n{type(e).__name__}: {e}")


def load_config():
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(data):
    try:
        CONFIG_PATH.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def short_date(value):
    d = core.parse_dt(value)
    if not d:
        return str(value or "")
    if len(re.sub(r"\D", "", str(value))) == 6:
        return d.strftime("%Y-%m")
    return d.strftime("%Y-%m-%d %H:%M") if (d.hour or d.minute) else d.strftime("%Y-%m-%d")


ALL = "전체 보기"


class App:
    DAY_OPTIONS = {"오늘 (1일)": 1, "최근 3일": 3, "최근 7일": 7,
                   "최근 14일": 14, "최근 30일": 30}

    def __init__(self, root):
        self.root = root
        self.queue = queue.Queue()
        self.running = False
        self.records = []
        self.by_key = {}
        self.checked = set()
        self.posted = core.load_posted()
        self.categories = core.load_categories()
        self.sort_col, self.sort_rev = None, False
        cfg = load_config()
        self.category = cfg.get("category", "")

        root.title("공공입찰 정보 관리")
        root.geometry("1180x740")
        root.minsize(960, 600)
        style = ttk.Style()
        style.configure("Treeview", font=(FONT, 9), rowheight=24)
        style.configure("Treeview.Heading", font=(FONT, 9, "bold"))

        # ── 상단: 수집 영역 ──
        top = ttk.Frame(root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="공공입찰 정보 관리",
                  font=(FONT, 13, "bold")).pack(side="left")
        ttk.Button(top, text="설정 파일 열기", command=self.open_settings).pack(side="right")

        bar = ttk.Frame(root, padding=(12, 0, 12, 6))
        bar.pack(fill="x")
        self.disabled_sources = set(cfg.get("disabled_sources", []))
        self.src_btn = ttk.Button(bar, command=self.open_sources)
        self.src_btn.pack(side="left", padx=(0, 10))
        ttk.Label(bar, text="나라장터 업무").pack(side="left", padx=(0, 2))
        self.job_vars = {}
        saved_jobs = cfg.get("nara_jobs", list(core.NARA_JOBS))
        for job in core.NARA_JOBS:
            jv = tk.BooleanVar(value=job in saved_jobs)
            ttk.Checkbutton(bar, text=job, variable=jv).pack(side="left")
            self.job_vars[job] = jv
        ttk.Label(bar, text="기간").pack(side="left", padx=(10, 4))
        self.days_var = tk.StringVar(value=cfg.get("days", "최근 7일"))
        ttk.Combobox(bar, textvariable=self.days_var, state="readonly",
                     values=list(self.DAY_OPTIONS), width=11).pack(side="left")
        self.run_btn = ttk.Button(bar, text="▶ 전체 수집", command=self.start)
        self.run_btn.pack(side="left", padx=10)
        self.info_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.info_var, foreground="#666").pack(side="left")

        # ── 본문: 좌(분류) / 중(목록) / 하(상세) ──
        body = ttk.PanedWindow(root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12, pady=4)

        left = ttk.Frame(body, padding=(0, 0, 8, 0))
        body.add(left, weight=0)
        ttk.Label(left, text="분류", font=(FONT, 10, "bold")).pack(anchor="w")
        self.cat_list = tk.Listbox(left, width=22, height=10, font=(FONT, 10),
                                   activestyle="none", exportselection=False)
        self.cat_list.configure(height=17)
        self.cat_list.pack(fill="x", pady=(4, 4))
        self.cat_list.bind("<<ListboxSelect>>", self.on_category)
        ttk.Button(left, text="분류 설정 (추가·수정)", command=self.open_categories).pack(fill="x", pady=(0, 10))

        ttk.Label(left, text="출처", font=(FONT, 10, "bold")).pack(anchor="w")
        self.src_filter = tk.StringVar(value="전체")
        self.src_combo = ttk.Combobox(left, textvariable=self.src_filter, state="readonly",
                                      values=["전체"], width=20)
        self.src_combo.pack(fill="x", pady=(4, 10))
        self.src_filter.trace_add("write", lambda *_: self.refresh())

        ttk.Label(left, text="검색 (제목·기관)", font=(FONT, 10, "bold")).pack(anchor="w")
        self.search_var = tk.StringVar()
        ttk.Entry(left, textvariable=self.search_var).pack(fill="x", pady=(4, 10))
        self.search_var.trace_add("write", lambda *_: self.refresh())

        self.hide_closed = tk.BooleanVar(value=True)
        self.hide_posted = tk.BooleanVar(value=False)
        ttk.Checkbutton(left, text="마감 지난 공고 숨기기", variable=self.hide_closed,
                        command=self.refresh).pack(anchor="w")
        ttk.Checkbutton(left, text="블로그에 올린 공고 숨기기", variable=self.hide_posted,
                        command=self.refresh).pack(anchor="w", pady=(2, 0))

        right = ttk.PanedWindow(body, orient="vertical")
        body.add(right, weight=1)

        list_frame = ttk.Frame(right)
        right.add(list_frame, weight=3)
        cols = ("chk", "source", "category", "title", "org", "date", "price", "posted")
        heads = {"chk": "선택", "source": "출처", "category": "분류", "title": "제목",
                 "org": "기관·부서", "date": "마감/일자", "price": "금액", "posted": "게시"}
        widths = {"chk": 44, "source": 106, "category": 110, "title": 250,
                  "org": 140, "date": 132, "price": 100, "posted": 44}
        self.tree = ttk.Treeview(list_frame, columns=cols, show="headings", selectmode="browse")
        for c in cols:
            self.tree.heading(c, text=heads[c], command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=widths[c], anchor="center" if c in ("chk", "posted") else "w",
                             stretch=(c == "title"))
        ys = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        self.tree.tag_configure("closed", foreground="#999")
        self.tree.tag_configure("checked", background="#e8f1ff")
        self.tree.bind("<Button-1>", self.on_click)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self.on_double)
        self.tree.bind("<space>", lambda e: self.toggle(self.tree.focus()))

        detail_frame = ttk.Frame(right, padding=(0, 6, 0, 0))
        right.add(detail_frame, weight=1)
        self.detail = tk.Text(detail_frame, height=7, wrap="word", font=(FONT, 9),
                              state="disabled", background="#fafafa")
        self.detail.pack(fill="both", expand=True)

        # ── 하단 버튼 ──
        bottom = ttk.Frame(root, padding=(12, 4, 12, 10))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="보이는 항목 모두 선택", command=self.check_visible).pack(side="left")
        ttk.Button(bottom, text="선택 해제", command=self.clear_checks).pack(side="left", padx=6)
        ttk.Button(bottom, text="원문 열기", command=self.open_url).pack(side="left", padx=(0, 6))
        self.status_var = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.status_var, foreground="#555").pack(side="left", padx=10)
        self.blog_btn = ttk.Button(bottom, text="선택한 공고로 블로그 글 만들기 (0건)",
                                   command=self.open_blog)
        self.blog_btn.pack(side="right")

        self.load_cached()
        self.root.after(100, self.poll_queue)
        self.update_src_button()
        if not core.load_key():
            self.root.after(500, self.no_key_guide)

    # ── 데이터 표시 ─────────────────────────────────────────
    def set_records(self, data):
        self.records = data.get("records", []) if data else []
        self.by_key = {r["key"]: r for r in self.records}
        self.apply_categories()
        names = []
        for r in self.records:
            b = self.source_base(r)
            if b not in names:
                names.append(b)
        self.src_combo.configure(values=["전체"] + names)
        self.checked &= set(self.by_key)
        if data:
            self.info_var.set(f"마지막 수집: {data.get('collected_at', '-')} "
                              f"(최근 {data.get('days', '-')}일) · 총 {len(self.records)}건")
        self.refresh()

    def enabled_names(self):
        return [c["name"] for c in self.categories if c.get("enabled", True)]

    def apply_categories(self):
        for r in self.records:
            r["cats"] = core.classify(r["title"], self.categories)

    @staticmethod
    def source_base(r):
        if r["source"] == "nara":
            return "나라장터"
        if r["source"] == "lh_post":
            return "LH 게시물"
        return r.get("source_name", "")

    def source_label(self, r):
        return self.source_base(r) + (f"({r['job']})" if r.get("job") else "")

    def load_cached(self):
        data = core.load_cache()
        if data:
            self.set_records(data)
        else:
            self.info_var.set("아직 수집한 자료가 없습니다. [▶ 전체 수집]을 눌러주세요.")
            self.refresh()

    def base_filtered(self):
        now = datetime.now()
        src_name = self.src_filter.get()
        q = self.search_var.get().strip().lower()
        out = []
        for r in self.records:
            if src_name != "전체" and self.source_base(r) != src_name:
                continue
            if self.hide_closed.get() and core.is_closed(r, now):
                continue
            if self.hide_posted.get() and r["key"] in self.posted:
                continue
            if q and q not in (r["title"] + " " + r["org"] + " " + r["sub_org"]).lower():
                continue
            out.append(r)
        return out

    def refresh(self):
        recs = self.base_filtered()
        names = self.enabled_names()
        counts = {n: 0 for n in names}
        uncategorized = 0
        for r in recs:
            if not r.get("cats"):
                uncategorized += 1
            for c in r.get("cats", []):
                if c in counts:
                    counts[c] += 1
        items = [(n, counts[n]) for n in names] + [(core.UNCATEGORIZED, uncategorized), (ALL, len(recs))]
        self.cat_names = [n for n, _ in items]
        if self.category not in self.cat_names:
            self.category = self.cat_names[0]
        self.cat_list.delete(0, "end")
        for name, n in items:
            self.cat_list.insert("end", f"{name} ({n})")
        self.cat_list.selection_set(self.cat_names.index(self.category))

        if self.category == core.UNCATEGORIZED:
            recs = [r for r in recs if not r.get("cats")]
        elif self.category != ALL:
            recs = [r for r in recs if self.category in r.get("cats", [])]

        order = {n: i for i, n in enumerate(names)}
        cat_rank = lambda r: min([order.get(c, 999) for c in r.get("cats", [])] or [999])
        if self.sort_col:
            keyf = {"source": lambda r: r.get("source_name", ""), "category": cat_rank,
                    "title": lambda r: r["title"], "org": lambda r: r["org"] or r["sub_org"],
                    "date": lambda r: core.parse_dt(r["deadline"] or r["posted"]) or datetime.min,
                    "price": lambda r: int(re.sub(r"\D", "", r["price"]) or 0),
                    "posted": lambda r: r["key"] in self.posted,
                    "chk": lambda r: r["key"] in self.checked}[self.sort_col]
            recs.sort(key=keyf, reverse=self.sort_rev)
        else:
            recs.sort(key=lambda r: (cat_rank(r), r["source"] != "nara",
                                     core.parse_dt(r["deadline"]) or datetime.max))

        now = datetime.now()
        self.tree.delete(*self.tree.get_children())
        for r in recs[:MAX_ROWS]:
            tags = []
            if core.is_closed(r, now):
                tags.append("closed")
            if r["key"] in self.checked:
                tags.append("checked")
            self.tree.insert("", "end", iid=r["key"], tags=tags, values=(
                "■" if r["key"] in self.checked else "□",
                self.source_label(r), ", ".join(r.get("cats", [])) or core.UNCATEGORIZED, r["title"],
                r["org"] or r["sub_org"], short_date(r["deadline"] or r["posted"]), r["price"],
                "완료" if r["key"] in self.posted else ""))
        more = f" (앞 {MAX_ROWS}건만 표시, 검색으로 좁혀보세요)" if len(recs) > MAX_ROWS else ""
        self.status_var.set(f"목록 {len(recs)}건{more}")
        self.update_blog_button()

    def update_row(self, key):
        if not self.tree.exists(key):
            return
        vals = list(self.tree.item(key, "values"))
        vals[0] = "■" if key in self.checked else "□"
        vals[7] = "완료" if key in self.posted else ""
        tags = [t for t in self.tree.item(key, "tags") if t != "checked"]
        if key in self.checked:
            tags.append("checked")
        self.tree.item(key, values=vals, tags=tags)

    def update_blog_button(self):
        self.blog_btn.configure(text=f"선택한 공고로 블로그 글 만들기 ({len(self.checked)}건)")

    # ── 이벤트 ──────────────────────────────────────────────
    def on_category(self, _=None):
        sel = self.cat_list.curselection()
        if sel:
            self.category = self.cat_names[sel[0]]
            cfg = load_config()
            cfg["category"] = self.category
            save_config(cfg)
            self.refresh()

    def sort_by(self, col):
        self.sort_rev = not self.sort_rev if self.sort_col == col else False
        self.sort_col = col
        self.refresh()

    def toggle(self, key):
        if not key:
            return
        self.checked.symmetric_difference_update({key})
        self.update_row(key)
        self.update_blog_button()

    def on_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell" and \
                self.tree.identify_column(event.x) == "#1":
            self.toggle(self.tree.identify_row(event.y))
            return "break"

    def on_select(self, _=None):
        key = self.tree.focus()
        r = self.by_key.get(key)
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if r:
            lines = [f"[{r.get('source_name', '')}] {r['title']}",
                     "분류: " + (", ".join(r.get("cats", [])) or core.UNCATEGORIZED), ""]
            lines += [f"{k}: {v}" for k, v in core.record_lines(r)]
            if r["url"]:
                lines.append(f"원문: {r['url']}  (더블클릭하면 열림)")
            if r.get("raw"):
                try:
                    raw = json.loads(r["raw"])
                    lines += ["", "원본 항목: " + ", ".join(f"{k}={v}" for k, v in raw.items() if v)]
                except ValueError:
                    pass
            self.detail.insert("1.0", "\n".join(lines))
        self.detail.configure(state="disabled")

    def on_double(self, event):
        if self.tree.identify_column(event.x) != "#1":
            self.open_url()

    def open_url(self):
        r = self.by_key.get(self.tree.focus())
        if r and r["url"]:
            webbrowser.open(r["url"])
        elif r:
            messagebox.showinfo("원문 링크 없음", "이 자료는 원문 링크가 제공되지 않습니다.")

    def check_visible(self):
        self.checked.update(self.tree.get_children())
        self.refresh()

    def clear_checks(self):
        self.checked.clear()
        self.refresh()

    # ── 수집 ────────────────────────────────────────────────
    def start(self):
        if self.running:
            return
        status = core.source_status()
        if not core.load_key():
            self.no_key_guide()
            return
        sources = [c for c in status if c not in self.disabled_sources]
        if not sources:
            messagebox.showwarning("자료 선택", "[수집 자료 관리]에서 [모두 켜기]를 눌러주세요.")
            return
        jobs = [j for j, v in self.job_vars.items() if v.get()]
        if "nara" in sources and not jobs:
            messagebox.showwarning("업무 선택", "나라장터 업무구분(용역·물품·공사·외자)을 하나 이상 체크하세요.")
            return
        cfg = load_config()
        cfg.update(disabled_sources=sorted(self.disabled_sources), days=self.days_var.get(), nara_jobs=jobs, category=self.category)
        save_config(cfg)
        self.running = True
        self.run_btn.configure(state="disabled")
        self.progress = tk.Toplevel(self.root)
        self.progress.title("수집 중")
        self.progress.geometry("520x300")
        self.progress.transient(self.root)
        self.plog = tk.Text(self.progress, font=(FONT, 9), wrap="word")
        self.plog.pack(fill="both", expand=True, padx=8, pady=8)
        days = self.DAY_OPTIONS.get(self.days_var.get(), 7)
        threading.Thread(target=self.worker, args=(days, sources, jobs), daemon=True).start()

    def worker(self, days, sources, jobs):
        try:
            self.queue.put(("done", core.collect(days, sources, log=lambda m: self.queue.put(("log", m)),
                                                 nara_jobs=jobs)))
        except core.ApiError as e:
            self.queue.put(("error", str(e)))
        except Exception as e:
            msg = re.sub(r"((?:service|Service)Key=)[^&\s']+", r"\1****", str(e))
            self.queue.put(("error", f"{type(e).__name__}: {msg}\n\n인터넷 연결이나 회사 보안 프로그램을 확인하세요."))

    def poll_queue(self):
        try:
            while True:
                kind, value = self.queue.get_nowait()
                if kind == "log" and getattr(self, "plog", None):
                    self.plog.insert("end", value + "\n")
                    self.plog.see("end")
                elif kind == "done":
                    self.finish_collect()
                    self.set_records(value)
                    msg = f"수집을 마쳤습니다. 총 {len(value['records'])}건"
                    if value["errors"]:
                        msg += "\n\n가져오지 못한 자료:\n" + "\n".join(value["errors"])
                    for n in value["notes"]:
                        msg += f"\n\n※ {n}"
                    messagebox.showinfo("수집 완료", msg)
                elif kind == "error":
                    self.finish_collect()
                    messagebox.showerror("수집 실패", value)
        except queue.Empty:
            pass
        self.root.after(100, self.poll_queue)

    def finish_collect(self):
        self.running = False
        self.run_btn.configure(state="normal")
        if getattr(self, "progress", None):
            self.progress.destroy()
            self.progress = self.plog = None

    # ── 블로그 글 ───────────────────────────────────────────
    def open_blog(self):
        chosen = [self.by_key[k] for k in self.checked if k in self.by_key]
        if not chosen:
            messagebox.showinfo("선택 필요", "목록의 '선택' 칸(□)을 눌러 블로그에 올릴 공고를 체크하세요.")
            return
        names = self.enabled_names()
        for r in chosen:
            cats = r.get("cats", [])
            if self.category in cats:
                r["blog_cat"] = self.category
            else:
                r["blog_cat"] = next((n for n in names if n in cats), "기타")
        order = names + ["기타"]
        chosen.sort(key=lambda r: (order.index(r["blog_cat"]) if r["blog_cat"] in order else 999,
                                   core.parse_dt(r["deadline"]) or datetime.max))
        BlogWindow(self, chosen, order)

    def update_src_button(self):
        status = core.source_status()
        n = sum(1 for c in status if c not in self.disabled_sources)
        label = f"전체 {n}개 자료 검색" if n == len(status) else f"{n}개 / 전체 {len(status)}개 자료 검색"
        self.src_btn.configure(text=f"수집 자료 관리 ({label})")

    def open_sources(self):
        SourceDialog(self)

    def open_categories(self):
        CategoryDialog(self)

    def reload_categories(self, cats):
        self.categories = cats
        core.save_categories(cats)
        self.apply_categories()
        self.refresh()

    def mark_posted(self, keys):
        self.posted.update(keys)
        core.save_posted(self.posted)
        for k in keys:
            self.update_row(k)

    # ── 기타 ────────────────────────────────────────────────
    def no_key_guide(self):
        if messagebox.askyesno("인증키 설정 필요",
                               "nara_legal_bids.py 맨 위의 \"인증키 =\" 뒤에\n"
                               "인증키를 붙여넣고(따옴표 필요 없음) 저장한 뒤 프로그램을 다시 여세요.\n\n"
                               "지금 파일을 메모장으로 열까요?"):
            self.open_settings()

    def open_settings(self):
        """설정 파일(nara_legal_bids.py)을 기본 편집기로 연다"""
        path = str(APP_DIR / "nara_legal_bids.py")
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["notepad.exe", path])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-t", path])
            else:
                subprocess.Popen(["xdg-open", path])
            return
        except OSError:
            pass
        try:                      # 편집기를 못 열면 폴더라도 열어준다
            if hasattr(os, "startfile"):
                os.startfile(APP_DIR)
                return
        except OSError:
            pass
        messagebox.showinfo("설정 파일 위치",
                            f"아래 파일을 메모장 등으로 직접 열어 주세요.\n\n{path}")


class BlogWindow:
    def __init__(self, app, records, cat_order=None):
        self.app, self.records, self.cat_order = app, records, cat_order
        w = self.win = tk.Toplevel(app.root)
        w.title(f"블로그 글 만들기 ({len(records)}건)")
        w.geometry("820x700")
        w.transient(app.root)

        opt = ttk.Frame(w, padding=10)
        opt.pack(fill="x")
        ttk.Label(opt, text="글 형식").grid(row=0, column=0, sticky="w")
        self.fmt = tk.StringVar(value="naver")
        fr = ttk.Frame(opt)
        fr.grid(row=0, column=1, sticky="w", padx=8)
        ttk.Radiobutton(fr, text="네이버 블로그용 (일반 텍스트)", value="naver",
                        variable=self.fmt, command=self.generate).pack(side="left")
        ttk.Radiobutton(fr, text="마크다운 (티스토리·워드프레스)", value="markdown",
                        variable=self.fmt, command=self.generate).pack(side="left", padx=10)
        ttk.Label(opt, text="제목").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.title = tk.StringVar(value=core.default_blog_title(records))
        ttk.Entry(opt, textvariable=self.title).grid(row=1, column=1, sticky="ew", padx=8, pady=(8, 0))
        ttk.Label(opt, text="인사말").grid(row=2, column=0, sticky="nw", pady=(8, 0))
        self.intro = tk.Text(opt, height=3, font=(FONT, 9), wrap="word")
        self.intro.insert("1.0", core.DEFAULT_INTRO)
        self.intro.grid(row=2, column=1, sticky="ew", padx=8, pady=(8, 0))
        ttk.Button(opt, text="제목·인사말 반영", command=self.generate).grid(
            row=3, column=1, sticky="w", padx=8, pady=(6, 0))
        opt.columnconfigure(1, weight=1)

        ttk.Label(w, text="아래 내용은 자유롭게 고쳐 쓸 수 있습니다.", foreground="#666",
                  padding=(10, 0)).pack(anchor="w")
        tf = ttk.Frame(w, padding=(10, 4))
        tf.pack(fill="both", expand=True)
        self.text = tk.Text(tf, font=(FONT, 10), wrap="word", undo=True)
        ys = ttk.Scrollbar(tf, command=self.text.yview)
        self.text.configure(yscrollcommand=ys.set)
        self.text.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")

        btns = ttk.Frame(w, padding=10)
        btns.pack(fill="x")
        ttk.Button(btns, text="전체 복사", command=self.copy).pack(side="left")
        ttk.Button(btns, text="파일로 저장", command=self.save).pack(side="left", padx=6)
        ttk.Button(btns, text="게시 완료로 표시", command=self.mark).pack(side="right")
        self.msg = tk.StringVar()
        ttk.Label(btns, textvariable=self.msg, foreground="#2a7").pack(side="left", padx=10)
        self.generate()

    def generate(self):
        body = core.make_blog(self.records, self.fmt.get(), self.title.get().strip() or None,
                              self.intro.get("1.0", "end").strip(), self.cat_order)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", body)
        self.msg.set("")

    def copy(self):
        self.win.clipboard_clear()
        self.win.clipboard_append(self.text.get("1.0", "end").rstrip())
        self.msg.set("복사했습니다. 블로그 글쓰기 화면에 붙여넣으세요.")

    def save(self):
        ext = ".md" if self.fmt.get() == "markdown" else ".txt"
        out = APP_DIR / "output"
        out.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(
            parent=self.win, initialdir=out, defaultextension=ext,
            initialfile=f"blog_{datetime.now():%Y%m%d_%H%M}{ext}",
            filetypes=[("텍스트", "*.txt"), ("마크다운", "*.md")])
        if path:
            Path(path).write_text(self.text.get("1.0", "end").rstrip(), encoding="utf-8")
            self.msg.set(f"저장했습니다: {Path(path).name}")

    def mark(self):
        keys = [r["key"] for r in self.records]
        self.app.mark_posted(keys)
        self.msg.set(f"{len(keys)}건을 '게시 완료'로 표시했습니다.")
        if messagebox.askyesno("선택 해제", "블로그에 올린 공고의 선택을 해제할까요?", parent=self.win):
            self.app.checked.difference_update(keys)
            self.app.refresh()


class SourceDialog:
    def __init__(self, app):
        self.app = app
        w = self.win = tk.Toplevel(app.root)
        w.title("수집 자료 관리")
        w.geometry("720x480")
        w.transient(app.root)
        w.grab_set()
        ttk.Label(w, text="등록된 자료는 모두 한 번에 검색됩니다. 빼고 싶은 자료만 '수집' 칸을 눌러 끄세요.",
                  padding=(12, 10, 12, 4)).pack(anchor="w")
        fr = ttk.Frame(w, padding=(12, 0))
        fr.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(fr, columns=("on", "name", "kind", "state"), show="headings")
        for c, t, wd in (("on", "수집", 50), ("name", "자료 이름", 320), ("kind", "종류", 90), ("state", "상태", 180)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=wd, anchor="center" if c in ("on", "kind") else "w", stretch=(c == "name"))
        ys = ttk.Scrollbar(fr, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self.on_click)
        self.tree.bind("<Double-1>", lambda e: self.edit())
        b = ttk.Frame(w, padding=12)
        b.pack(fill="x")
        ttk.Button(b, text="+ API 추가", command=self.add).pack(side="left")
        ttk.Button(b, text="수정", command=self.edit).pack(side="left", padx=6)
        ttk.Button(b, text="삭제", command=self.delete).pack(side="left")
        ttk.Button(b, text="모두 켜기", command=lambda: self.set_all(True)).pack(side="left", padx=(20, 4))
        ttk.Button(b, text="모두 끄기", command=lambda: self.set_all(False)).pack(side="left")
        ttk.Button(b, text="닫기", command=self.close).pack(side="right")
        self.fill()

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        for code, (name, ok, reason) in core.source_status().items():
            on = code not in self.app.disabled_sources
            kind = "기본" if code in core.BUILTIN_SOURCES else "직접 등록"
            self.tree.insert("", "end", iid=code, values=("■" if on else "□", name, kind,
                                                          "사용 가능" if ok else reason))

    def on_click(self, e):
        if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_column(e.x) == "#1":
            code = self.tree.identify_row(e.y)
            if code:
                off = self.app.disabled_sources
                off.discard(code) if code in off else off.add(code)
                self.fill()
                self.tree.selection_set(code)
            return "break"

    def set_all(self, on):
        self.app.disabled_sources.clear()
        if not on:
            self.app.disabled_sources.update(core.source_status())
        self.fill()

    def current_api(self):
        code = self.tree.focus()
        if not code.startswith("custom:"):
            messagebox.showinfo("안내", "직접 등록한 API만 수정·삭제할 수 있습니다.", parent=self.win)
            return None
        return next((a for a in core.load_apis() if f"custom:{a['id']}" == code), None)

    def add(self):
        ApiWizard(self, None)

    def edit(self):
        api = self.current_api()
        if api:
            ApiWizard(self, api)

    def delete(self):
        api = self.current_api()
        if api and messagebox.askyesno("삭제", f"'{api['name']}'을(를) 삭제할까요?", parent=self.win):
            core.save_apis([a for a in core.load_apis() if a["id"] != api["id"]])
            code = f"custom:{api['id']}"
            self.app.disabled_sources.discard(code)
            self.fill()

    def saved(self, api, is_new):
        self.app.disabled_sources.discard(f"custom:{api['id']}")   # 새로 등록하면 자동으로 검색에 포함
        self.fill()

    def close(self):
        cfg = load_config()
        cfg["disabled_sources"] = sorted(self.app.disabled_sources)
        save_config(cfg)
        self.app.update_src_button()
        self.win.destroy()


class ApiWizard:
    NONE = "(없음)"

    def __init__(self, parent, api):
        self.parent, self.is_new = parent, api is None
        self.api = copy.deepcopy(api) if api else {"id": core.new_api_id(), "name": "", "url": "",
                                                   "key_param": "serviceKey", "params": [], "rows": 100,
                                                   "max_days": 7, "months_ahead": 3,
                                                   "fields": {}}
        self.items = []
        w = self.win = tk.Toplevel(parent.win)
        w.title("API 추가" if self.is_new else "API 수정")
        w.geometry("940x760")
        w.transient(parent.win)
        w.grab_set()
        m = ttk.Frame(w, padding=12)
        m.pack(fill="both", expand=True)
        m.columnconfigure(1, weight=1)

        ttk.Label(m, text="① 이름").grid(row=0, column=0, sticky="w")
        top = ttk.Frame(m)
        top.grid(row=0, column=1, sticky="ew")
        self.name = tk.StringVar(value=self.api["name"])
        ttk.Entry(top, textvariable=self.name, width=40).pack(side="left")
        ttk.Label(top, text="   인증키는 설정 파일의 키를 자동으로 사용합니다", foreground="#777").pack(side="left")

        ttk.Label(m, text="② 호출 주소").grid(row=1, column=0, sticky="nw", pady=(10, 0))
        uf = ttk.Frame(m)
        uf.grid(row=1, column=1, sticky="ew", pady=(10, 0))
        self.url = tk.Text(uf, height=3, font=(FONT, 9), wrap="char")
        self.url.pack(side="left", fill="x", expand=True)
        if self.api["url"]:
            q = "&".join(f"{p['name']}={p['value']}" for p in self.api["params"])
            self.url.insert("1.0", f"{self.api['url']}?{q}")
        ttk.Button(uf, text="주소 분석", command=self.analyze).pack(side="left", padx=6)
        ttk.Label(m, text="공공데이터포털 API 페이지의 Request URL(또는 요청주소+예시값)을 통째로 붙여넣으세요. 인증키 부분은 XXXX여도 됩니다.",
                  foreground="#777").grid(row=2, column=1, sticky="w")

        ttk.Label(m, text="③ 조회 조건").grid(row=3, column=0, sticky="nw", pady=(10, 0))
        pf = ttk.Frame(m)
        pf.grid(row=3, column=1, sticky="ew", pady=(10, 0))
        self.ptree = ttk.Treeview(pf, columns=("name", "value", "role"), show="headings", height=6)
        for c, t, wd in (("name", "항목", 180), ("value", "예시 값", 200), ("role", "용도", 220)):
            self.ptree.heading(c, text=t)
            self.ptree.column(c, width=wd)
        self.ptree.pack(side="left", fill="x", expand=True)
        self.ptree.bind("<<TreeviewSelect>>", self.on_param)
        ed = ttk.Frame(pf, padding=(8, 0))
        ed.pack(side="left", fill="y")
        ttk.Label(ed, text="선택한 항목 용도").pack(anchor="w")
        self.role = tk.StringVar()
        ttk.Combobox(ed, textvariable=self.role, state="readonly", width=22,
                     values=list(core.ROLE_LABELS.values())).pack(anchor="w")
        ttk.Label(ed, text="값 (그대로 사용일 때)").pack(anchor="w", pady=(6, 0))
        self.pval = tk.StringVar()
        ttk.Entry(ed, textvariable=self.pval, width=24).pack(anchor="w")
        ttk.Button(ed, text="적용", command=self.apply_param).pack(anchor="w", pady=6)

        of = ttk.Frame(m)
        of.grid(row=4, column=1, sticky="w", pady=(6, 0))
        self.rows = tk.StringVar(value=str(self.api.get("rows", 100)))
        self.max_days = tk.StringVar(value=str(self.api.get("max_days", 7)))
        self.months = tk.StringVar(value=str(self.api.get("months_ahead", 3)))
        for label, var in (("한 페이지 건수", self.rows), ("한 번에 조회할 최대 일수(0=제한없음)", self.max_days),
                           ("'몇 달 뒤' 개월 수", self.months)):
            ttk.Label(of, text=label).pack(side="left")
            ttk.Entry(of, textvariable=var, width=5).pack(side="left", padx=(2, 14))

        ttk.Label(m, text="④ 호출 테스트").grid(row=5, column=0, sticky="nw", pady=(12, 0))
        tf = ttk.Frame(m)
        tf.grid(row=5, column=1, sticky="nsew", pady=(12, 0))
        m.rowconfigure(5, weight=1)
        tb = ttk.Frame(tf)
        tb.pack(fill="x")
        ttk.Button(tb, text="최근 7일로 호출 테스트", command=self.test).pack(side="left")
        self.test_msg = tk.StringVar()
        ttk.Label(tb, textvariable=self.test_msg, foreground="#2a7").pack(side="left", padx=8)
        self.stree = ttk.Treeview(tf, columns=("k", "v1", "v2"), show="headings", height=7)
        for c, t, wd in (("k", "받은 항목 이름", 180), ("v1", "첫 번째 값", 330), ("v2", "두 번째 값", 330)):
            self.stree.heading(c, text=t)
            self.stree.column(c, width=wd)
        self.stree.pack(fill="both", expand=True, pady=4)

        ttk.Label(m, text="⑤ 항목 연결").grid(row=6, column=0, sticky="nw", pady=(8, 0))
        ff = ttk.Frame(m)
        ff.grid(row=6, column=1, sticky="w", pady=(8, 0))
        self.field_vars, self.field_boxes = {}, {}
        for i, (f, label) in enumerate(core.FIELD_LABELS.items()):
            ttk.Label(ff, text=label).grid(row=i // 3, column=(i % 3) * 2, sticky="e", padx=(8, 2), pady=2)
            v = tk.StringVar(value=self.api["fields"].get(f) or self.NONE)
            cb = ttk.Combobox(ff, textvariable=v, state="readonly", width=18, values=[self.NONE])
            cb.grid(row=i // 3, column=(i % 3) * 2 + 1, sticky="w", pady=2)
            self.field_vars[f], self.field_boxes[f] = v, cb

        bb = ttk.Frame(w, padding=12)
        bb.pack(fill="x")
        ttk.Button(bb, text="취소", command=w.destroy).pack(side="right")
        ttk.Button(bb, text="저장", command=self.save).pack(side="right", padx=6)

        if self.api["params"]:
            self.fill_params()
            keys = [k for k in self.api["fields"].values() if k]
            for cb in self.field_boxes.values():
                cb.configure(values=[self.NONE] + keys)

    # ── ②③ 주소 분석 ──
    def analyze(self):
        try:
            base, key_param, params = core.analyze_url(self.url.get("1.0", "end"))
        except ValueError as e:
            messagebox.showwarning("주소 확인", str(e), parent=self.win)
            return
        self.api.update(url=base, key_param=key_param, params=params)
        if not self.name.get().strip():
            self.name.set(base.rstrip("/").rsplit("/", 1)[-1])
        self.fill_params()
        self.test_msg.set("주소를 분석했습니다. 날짜 항목의 용도를 확인한 뒤 호출 테스트를 눌러주세요.")

    def fill_params(self):
        self.ptree.delete(*self.ptree.get_children())
        for i, p in enumerate(self.api["params"]):
            self.ptree.insert("", "end", iid=str(i), values=(p["name"], p["value"], core.ROLE_LABELS[p["role"]]))

    def on_param(self, _=None):
        sel = self.ptree.selection()
        if sel:
            p = self.api["params"][int(sel[0])]
            self.role.set(core.ROLE_LABELS[p["role"]])
            self.pval.set(p["value"])

    def apply_param(self):
        sel = self.ptree.selection()
        if not sel:
            return
        p = self.api["params"][int(sel[0])]
        p["role"] = next(k for k, v in core.ROLE_LABELS.items() if v == self.role.get())
        p["value"] = self.pval.get()
        self.fill_params()
        self.ptree.selection_set(sel[0])

    def sync_options(self):
        def num(var, default):
            try:
                return max(0, int(var.get()))
            except ValueError:
                return default
        self.api.update(name=self.name.get().strip(), rows=num(self.rows, 100) or 100,
                        max_days=num(self.max_days, 7), months_ahead=num(self.months, 3))

    # ── ④ 테스트 ──
    def test(self):
        if not self.api["url"]:
            self.analyze()
            if not self.api["url"]:
                return
        self.sync_options()
        self.win.config(cursor="watch")
        self.win.update()
        try:
            self.items = core.fetch_custom_items(self.api, 7, log=lambda m: None, max_pages=1)
        except (core.ApiError, core.requests.RequestException) as e:
            self.test_msg.set("")
            messagebox.showerror("호출 실패", core.mask_key(e) + "\n\n조회 조건의 용도나 값을 확인해 보세요.", parent=self.win)
            return
        finally:
            self.win.config(cursor="")
        self.stree.delete(*self.stree.get_children())
        keys = core.item_keys(self.items)
        for k in keys:
            vals = [str(it.get(k, "")) for it in self.items[:2]] + ["", ""]
            self.stree.insert("", "end", values=(k, vals[0][:80], vals[1][:80]))
        self.test_msg.set(f"성공: {len(self.items)}건을 받았습니다." if self.items
                          else "호출은 성공했지만 최근 7일 자료가 0건입니다. 기간 항목 용도를 확인하세요.")
        guess = core.guess_fields(self.items) if self.items else {}
        for f, cb in self.field_boxes.items():
            cb.configure(values=[self.NONE] + keys)
            if guess.get(f):
                self.field_vars[f].set(guess[f])

    def save(self):
        self.sync_options()
        fields = {f: ("" if v.get() == self.NONE else v.get()) for f, v in self.field_vars.items()}
        if not self.api["name"]:
            messagebox.showwarning("이름", "이름을 입력하세요.", parent=self.win)
            return
        if not self.api["url"]:
            messagebox.showwarning("주소", "호출 주소를 붙여넣고 [주소 분석]을 눌러주세요.", parent=self.win)
            return
        if not fields["title"]:
            messagebox.showwarning("항목 연결", "호출 테스트 후 '제목' 항목을 연결해 주세요.", parent=self.win)
            return
        self.api["fields"] = fields
        apis = core.load_apis()
        idx = next((i for i, a in enumerate(apis) if a["id"] == self.api["id"]), None)
        if idx is None:
            apis.append(self.api)
        else:
            apis[idx] = self.api
        core.save_apis(apis)
        self.parent.saved(self.api, self.is_new)
        self.win.destroy()


class CategoryDialog:
    HELP = "쉼표(,)나 줄바꿈으로 구분 · 띄어쓰기와 영문 대소문자는 무시됩니다"

    def __init__(self, app):
        self.app = app
        self.cats = copy.deepcopy(app.categories)
        self.cur = None
        w = self.win = tk.Toplevel(app.root)
        w.title("분류 설정")
        w.geometry("780x560")
        w.transient(app.root)
        w.grab_set()

        main = ttk.Frame(w, padding=12)
        main.pack(fill="both", expand=True)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        left = ttk.Frame(main)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        ttk.Label(left, text="분류 목록 (● 사용 / ○ 끔)", font=(FONT, 9, "bold")).pack(anchor="w")
        self.lb = tk.Listbox(left, width=24, font=(FONT, 10), exportselection=False, activestyle="none")
        self.lb.pack(fill="y", expand=True, pady=4)
        self.lb.bind("<<ListboxSelect>>", self.on_pick)
        lbtn = ttk.Frame(left)
        lbtn.pack(fill="x")
        ttk.Button(lbtn, text="새 분류", command=self.add).pack(side="left")
        ttk.Button(lbtn, text="삭제", command=self.delete).pack(side="left", padx=4)
        ttk.Button(lbtn, text="▲", width=3, command=lambda: self.move(-1)).pack(side="left")
        ttk.Button(lbtn, text="▼", width=3, command=lambda: self.move(1)).pack(side="left", padx=4)

        right = ttk.Frame(main)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        ttk.Label(right, text="분류 이름").grid(row=0, column=0, sticky="w")
        self.name = tk.StringVar()
        self.name.trace_add("write", self.on_name)
        ttk.Entry(right, textvariable=self.name).grid(row=1, column=0, sticky="ew", pady=(2, 6))
        opts = ttk.Frame(right)
        opts.grid(row=2, column=0, sticky="w")
        self.enabled = tk.BooleanVar(value=True)
        self.fallback = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="사용", variable=self.enabled,
                        command=self.on_name).pack(side="left")
        ttk.Checkbutton(opts, text="기타용 (다른 분류에 안 걸릴 때만 적용)",
                        variable=self.fallback, command=self.on_name).pack(side="left", padx=12)
        ttk.Label(right, text="포함 키워드 (제목에 하나라도 있으면 이 분류)").grid(row=3, column=0, sticky="w", pady=(10, 0))
        self.inc = tk.Text(right, height=7, font=(FONT, 10), wrap="word")
        self.inc.grid(row=4, column=0, sticky="nsew", pady=2)
        ttk.Label(right, text="제외 키워드 (제목에 있으면 이 분류에서 뺌)").grid(row=5, column=0, sticky="w", pady=(8, 0))
        self.exc = tk.Text(right, height=3, font=(FONT, 10), wrap="word")
        self.exc.grid(row=6, column=0, sticky="nsew", pady=2)
        ttk.Label(right, text=self.HELP, foreground="#777").grid(row=7, column=0, sticky="w")
        prev = ttk.Frame(right)
        prev.grid(row=8, column=0, sticky="w", pady=(8, 0))
        ttk.Button(prev, text="현재 목록에서 해당 건수 확인", command=self.preview).pack(side="left")
        self.prev_msg = tk.StringVar()
        ttk.Label(prev, textvariable=self.prev_msg, foreground="#2a7").pack(side="left", padx=8)
        right.rowconfigure(4, weight=1)

        bottom = ttk.Frame(w, padding=(12, 0, 12, 12))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="추천 분류 불러오기", command=self.add_presets).pack(side="left")
        ttk.Button(bottom, text="취소", command=w.destroy).pack(side="right")
        ttk.Button(bottom, text="저장하고 닫기", command=self.save).pack(side="right", padx=6)

        self.fill_list()
        if self.cats:
            self.select(0)

    @staticmethod
    def split_words(text):
        return [x.strip() for x in re.split(r"[,\n]", text) if x.strip()]

    def fill_list(self):
        self.lb.delete(0, "end")
        for c in self.cats:
            mark = "●" if c.get("enabled", True) else "○"
            extra = " (기타용)" if c.get("fallback") else ""
            self.lb.insert("end", f"{mark} {c['name']}{extra}")

    def on_name(self, *_):
        if self.cur is None or self.cur >= len(self.cats):
            return
        c = self.cats[self.cur]
        mark = "●" if self.enabled.get() else "○"
        extra = " (기타용)" if self.fallback.get() else ""
        self.lb.delete(self.cur)
        self.lb.insert(self.cur, f"{mark} {self.name.get().strip() or c['name']}{extra}")
        self.lb.selection_set(self.cur)

    def commit(self):
        if self.cur is None or self.cur >= len(self.cats):
            return
        c = self.cats[self.cur]
        c["name"] = self.name.get().strip() or c["name"]
        c["enabled"] = self.enabled.get()
        c["fallback"] = self.fallback.get()
        c["include"] = self.split_words(self.inc.get("1.0", "end"))
        c["exclude"] = self.split_words(self.exc.get("1.0", "end"))

    def select(self, idx):
        self.cur = idx
        c = self.cats[idx]
        self.name.set(c["name"])
        self.enabled.set(c.get("enabled", True))
        self.fallback.set(c.get("fallback", False))
        self.inc.delete("1.0", "end")
        self.inc.insert("1.0", ", ".join(c.get("include", [])))
        self.exc.delete("1.0", "end")
        self.exc.insert("1.0", ", ".join(c.get("exclude", [])))
        self.prev_msg.set("")
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(idx)
        self.lb.see(idx)

    def on_pick(self, _=None):
        sel = self.lb.curselection()
        if not sel or sel[0] == self.cur:
            return
        self.commit()
        new = sel[0]
        self.fill_list()
        self.select(new)

    def add(self):
        self.commit()
        base, n = "새 분류", 1
        names = {c["name"] for c in self.cats}
        name = base
        while name in names:
            n += 1
            name = f"{base} {n}"
        self.cats.append({"name": name, "include": [], "exclude": [], "enabled": True, "fallback": False})
        self.fill_list()
        self.select(len(self.cats) - 1)

    def delete(self):
        if self.cur is None:
            return
        name = self.cats[self.cur]["name"]
        if not messagebox.askyesno("삭제", f"'{name}' 분류를 삭제할까요?", parent=self.win):
            return
        del self.cats[self.cur]
        self.cur = None
        self.fill_list()
        if self.cats:
            self.select(0)

    def move(self, d):
        if self.cur is None:
            return
        self.commit()
        i, j = self.cur, self.cur + d
        if 0 <= j < len(self.cats):
            self.cats[i], self.cats[j] = self.cats[j], self.cats[i]
            self.fill_list()
            self.select(j)

    def add_presets(self):
        self.commit()
        names = {c["name"] for c in self.cats}
        added = [dict(p, enabled=True, exclude=p.get("exclude", []), fallback=p.get("fallback", False))
                 for p in core.PRESET_CATEGORIES if p["name"] not in names]
        self.cats += added
        self.fill_list()
        if self.cur is not None:
            self.select(self.cur)
        messagebox.showinfo("추천 분류", f"{len(added)}개 분류를 추가했습니다." if added
                            else "추천 분류가 이미 모두 들어 있습니다.", parent=self.win)

    def preview(self):
        self.commit()
        c = dict(self.cats[self.cur], enabled=True, fallback=False)
        n = sum(1 for r in self.app.records if core.classify(r["title"], [c]))
        self.prev_msg.set(f"현재 목록 {len(self.app.records)}건 중 {n}건 해당")

    def save(self):
        self.commit()
        names = [c["name"] for c in self.cats]
        if len(names) != len(set(names)):
            messagebox.showwarning("이름 중복", "같은 이름의 분류가 있습니다. 이름을 바꿔주세요.", parent=self.win)
            return
        if not any(c.get("enabled", True) for c in self.cats):
            messagebox.showwarning("분류 없음", "사용하는 분류가 하나도 없습니다.", parent=self.win)
            return
        self.app.reload_categories(self.cats)
        self.win.destroy()


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
