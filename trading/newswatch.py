"""실시간 뉴스 수집기 (tickbot이 스레드로 실행).

- 60초마다 RSS를 읽어 새 헤드라인만 news/YYYY-MM-DD.csv 에 기록한다.
  · 보유·관심 종목별: Yahoo Finance 종목 헤드라인 RSS
  · 거시·정치: Google News 검색 RSS (연준, CPI, 관세, 셧다운, 전쟁, 유가 등)
  · 연준 공식 보도자료 RSS
- 헤드라인을 키워드로 점수화(악재 -, 호재 +, 거시 위험 플래그).
- 봇이 하는 자동 대응은 '방어'뿐: 보유 종목 강한 악재 → 손절선 좁힘, 거시 위험 → 신규 진입 15분 보류.
  뉴스만 보고 자동 매수하지 않는다. 해석·매매 판단은 Claude가 매시간 이 기록을 읽고 rules.json으로 한다.
"""
import csv, html, os, re, threading, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET_XML
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0"}

MACRO_QUERIES = [
    "Federal Reserve rate decision", "FOMC Warsh", "CPI inflation report",
    "Treasury yields stocks", "tariffs trade war", "government shutdown",
    "oil prices OPEC", "Iran Israel Russia Ukraine war markets", "China economy stocks",
    "stock market today",
]
FED_RSS = "https://www.federalreserve.gov/feeds/press_all.xml"

NEG = ["downgrade", "cut to", "misses", "miss ", "guidance cut", "lowers guidance", "probe", "investigation",
       "lawsuit", "recall", "fraud", "sec charges", "plunge", "tumble", "sink", "slump", "halt", "bankrupt",
       "layoff", "warning", "delay", "ban", "sanction", "export curb", "default"]
POS = ["upgrade", "raises guidance", "beats", "beat ", "record revenue", "buyback", "surge", "soar", "rally",
       "approval", "approved", "partnership", "raises dividend", "price target raised"]
# 12/7 교훈: 단어 하나("invasion")는 무관한 기사에도 걸림 → 시장 충격을 뜻하는 구체적 구문만 사용
MACRO_RISK = ["emergency rate", "emergency meeting", "50 basis", "half-point hike", "shutdown begins",
              "government has shut down", "shutdown has begun", "invades", "launches invasion", "missile strike", "nuclear strike",
              "nuclear test", "debt default", "circuit breaker", "flash crash", "bank failure",
              "hotter-than-expected", "hotter than expected", "trading halted"]


def _fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read()


def parse_rss(raw):
    root = ET_XML.fromstring(raw)
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        link = (it.findtext("link") or "").strip()
        pub = (it.findtext("pubDate") or "").strip()
        if title:
            yield title, link, pub


def _has(t, w):
    # 단어 경계로 비교("ban"이 "bank"에, "sink"가 "sinking fund" 외 단어에 걸리지 않게)
    return re.search(r"(?<![a-z])" + re.escape(w.strip()) + r"(?![a-z])", t) is not None


def score(title):
    t = title.lower()
    s = sum(1 for w in POS if _has(t, w)) - sum(1 for w in NEG if _has(t, w))
    # 12/8 교훈: "if government shuts down" 같은 조건문·경고는 실제 사건이 아님
    risk = any(_has(t, w) for w in MACRO_RISK) and not re.search(r"\b(if|threatens?|warns?|could|may)\b", t)
    return s, risk


class NewsWatch:
    def __init__(self, base, log, interval=60):
        self.base, self.log, self.interval = base, log, interval
        self.seen = self._load_seen()  # 재시작 시 오늘 이미 기록한 기사를 다시 쓰지 않음
        self.lock = threading.Lock()
        self.alerts = []          # (symbol or "MACRO", score, title)
        self.symbols = []
        self.risk_off_until = 0.0
        self.ok = None
        self.last_macro = 0.0
        self.macro_every = 300  # Google News 요청 과다(429) 방지: 거시 뉴스는 5분 간격

    @staticmethod
    def _key(title):
        return re.sub(r"\W+", "", title.lower())[:120]

    def _load_seen(self):
        path = os.path.join(self.base, "live", "news", f"{datetime.now(ET):%Y-%m-%d}.csv")
        seen = set()
        if os.path.exists(path):
            with open(path, newline="") as f:
                for row in csv.DictReader(f):
                    seen.add(self._key(row.get("title") or ""))
        return seen

    def set_symbols(self, syms):
        with self.lock:
            self.symbols = [s for s in syms if s != "SPY"]

    def pop_alerts(self):
        with self.lock:
            a, self.alerts = self.alerts, []
            return a

    def risk_off(self):
        return time.time() < self.risk_off_until

    def _record(self, topic, src, title, link, pub):
        key = self._key(title)
        if key in self.seen:
            return
        self.seen.add(key)
        s, risk = score(title)
        now = datetime.now(ET)
        path = os.path.join(self.base, "live", "news", f"{now:%Y-%m-%d}.csv")
        new = not os.path.exists(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["seen_et", "topic", "source", "score", "macro_risk", "title", "link", "published"])
            w.writerow([now.isoformat(timespec="seconds"), topic, src, s, int(risk), title, link, pub])
        if self.first_pass:
            return  # 시작 시점에 이미 있던 기사로는 대응하지 않음
        if topic != "MACRO" and s <= -2:
            with self.lock:
                self.alerts.append((topic, s, title))
        if risk:
            self.risk_off_until = time.time() + 15 * 60
            with self.lock:
                self.alerts.append(("MACRO", s, title))

    def poll_once(self):
        ok = 0
        with self.lock:
            syms = list(self.symbols)
        feeds = [(s, "yahoo", "https://feeds.finance.yahoo.com/rss/2.0/headline?" +
                  urllib.parse.urlencode({"s": s, "region": "US", "lang": "en-US"})) for s in syms]
        do_macro = time.time() - self.last_macro >= self.macro_every
        if do_macro:
            self.last_macro = time.time()
        feeds += [] if not do_macro else [("MACRO", "google", "https://news.google.com/rss/search?" +
                   urllib.parse.urlencode({"q": q + " when:1d", "hl": "en-US", "gl": "US", "ceid": "US:en"}))
                  for q in MACRO_QUERIES]
        if do_macro:
            feeds.append(("MACRO", "fed", FED_RSS))
        for topic, src, url in feeds:
            try:
                for title, link, pub in parse_rss(_fetch(url)):
                    self._record(topic, src, title, link, pub)
                ok += 1
            except Exception as e:
                self.log(f"뉴스 수집 실패 {src}:{topic}: {e}")
        self.ok = ok
        return ok

    def run(self):
        self.first_pass = True
        self.poll_once()
        self.first_pass = False
        self.log(f"뉴스 수집 시작 (피드 {self.ok}개 성공)")
        while True:
            time.sleep(self.interval)
            self.poll_once()

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
