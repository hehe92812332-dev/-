#!/usr/bin/env python3
"""동종 비교(상대가치): python3 analysis/comps.py TSLA GM F RIVN NVDA AAPL
각 종목에 analyze.py를 돌려 data.json을 만든 뒤 배수·성장·위험을 한 표로 정리 → reports/<첫 종목>/<날짜>/comps.md"""
import json, os, statistics as st, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
tks = [t.upper() for t in sys.argv[1:]]
rows = []
for t in tks:
    p = subprocess.run([sys.executable, os.path.join(HERE, "analyze.py"), t], capture_output=True, text=True)
    if p.returncode:
        print(t, "실패:", p.stderr[-300:]); continue
    o = json.load(open(p.stdout.strip().replace("data.md", "data.json")))
    v = o.get("valuation", {})
    rows.append((t, o["price"]["date"], v.get("market_cap"), v.get("pe_ttm"), v.get("ps_ttm"), v.get("ev_ebit"),
                 v.get("fcf_yield_pct"), v.get("op_margin_ttm_pct"), v.get("revenue_yoy_last_q_pct"), o["risk"]["vol_1y_pct"], o["risk"]["beta_vs_bm"], o["returns"].get("1년")))
H = ["종목", "기준일", "시총($B)", "PER(TTM)", "PSR", "EV/EBIT", "FCF수익률%", "영업이익률%", "매출YoY%(최근분기)", "변동성1y%", "베타", "1년수익%"]
L = ["| " + " | ".join(H) + " |", "|" + "---|" * len(H)]
for r in rows:
    L.append("| " + " | ".join("-" if x is None else (f"{x/1e9:,.0f}" if i == 2 else str(x)) for i, x in enumerate(r)) + " |")
peers = rows[1:]
med = lambda i: st.median([r[i] for r in peers if r[i] is not None]) if any(r[i] is not None for r in peers) else None
L.append("| 비교군 중앙값 | | | " + " | ".join("-" if med(i) is None else str(round(med(i), 2)) for i in range(3, 12)) + " |")
out = os.path.join(HERE, "reports", tks[0], rows[0][1], "comps.md")
open(out, "w").write("# 동종 비교 (SEC TTM, Yahoo 종가)\n\n" + "\n".join(L) + "\n")
print(open(out).read())
