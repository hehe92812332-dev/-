#!/usr/bin/env python3
"""기록한 투자의견을 지금 가격과 비교해 채점: python3 analysis/check_decisions.py
Buy/Overweight는 벤치마크보다 올라야, Underweight/Sell은 벤치마크보다 덜 올라야(또는 더 떨어져야) 맞은 것.
Hold는 벤치마크와 ±5%p 이내면 맞은 것. 기간이 덜 찼으면 '진행 중'으로 표시."""
import csv, json, os, urllib.request
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
def last(sym):
    req = urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d", headers={"User-Agent": "Mozilla/5.0"})
    m = json.load(urllib.request.urlopen(req, timeout=20))["chart"]["result"][0]["meta"]
    return m["regularMarketPrice"]
print("| 날짜 | 종목 | 의견 | 기간 | 종목 수익% | 벤치마크% | 초과%p | 판정 |\n|---|---|---|---|---|---|---|---|")
for r in csv.DictReader(open(os.path.join(HERE, "decisions.csv"))):
    p, b = last(r["ticker"]), last(r["benchmark"])
    a = (p / float(r["price"]) - 1) * 100; bb = (b / float(r["benchmark_price"]) - 1) * 100; ex = a - bb
    d0 = date.fromisoformat(r["date"]); months = (date.today() - d0).days / 30.4
    good = {"Buy": ex > 0, "Overweight": ex > 0, "Hold": abs(ex) <= 5, "Underweight": ex < 0, "Sell": ex < 0}[r["rating"]]
    verdict = ("맞음" if good else "틀림") + ("" if months >= float(r["horizon_months"]) else f" (진행 중 {months:.1f}/{r['horizon_months']}개월)")
    print(f"| {r['date']} | {r['ticker']} | {r['rating']} | {r['horizon_months']}개월 | {a:+.1f} | {bb:+.1f} | {ex:+.1f} | {verdict} |")
