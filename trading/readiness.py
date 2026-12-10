"""실전 전환 준비도 점검. 매일 마감 루틴에서 실행해 일지에 붙인다.
사용: python3 readiness.py
기준은 LIVE_READINESS.md의 '실전 전환 조건'과 같다."""
import csv, json, os
B = os.path.dirname(os.path.abspath(__file__))
rd = lambda f: list(csv.DictReader(open(os.path.join(B, f), encoding="utf-8")))

perf = [r for r in rd("performance.csv") if r["daily_return_pct"] not in ("", None) and r["date"] >= "2026-12-07"]
trades = [r for r in rd("trades.csv") if r["side"] in ("buy", "sell")]
inc = rd("incidents.csv")
pf = json.load(open(os.path.join(B, "portfolio.json")))

days = len(perf)
eq = [500.0] + [float(r["equity_usd"]) for r in perf]
peak, mdd = eq[0], 0.0
for e in eq:
    peak = max(peak, e); mdd = min(mdd, e / peak - 1)
cum = eq[-1] / 500 - 1
spy = 1.0
for r in perf:
    spy *= 1 + float(r["spy_daily_return_pct"] or 0) / 100
spy -= 1
sells = [r for r in trades if r["side"] == "sell"]
wins = [r for r in sells if "실현손익" in r["reason"] and "+" in r["reason"].split("실현손익")[1][:12]]
recent_high = [r for r in inc if r["severity"] == "high"]
last_high = max((r["date"] for r in recent_high), default="없음")

rows = [
    ("모의 운용 거래일", f"{days}일", "≥ 60일(약 3개월)", days >= 60),
    ("청산 완료 매매", f"{len(sells)}건", "≥ 30건", len(sells) >= 30),
    ("누적 수익률(비용 반영, 마지막 마감 기준)", f"{cum*100:+.2f}%", "> S&P 500", cum > spy),
    ("S&P 500 같은 기간", f"{spy*100:+.2f}%", "-", None),
    ("최대 낙폭(MDD)", f"{mdd*100:.2f}%", "≥ -10%", mdd >= -0.10),
    ("승률", f"{(len(wins)/len(sells)*100 if sells else 0):.0f}% ({len(wins)}/{len(sells)})", "참고(손익비와 함께)", None),
    ("누적 거래비용", f"${pf.get('fees_paid',0):.2f}", "참고", None),
    ("운영 사고(전체/심각)", f"{len(inc)}건 / {len(recent_high)}건", "최근 20거래일 심각 0건",
     sum(1 for r in perf if r["date"] > last_high) >= 20 if recent_high else days >= 20),
    ("마지막 심각 사고", last_high, "-", None),
]
print("| 항목 | 현재 | 실전 전환 조건 | 충족 |\n|---|---|---|---|")
for k, v, g, ok in rows:
    print(f"| {k} | {v} | {g} | {'' if ok is None else ('✅' if ok else '❌')} |")
met = sum(1 for *_, ok in rows if ok)
need = sum(1 for *_, ok in rows if ok is not None)
print(f"\n충족 {met}/{need} — {'실전 전환 검토 가능' if met == need else '아직 모의투자 단계'}")
