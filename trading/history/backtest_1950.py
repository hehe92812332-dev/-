#!/usr/bin/env python3
"""1950~현재 S&P 500 되돌려보기(백테스트) — 표준 라이브러리만 사용.

데이터: history/data/*.csv (Yahoo ^GSPC 1950~, ^TNX 1962~, ^IRX 1960~, ^VIX 1990~, ^SP500TR 1988~)
주의: ^GSPC는 배당 제외 가격지수. 배당 효과는 1988~ 총수익지수로 따로 본다.
실행: python3 history/backtest_1950.py > history/backtest_1950_results.md
"""
import csv, math, os, statistics as st
from bisect import bisect_left
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
COST = 0.003  # 편도 거래비용(수수료 0.25% + 슬리피지 0.05%) — costs.json과 동일


def load(name):
    with open(os.path.join(HERE, "data", f"{name}.csv")) as f:
        r = csv.DictReader(f)
        return [(x["date"], float(x["close"])) for x in r]


spx = load("spx"); D = [d for d, _ in spx]; P = [p for _, p in spx]
irx = dict(load("irx")); tnx = dict(load("tnx")); vix = dict(load("vix")); tr = load("spxtr")
N = len(P)
YEARS = (N - 1) / 252


def cagr(v0, v1, yrs):
    return (v1 / v0) ** (1 / yrs) - 1


def mdd(series):
    pk, m = series[0], 0
    for v in series:
        pk = max(pk, v); m = min(m, v / pk - 1)
    return m


def pct(x, d=1):
    return f"{x*100:+.{d}f}%"


def tbill_daily(i):
    """현금 보유 시 하루 이자(3개월물). 1960년 이전 자료 없음 → 연 1.5% 가정."""
    y = irx.get(D[i])
    return ((y if y is not None else 1.5) / 100) / 252


out = []
w = out.append
w("# S&P 500 1950~현재 되돌려보기 결과\n")
w(f"- 기간: {D[0]} ~ {D[-1]} ({N:,}거래일, 약 {YEARS:.0f}년). 배당 제외 가격지수 기준. 비용 편도 {COST*100:.1f}% 반영(전략 비교).\n")
w(f"- 지수: {P[0]:.2f} → {P[-1]:,.2f} (×{P[-1]/P[0]:,.0f}), 연평균 {pct(cagr(P[0],P[-1],YEARS),2)} (배당 제외)\n")

# 1. 10년 단위 성과
w("\n## 1. 10년 단위 성과\n\n| 기간 | 연평균(가격) | 최대낙폭 |\n|---|---|---|")
dec = defaultdict(list)
for d, p in spx: dec[d[:3]].append(p)
keys = sorted(dec)
for k in keys:
    s = dec[k]; prev_end = None
    i0 = D.index(next(d for d in D if d.startswith(k)))
    base = P[i0 - 1] if i0 > 0 else s[0]
    yrs = len(s) / 252
    w(f"| {k}0년대 | {pct(cagr(base, s[-1], yrs))} | {pct(mdd([base]+s))} |")

# 2. 약세장(종가 기준 고점 대비 -20% 이상)
w("\n## 2. 약세장 (-20% 이상) 전체 목록\n\n| 고점 | 저점 | 하락폭 | 하락 기간 | 전고점 회복 | 회복까지(저점 후) |\n|---|---|---|---|---|---|")
bears = []; pk_i = 0; i = 1; corr10 = 0
while i < N:
    if P[i] >= P[pk_i]:
        pk_i = i; i += 1; continue
    if P[i] / P[pk_i] - 1 <= -0.10:
        # 이 하락 구간 끝(전고점 회복)까지 저점 탐색
        tr_i = i; j = i
        while j < N and P[j] < P[pk_i]:
            if P[j] < P[tr_i]: tr_i = j
            j += 1
        depth = P[tr_i] / P[pk_i] - 1
        rec = j if j < N else None
        if depth <= -0.20: bears.append((pk_i, tr_i, depth, rec))
        else: corr10 += 1
        pk_i = j if j < N else N - 1; i = j + 1
        continue
    i += 1


def yrsdays(a, b):
    d = (b - a) / 252
    return f"{d*12:.0f}개월" if d < 2 else f"{d:.1f}년"


for pk, t, dep, rec in bears:
    w(f"| {D[pk]} | {D[t]} | {pct(dep)} | {yrsdays(pk,t)} | {D[rec] if rec else '미회복'} | {yrsdays(t,rec) if rec else '-'} |")
w(f"\n- 약세장 {len(bears)}회(평균 {YEARS/len(bears):.1f}년에 한 번), -10~-20% 조정 {corr10}회.")
w(f"- 평균 하락폭 {pct(st.mean(b[2] for b in bears))}, 평균 하락 기간 {st.mean((b[1]-b[0])/252 for b in bears)*12:.0f}개월, 저점→전고점 평균 {st.mean((b[3]-b[1])/252 for b in bears if b[3])*12:.0f}개월.")

# 3. 보유 기간별 손실 확률
R = [P[i] / P[i - 1] - 1 for i in range(1, N)]
w("\n## 3. 보유 기간별 손실 확률 (1950~, 가격지수)\n\n| 보유 기간 | 손실 확률 | 최악 | 최고 | 중앙값(연율) |\n|---|---|---|---|---|")
for lab, h in [("1일", 1), ("1개월", 21), ("1년", 252), ("3년", 756), ("5년", 1260), ("10년", 2520), ("20년", 5040)]:
    rs = [P[i + h] / P[i] - 1 for i in range(0, N - h)]
    med = st.median(rs); ann = (1 + med) ** (252 / h) - 1 if h >= 252 else med
    w(f"| {lab} | {sum(r<0 for r in rs)/len(rs)*100:.0f}% | {pct(min(rs))} | {pct(max(rs))} | {pct(ann)} |")

# 4. 최고의 날을 놓치면
w("\n## 4. 최고의 날을 놓쳤을 때 (1950~ 연평균, 가격지수)\n\n| 경우 | 연평균 |\n|---|---|")
lr = [math.log(1 + r) for r in R]; tot = sum(lr)
srt = sorted(range(len(R)), key=lambda k: R[k], reverse=True)
w(f"| 계속 보유 | {pct(math.exp(tot/YEARS)-1,2)} |")
for n in (10, 20, 50):
    w(f"| 최고의 {n}일 놓침 | {pct(math.exp((tot-sum(lr[k] for k in srt[:n]))/YEARS)-1,2)} |")
best10 = srt[:10]; worst = sorted(range(len(R)), key=lambda k: R[k])[:10]
near = sum(1 for b in best10 if any(abs(b - x) <= 10 for x in worst))
w(f"\n- 최고의 10일 중 **{near}일**이 최악의 10일과 2주 이내에 붙어 있음 → 폭락 직후 팔면 반등도 놓친다.")
w("- 최악의 날: " + ", ".join(f"{D[k+1]} {pct(R[k])}" for k in worst[:5]))
w("- 최고의 날: " + ", ".join(f"{D[k+1]} {pct(R[k])}" for k in srt[:5]))

# 5. 급락 후 수익률
w("\n## 5. 급락 이후 수익률 (평균 / 플러스 확률)\n\n| 조건 | 건수 | 1개월 후 | 3개월 후 | 1년 후 |\n|---|---|---|---|---|")


def fwd(idx, h):
    rs = [P[i + h] / P[i] - 1 for i in idx if i + h < N]
    return f"{pct(st.mean(rs))} / {sum(r>0 for r in rs)/len(rs)*100:.0f}%" if rs else "-"


allidx = list(range(N))
day3 = [i for i in range(1, N) if R[i - 1] <= -0.03]
dd = []; pk = P[0]
for i in range(N):
    pk = max(pk, P[i]); dd.append(P[i] / pk - 1)
dd10 = [i for i in range(N) if dd[i] <= -0.10]
dd20 = [i for i in range(N) if dd[i] <= -0.20]
for lab, idx in [("아무 날", allidx), ("하루 -3% 이상 급락한 날", day3), ("고점 대비 -10% 이하인 날", dd10), ("고점 대비 -20% 이하인 날", dd20)]:
    w(f"| {lab} | {len(idx):,} | {fwd(idx,21)} | {fwd(idx,63)} | {fwd(idx,252)} |")
if vix:
    v30 = [i for i in range(N) if vix.get(D[i], 0) >= 30]
    v15 = [i for i in range(N) if 0 < vix.get(D[i], 0) < 15]
    w(f"| VIX 30 이상(1990~) | {len(v30):,} | {fwd(v30,21)} | {fwd(v30,63)} | {fwd(v30,252)} |")
    w(f"| VIX 15 미만(1990~) | {len(v15):,} | {fwd(v15,21)} | {fwd(v15,63)} | {fwd(v15,252)} |")

# 6. 전략 비교
w("\n## 6. 전략 되돌려보기 (1950~, 비용 반영, 현금은 3개월 국채 이자)\n\n| 전략 | 연평균 | 최대낙폭 | 변동성 | 시장 노출 | 매매 횟수 |\n|---|---|---|---|---|---|")


def run(signal_fn, name, cost=None):
    cost = COST if cost is None else cost
    """signal_fn(i) → 다음 날 보유 여부(1/0). 신호는 종가로 판단, 다음 날 수익부터 반영."""
    v = 1.0; vals = [v]; pos = 0; trades = 0; inm = 0; daily = []
    for i in range(1, N):
        r = R[i - 1] if pos else tbill_daily(i)
        v *= 1 + r; daily.append(r)
        want = signal_fn(i)
        if want != pos:
            v *= 1 - cost; trades += 1; pos = want
        inm += pos; vals.append(v)
    vol = st.pstdev(daily) * math.sqrt(252)
    w(f"| {name} | {pct(cagr(1, v, YEARS),2)} | {pct(mdd(vals))} | {vol*100:.1f}% | {inm/(N-1)*100:.0f}% | {trades} |")
    return v


# 이동평균
def sma(n):
    s = [None] * N; acc = 0
    for i in range(N):
        acc += P[i]
        if i >= n: acc -= P[i - n]
        if i >= n - 1: s[i] = acc / n
    return s


s200 = sma(200)
run(lambda i: 1, "① 계속 보유(바이앤홀드)")
run(lambda i: 1 if s200[i] is None or P[i] > s200[i] else 0, "② 200일 이동평균 위에서만 보유")
# 월말 10개월 이동평균
month_end = set(i for i in range(N - 1) if D[i][:7] != D[i + 1][:7])
state = {"p": 1}
def ma10m(i):
    if i in month_end:
        me = [k for k in sorted(month_end) if k <= i][-10:]
        if len(me) == 10: state["p"] = 1 if P[i] > st.mean(P[k] for k in me) else 0
    return state["p"]
run(ma10m, "③ 월말 10개월 이동평균(월 1회 판단)")
# 고점 대비 -10% 손절, 200일선 회복 시 재진입
st2 = {"p": 1, "pk": P[0]}
def trail(i):
    if st2["p"]:
        st2["pk"] = max(st2["pk"], P[i])
        if P[i] <= st2["pk"] * 0.9: st2["p"] = 0
    elif s200[i] and P[i] > s200[i]:
        st2["p"] = 1; st2["pk"] = P[i]
    return st2["p"]
run(trail, "④ 고점 대비 -10% 손절 → 200일선 회복 시 재진입")
# 우리 규칙을 지수에 적용: 진입가 대비 손절/익절, 청산 이틀 뒤 재진입
def make_bracket(sl, tp):
    s3 = {"p": 1, "e": P[0], "wait": 0}
    def f(i):
        if s3["p"]:
            if P[i] <= s3["e"] * (1 - sl) or (tp and P[i] >= s3["e"] * (1 + tp)): s3["p"] = 0; s3["wait"] = 1
        else:
            s3["wait"] -= 1
            if s3["wait"] < 0: s3["p"] = 1; s3["e"] = P[i]
        return s3["p"]
    return f
run(make_bracket(0.04, 0.08), "⑤ 현재 봇 규칙(-4% 손절/+8% 익절, 이틀 뒤 재진입)")
run(make_bracket(0.04, 0.08), "⑤-a 같은 규칙, 비용 0", cost=0)
def make_trail(sl):
    s4 = {"p": 1, "pk": P[0], "wait": 0}
    def f(i):
        if s4["p"]:
            s4["pk"] = max(s4["pk"], P[i])
            if P[i] <= s4["pk"] * (1 - sl): s4["p"] = 0; s4["wait"] = 1
        else:
            s4["wait"] -= 1
            if s4["wait"] < 0: s4["p"] = 1; s4["pk"] = P[i]
        return s4["p"]
    return f
run(make_trail(0.04), "⑤-b 고점 대비 -4% 추적 손절만(익절 없음, 이틀 뒤 재진입)")
run(make_trail(0.08), "⑤-d 고점 대비 -8% 추적 손절만(이틀 뒤 재진입)")
run(make_bracket(0.10, 0.20), "⑤-c -10% 손절/+20% 익절")
# 급락일 매수: 평소 50%, 고점 대비 -10% 이하면 100% — 단순화 위해 비중 전략 따로
v = 1; vals = [1]; prevw = 0.5; trades = 0
for i in range(1, N):
    wgt = prevw
    v *= 1 + wgt * R[i - 1] + (1 - wgt) * tbill_daily(i)
    neww = 1.0 if dd[i] <= -0.10 else 0.5
    if neww != prevw: v *= 1 - COST * abs(neww - prevw); trades += 1
    prevw = neww; vals.append(v)
w(f"| ⑥ 평소 50% / 고점 대비 -10% 이하면 100% | {pct(cagr(1,v,YEARS),2)} | {pct(mdd(vals))} | - | - | {trades} |")
w("\n- 전략 ②~④는 '큰 폭락을 피하는 대가로 상승장 일부를 놓친다'. 연평균과 최대낙폭을 함께 봐야 한다.")

# 7. 금리 환경
w("\n## 7. 금리 환경과 이후 1년 수익률\n")
idx_up = []; idx_dn = []; inv = []; norm = []
dates_t = sorted(tnx)
for i in range(N):
    d = D[i]
    if d in tnx and i >= 252 and D[i - 252] in tnx:
        ch = tnx[d] - tnx[D[i - 252]]
        (idx_up if ch >= 1.0 else idx_dn if ch <= -1.0 else []).append(i)
    if d in tnx and d in irx:
        (inv if tnx[d] < irx[d] else norm).append(i)
w("| 조건 | 일수 | 3개월 후 | 1년 후 | 2년 후 |\n|---|---|---|---|---|")
for lab, idx in [("10년물 금리 1년간 +1%p 이상 상승", idx_up), ("10년물 금리 1년간 -1%p 이상 하락", idx_dn),
                 ("장단기 금리 역전(10년 < 3개월)", inv), ("정상(10년 ≥ 3개월)", norm)]:
    w(f"| {lab} | {len(idx):,} | {fwd(idx,63)} | {fwd(idx,252)} | {fwd(idx,504)} |")
# 역전 시작일 목록
starts = [i for k, i in enumerate(inv) if k == 0 or inv[k - 1] != i - 1]
eps = []
for s in starts:
    if not eps or s - eps[-1][1] > 126: eps.append([s, s])
    else: eps[-1][1] = s
w("\n- 금리 역전이 처음 시작된 시기(6개월 이상 떨어진 묶음): " + ", ".join(D[a][:7] for a, _ in eps))

# 8. 계절성
w("\n## 8. 월별 평균 수익률 (1950~)\n\n| 월 | 평균 | 플러스 확률 |\n|---|---|---|")
mret = defaultdict(list); me_sorted = sorted(month_end)
for a, b in zip(me_sorted, me_sorted[1:]):
    mret[int(D[b][5:7])].append(P[b] / P[a] - 1)
for m in range(1, 13):
    rs = mret[m]; w(f"| {m}월 | {pct(st.mean(rs),2)} | {sum(r>0 for r in rs)/len(rs)*100:.0f}% |")
may_oct = []; nov_apr = []
for y in range(1950, int(D[-1][:4])):
    def at(md):
        k = bisect_left(D, f"{y}-{md}"); return P[min(k, N - 1)]
    def at2(md):
        k = bisect_left(D, f"{y+1}-{md}"); return P[min(k, N - 1)]
    may_oct.append(at("10-31") / at("05-01") - 1); nov_apr.append(at2("05-01") / at("10-31") - 1)
w(f"\n- 5~10월 평균 {pct(st.mean(may_oct))}, 11~4월 평균 {pct(st.mean(nov_apr))}. 다만 5~10월도 {sum(r>0 for r in may_oct)/len(may_oct)*100:.0f}% 확률로 플러스 → 계절성만으로 빠질 근거는 약함.")

# 9. 배당 효과
t0 = tr[0]; t1 = tr[-1]; k0 = D.index(t0[0]); yrs = (N - 1 - k0) / 252
w(f"\n## 9. 배당의 힘 ({t0[0][:4]}~)\n\n- 가격지수 연평균 {pct(cagr(P[k0],P[-1],yrs),2)} vs 배당 재투자 총수익 {pct(cagr(t0[1],t1[1],yrs),2)} → 배당이 연 {(cagr(t0[1],t1[1],yrs)-cagr(P[k0],P[-1],yrs))*100:.2f}%p 추가.")

# 10. 적립식 vs 일시금 (10년 구간)
w("\n## 10. 일시금 vs 매월 적립(10년, 1950~ 모든 시작 월)\n")
wins = 0; cnt = 0
for a in range(0, len(me_sorted) - 120):
    s = me_sorted[a:a + 121]
    lump = P[s[-1]] / P[s[0]]
    sh = sum((1 / 120) / P[k] for k in s[:120]); dca = sh * P[s[-1]]
    cnt += 1; wins += lump > dca
w(f"- 일시금이 적립식보다 나았던 비율: {wins/cnt*100:.0f}% ({cnt}개 구간). 시장은 대체로 오르므로 일찍 투자할수록 유리하지만, 적립식은 고점 매수 후회를 줄인다.")

print("\n".join(out))
