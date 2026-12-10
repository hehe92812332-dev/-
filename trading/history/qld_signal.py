#!/usr/bin/env python3
"""QLD 목표 비중 계산기 (규칙 I': 변동성 맞춤 + 추세 절반, 주 1회 점검).

사용: python3 history/qld_signal.py [보유 QLD 평가액] [보유 현금]
  예) python3 history/qld_signal.py 450 550
근거: history/qld_study_results.md, knowledge/qld_plan.md
"""
import json, math, statistics as st, sys, urllib.request

TARGET_VOL = 0.25   # 목표 변동성(연)
BAND = 0.15         # 목표와 현재 비중 차이가 15%p 넘을 때만 사고판다
BUF = 0.03          # 200일선 완충 ±3%


def closes(sym, rng="2y"):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d"
    r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20))
    r = r["chart"]["result"][0]
    return [c for c in r["indicators"]["quote"][0]["close"] if c is not None]


qld = closes("QLD"); ndx = closes("%5ENDX")
rets = [qld[i] / qld[i - 1] - 1 for i in range(len(qld) - 20, len(qld))]
vol = st.pstdev(rets) * math.sqrt(252)
ma200 = sum(ndx[-200:]) / 200; gap = ndx[-1] / ma200 - 1
base = min(1.0, TARGET_VOL / vol)
if gap < -BUF: trend = "하락(200일선 -3% 아래) → 비중 절반"; base *= 0.5
elif gap > BUF: trend = "상승(200일선 +3% 위) → 정상 비중"
else: trend = "완충 구간(±3%) → 직전 상태 유지(처음이면 정상 비중으로 보고 지난주 판단을 따른다)"
tgt = round(base * 10) / 10

print(f"QLD {qld[-1]:.2f} | 최근 20일 변동성 {vol*100:.0f}% | 나스닥100 {ndx[-1]:,.0f} vs 200일선 {ma200:,.0f} ({gap*100:+.1f}%)")
print(f"추세: {trend}")
print(f"목표 QLD 비중: {tgt*100:.0f}%  (현금 {100-tgt*100:.0f}%)")
if len(sys.argv) >= 3:
    q, c = float(sys.argv[1]), float(sys.argv[2]); tot = q + c; cur = q / tot
    diff = tgt - cur
    print(f"현재 비중 {cur*100:.0f}% (총 ${tot:,.0f})")
    if abs(diff) <= BAND: print(f"→ 차이 {diff*100:+.0f}%p, ±{BAND*100:.0f}%p 이내 — 이번 주는 매매하지 않음")
    else: print(f"→ {'매수' if diff > 0 else '매도'} ${abs(diff)*tot:,.0f} (차이 {diff*100:+.0f}%p)")
