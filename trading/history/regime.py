#!/usr/bin/env python3
"""현재 시장 국면 점검 — 1950~ 되돌려보기에서 의미 있었던 지표만 사용.

입력: history/data/*.csv (실행 전 --update 로 Yahoo에서 최신값 갱신 가능)
출력: 마크다운 표. 마감 루틴이 일지에 붙인다.
"""
import csv, json, os, sys, urllib.request, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
SYMS = {"spx": "%5EGSPC", "tnx": "%5ETNX", "irx": "%5EIRX", "vix": "%5EVIX", "spxtr": "%5ESP500TR"}


def load(n):
    with open(os.path.join(HERE, "data", f"{n}.csv")) as f:
        return [(r["date"], float(r["close"])) for r in csv.DictReader(f)]


def update():
    for n, s in SYMS.items():
        rows = dict(load(n))
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=1mo&interval=1d"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        r = json.load(urllib.request.urlopen(req, timeout=20))["chart"]["result"][0]
        off = r["meta"].get("gmtoffset") or 0
        for ts, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
            if c is None: continue
            d = (dt.datetime(1970, 1, 1) + dt.timedelta(seconds=ts + off)).date().isoformat()
            rows[d] = round(c, 4)
        with open(os.path.join(HERE, "data", f"{n}.csv"), "w", newline="") as f:
            w = csv.writer(f); w.writerow(["date", "close"]); w.writerows(sorted(rows.items()))


if "--update" in sys.argv:
    try: update()
    except Exception as e: print(f"(갱신 실패: {e} — 저장된 데이터로 계산)")

spx = load("spx"); P = [p for _, p in spx]; D = [d for d, _ in spx]
tnx = load("tnx"); irx = load("irx"); vix = load("vix")
last = P[-1]; sma200 = sum(P[-200:]) / 200
pk = max(P); dd = last / pk - 1
t_now, t_1y = tnx[-1][1], tnx[-253][1]; i_now = irx[-1][1]; v_now = vix[-1][1]
ret1m = last / P[-22] - 1

rows = [
    ("기준일", D[-1], ""),
    ("S&P 500 / 200일 평균", f"{last:,.0f} / {sma200:,.0f} ({(last/sma200-1)*100:+.1f}%)",
     "위 = 상승 추세(역사적으로 손실 위험 낮음)" if last > sma200 else "아래 = 하락 추세 — 신규 매수 축소, 현금 비중 확대"),
    ("고점 대비", f"{dd*100:+.1f}% (고점 {D[P.index(pk)]})",
     "약세장(-20%↓): 역사적으로 1년 후 +13%, 분할 매수 구간" if dd <= -0.2 else
     "조정(-10%↓): 공포 매도 금지, 분할 매수 검토" if dd <= -0.1 else "정상 범위"),
    ("10년물 / 3개월물", f"{t_now:.2f}% / {i_now:.2f}%",
     "역전 — 역사적으로 1년 후 수익 낮음(+4.5%), 방어적 비중" if t_now < i_now else "정상(역전 아님)"),
    ("10년물 1년 변화", f"{t_now - t_1y:+.2f}%p",
     "급등(+1%p↑): 성장주·장기채 부담" if t_now - t_1y >= 1 else "급락(-1%p↓): 역사적으로 우호적" if t_now - t_1y <= -1 else "보통"),
    ("VIX", f"{v_now:.1f}",
     "공포(30↑): 역사적으로 1년 후 +22% — 패닉 매도 금지, 분할 매수 기회" if v_now >= 30 else
     "경계(20~30)" if v_now >= 20 else "안정(20↓) — 과열·안일함 주의"),
    ("최근 1개월", f"{ret1m*100:+.1f}%", ""),
]
print("| 지표 | 값 | 해석(1950~ 되돌려보기 기준) |\n|---|---|---|")
for a, b, c in rows: print(f"| {a} | {b} | {c} |")
score = (last > sma200) + (t_now >= i_now) + (v_now < 30)
print(f"\n국면 점수 {score}/3 — " + {3: "우호적: 정상 비중(현금 20%↑ 규칙 유지)", 2: "중립: 현금 30~50%", 1: "방어: 현금 50%↑, 신규 매수는 분할·소액", 0: "위험: 신규 매수 중단, 손절 엄수"}[score])
