#!/usr/bin/env python3
"""QLD(나스닥100 일간 2배) $1,000 운용 규칙 연구 — 표준 라이브러리만 사용.

QLD 실제 자료는 2006-06~. 그 이전은 나스닥100(^NDX)으로 합성:
  일간 수익 = 2 × (NDX 수익 + 배당 0.8%/252) − (3개월 금리 + 0.5%)/252 − 보수 0.95%/252
  검증: 2006-06~2026-12 합성 연 23.50% vs 실제 QLD 23.40%.
현금은 3개월 국채 금리, 매매 비용 편도 0.3%(costs.json과 동일).
실행: python3 history/qld_study.py > history/qld_study_results.md
"""
import csv, math, os, random, statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
COST = 0.003


def L(n):
    with open(os.path.join(HERE, "data", f"{n}.csv")) as f:
        return {r["date"]: float(r["close"]) for r in csv.DictReader(f)}


ndx, qld_real, irx = L("ndx"), L("qld"), L("irx")
D = sorted(ndx)
N = len(D)
r1 = [0.0] + [ndx[D[i]] / ndx[D[i - 1]] - 1 + 0.008 / 252 for i in range(1, N)]  # 1배(QQQ 근사)
cash = [irx.get(D[i], 3.0) / 100 / 252 for i in range(N)]
r2 = [0.0] + [2 * r1[i] - cash[i] - 0.005 / 252 - 0.0095 / 252 for i in range(1, N)]
# 실제 QLD가 있는 날은 실제 수익률 사용
for i in range(1, N):
    a, b = D[i - 1], D[i]
    if a in qld_real and b in qld_real:
        r2[i] = qld_real[b] / qld_real[a] - 1
idx1 = [1.0]; idx2 = [1.0]
for i in range(1, N):
    idx1.append(idx1[-1] * (1 + r1[i])); idx2.append(idx2[-1] * (1 + r2[i]))


def sma(x, n):
    out = [None] * len(x); s = 0
    for i, v in enumerate(x):
        s += v
        if i >= n: s -= x[i - n]
        if i >= n - 1: out[i] = s / n
    return out


ma200 = sma(idx1, 200)
vol20 = [None] * N; vol60 = [None] * N
for i in range(61, N):
    vol20[i] = st.pstdev(r2[i - 19:i + 1]) * math.sqrt(252)
    vol60[i] = st.pstdev(r2[i - 59:i + 1]) * math.sqrt(252)

out = []; w = out.append
pct = lambda x, d=1: f"{x*100:+.{d}f}%"

# ───────── 1. 통계 특성 ─────────
w("# QLD $1,000 운용 규칙 연구 결과\n")
w(f"- 기간 {D[0]} ~ {D[-1]} ({N:,}거래일). 2006-06 이전은 나스닥100으로 만든 합성 QLD.\n")
w("## 1. 통계로 본 QLD의 성격\n")
def stats(r):
    r = r[1:]; m = st.mean(r); s = st.pstdev(r)
    sk = sum((x - m) ** 3 for x in r) / len(r) / s ** 3
    ku = sum((x - m) ** 4 for x in r) / len(r) / s ** 4 - 3
    g = math.exp(sum(math.log(1 + x) for x in r) / len(r)) - 1
    return m * 252, s * math.sqrt(252), sk, ku, (1 + g) ** 252 - 1
w("| 항목 | 나스닥100(1배) | QLD(2배) |\n|---|---|---|")
s1, s2 = stats(r1), stats(r2)
for k, lab in enumerate(["산술 평균(연)", "변동성(연)", "왜도(음수=급락 쏠림)", "초과 첨도(0=정규분포)", "실제 복리 수익(연)"]):
    f = (lambda v: f"{v:.2f}") if k in (2, 3) else pct
    w(f"| {lab} | {f(s1[k])} | {f(s2[k])} |")
mu, sg = s1[0], s1[1]; rf = st.mean(cash[1:]) * 252
drag = 2 * mu - rf - 0.0145 - (2 * sg) ** 2 / 2
w(f"\n- **변동성 손실(volatility drag)**: 복리 수익 ≈ 산술 평균 − 변동성²/2. 2배 레버리지는 변동성²이 4배가 된다. 이론 근사치 연 {pct(drag)}, 실제 {pct(s2[4])}.")
kelly = (mu - rf) / sg ** 2
w(f"- **켈리 기준**(장기 복리를 최대로 하는 레버리지) = (평균 − 무위험) / 분산 = **{kelly:.2f}배**. 2배는 켈리에 가깝다 → 수익은 최대 근처지만 낙폭이 극단적이다. 실무에선 켈리의 절반(약 {kelly/2:.1f}배)을 권한다.")
w(f"- **두꺼운 꼬리**: 초과 첨도 {s2[3]:.1f} → 정규분포라면 수천 년에 한 번일 하루 급락이 몇 년마다 온다. 평균·표준편차만으로 위험을 재면 과소평가한다.")
worst = sorted(range(1, N), key=lambda i: r2[i])[:5]
w("- QLD 최악의 날: " + ", ".join(f"{D[i]} {pct(r2[i])}" for i in worst))
# 같은 지수 수익, 다른 경로
w("- **경로 의존성**: 지수가 +10%, −10%를 번갈아 하면 2일 뒤 지수 −1%, 2배 ETF −4%. 등락만 반복하는 횡보장에서 레버리지 ETF는 녹는다.\n")

# ───────── 2. 전략 ─────────
def run(weight_fn, start=1, end=N, band=0.10, name="", every=1):
    """weight_fn(i, cur_w) → 목표 QLD 비중. |목표−현재| > band 일 때만 리밸런싱."""
    q = 0.0; c = 1000.0; vals = []; trades = 0; peak = 1000; mdd = 0
    wgt = weight_fn(start - 1, 0.0)
    q = 1000 * wgt; c = 1000 - q; q *= 1 - COST
    for i in range(start, end):
        q *= 1 + r2[i]; c *= 1 + cash[i]
        v = q + c; cur = q / v if v else 0
        tgt = weight_fn(i, cur)
        if every > 1 and (i - start) % every: tgt = None
        if tgt is not None and abs(tgt - cur) > band - 1e-9:
            trade = abs(tgt - cur) * v; q = tgt * v - (trade * COST if tgt > cur else 0); c = v - tgt * v - (trade * COST if tgt <= cur else 0)
            trades += 1
        v = q + c; vals.append(v); peak = max(peak, v); mdd = min(mdd, v / peak - 1)
    yrs = (end - start) / 252
    return {"name": name, "cagr": (vals[-1] / 1000) ** (1 / yrs) - 1, "mdd": mdd, "final": vals[-1], "trades": trades, "yrs": yrs, "vals": vals}


def trend_ok(i, buf=0.0, st_={}):
    """나스닥100이 200일선 위인가 (buf: 위·아래 완충, 잦은 매매 방지)."""
    if ma200[i] is None: return True
    prev = st_.get("v", True)
    if prev and idx1[i] < ma200[i] * (1 - buf): st_["v"] = False
    elif not prev and idx1[i] > ma200[i] * (1 + buf): st_["v"] = True
    return st_.get("v", True)


def make(kind, **k):
    state = {}
    def f(i, cur):
        if kind == "hold": return 1.0 if cur == 0 else cur
        if kind == "fixed": return k["w"]
        if kind == "trend":
            return k["hi"] if trend_ok(i, k.get("buf", 0.03), state) else k["lo"]
        if kind == "vol":
            v = (vol60[i] if k.get("lb") == 60 else vol20[i]) or 0.5; base = min(1.0, k["target"] / v)
            if "trend" in k: base = base if trend_ok(i, 0.03, state) else base * k["trend"]
            return round(base * 10) / 10 * k.get("cap", 1.0)
        if kind == "ladder":
            pk = state.get("pk", idx2[i]); pk = max(pk, idx2[i]); state["pk"] = pk
            dd = idx2[i] / pk - 1; tgt = k["base"]
            for lvl, add in k["steps"]:
                if dd <= lvl: tgt = add
            return tgt
    return f


STRATS = [
    ("A. QLD 100% 계속 보유", lambda: make("hold"), 1.0),
    ("B. QQQ(1배) 100% 보유 — 비교 기준", None, None),
    ("C. QLD 50% / 현금 50% 고정 (±10%p 벗어나면 맞춤)", lambda: make("fixed", w=0.5), 0.10),
    ("D. QLD 30% / 현금 70% 고정 (±10%p)", lambda: make("fixed", w=0.3), 0.10),
    ("E. QLD 70% / 현금 30% 고정 (±10%p)", lambda: make("fixed", w=0.7), 0.10),
    ("F. 추세: 나스닥100 200일선 위 100% / 아래 0% (완충 3%)", lambda: make("trend", hi=1.0, lo=0.0), 0.10),
    ("G. 추세+고정: 200일선 위 60% / 아래 10% (완충 3%, ±10%p)", lambda: make("trend", hi=0.6, lo=0.1), 0.10),
    ("H. 변동성 맞춤: 목표 변동성 25% ÷ 최근 20일 변동성", lambda: make("vol", target=0.25), 0.15),
    ("I. 변동성 맞춤 + 추세(200일선 아래 0%)", lambda: make("vol", target=0.25, trend=0.0), 0.15),
    ("J. 물타기 사다리: 평소 40%, 고점 대비 -25%·-40%·-55%면 60·80·100%", lambda: make("ladder", base=0.4, steps=[(-0.25, 0.6), (-0.40, 0.8), (-0.55, 1.0)]), 0.10),
]


def bench(start, end):
    v = 1000; vals = []; pk = 1000; m = 0
    for i in range(start, end):
        v *= 1 + r1[i]; vals.append(v); pk = max(pk, v); m = min(m, v / pk - 1)
    yrs = (end - start) / 252
    return {"cagr": (v / 1000) ** (1 / yrs) - 1, "mdd": m, "final": v, "trades": 1, "vals": vals}


def recovery(vals):
    """최대낙폭 이후 전고점 회복까지 걸린 기간(년). 미회복이면 None."""
    pk = vals[0]; pk_i = 0; worst = 0; wi = (0, 0)
    for i, v in enumerate(vals):
        if v > pk: pk = v; pk_i = i
        if v / pk - 1 < worst: worst = v / pk - 1; wi = (pk_i, i)
    pv = vals[wi[0]]
    for j in range(wi[1], len(vals)):
        if vals[j] >= pv: return (j - wi[0]) / 252
    return None


def table(title, start, end):
    w(f"\n### {title}\n\n| 전략 | 연평균 | 최대낙폭 | 고점 회복 기간 | $1,000 → | 매매 횟수 |\n|---|---|---|---|---|---|")
    res = {}
    for name, mk, band in STRATS:
        r = bench(start, end) if mk is None else run(mk(), start, end, band, name)
        rc = recovery(r["vals"])
        w(f"| {name} | {pct(r['cagr'])} | {pct(r['mdd'])} | {f'{rc:.1f}년' if rc else '미회복'} | ${r['final']:,.0f} | {r['trades']} |")
        res[name] = r
    return res


i85 = 201
i00 = D.index(next(d for d in D if d >= "2000-03-10"))
i06 = D.index(next(d for d in D if d >= "2006-06-21"))
i21 = D.index(next(d for d in D if d >= "2021-11-19"))
w("## 2. 전략 비교 ($1,000 시작, 비용·현금 이자 반영)")
full = table(f"전체 기간 ({D[i85]} ~ )", i85, N)
table("최악의 시점에 시작: 닷컴 고점 2000-03-10 ~ ", i00, N)
table("실제 QLD 존재 기간: 2006-06-21 ~ ", i06, N)
table("최근 약세장: 2021-11-19(나스닥 고점) ~ ", i21, N)


# ───────── 2-1. 민감도(과적합 점검) ─────────
w("\n## 2-1. 민감도 점검 — 숫자를 바꿔도 결과가 비슷한가\n\n| 변형 | 전체 연평균 | 전체 최대낙폭 | 2000~ 연평균 | 2000~ 최대낙폭 |\n|---|---|---|---|---|")
VAR = [
    ("H 목표 변동성 20%", lambda: make("vol", target=0.20), 0.15, 1),
    ("H 목표 변동성 25% (기본)", lambda: make("vol", target=0.25), 0.15, 1),
    ("H 목표 변동성 30%", lambda: make("vol", target=0.30), 0.15, 1),
    ("H 25%, 변동성 60일 기준", lambda: make("vol", target=0.25, lb=60), 0.15, 1),
    ("H 25%, 주 1회만 점검(5거래일마다)", lambda: make("vol", target=0.25), 0.15, 5),
    ("H 25%, 주 1회 점검, 리밸런싱 폭 ±20%p", lambda: make("vol", target=0.25), 0.20, 5),
    ("I 변동성 25% + 200일선 아래 0%", lambda: make("vol", target=0.25, trend=0.0), 0.15, 1),
    ("I' 변동성 25% + 200일선 아래 절반", lambda: make("vol", target=0.25, trend=0.5), 0.15, 1),
    ("I' 위와 같음, 주 1회 점검", lambda: make("vol", target=0.25, trend=0.5), 0.15, 5),
    ("I 변동성 20% + 200일선 아래 0%", lambda: make("vol", target=0.20, trend=0.0), 0.15, 1),
    ("I 변동성 30% + 200일선 아래 0%", lambda: make("vol", target=0.30, trend=0.0), 0.15, 1),
]
for name, mk, band, ev in VAR:
    a = run(mk(), i85, N, band, every=ev); b = run(mk(), i00, N, band, every=ev)
    w(f"| {name} | {pct(a['cagr'])} | {pct(a['mdd'])} | {pct(b['cagr'])} | {pct(b['mdd'])} |")

# ───────── 3. 5년 보유 롤링 ─────────
w("\n## 3. 아무 날에나 시작해 5년 보유했을 때 (1986~, 매달 시작점)\n\n| 전략 | 5년 뒤 손실 확률 | 5년 중 -50% 이상 낙폭을 겪을 확률 | 5년 연평균 중앙값 | 최악 5년 |\n|---|---|---|---|---|")
starts = list(range(i85, N - 1260, 21))
for name, mk, band in STRATS:
    if mk is None:
        rs = [bench(s, s + 1260) for s in starts]
    else:
        rs = [run(mk(), s, s + 1260, band) for s in starts]
    loss = sum(r["final"] < 1000 for r in rs) / len(rs); big = sum(r["mdd"] <= -0.5 for r in rs) / len(rs)
    w(f"| {name} | {loss*100:.0f}% | {big*100:.0f}% | {pct(st.median(r['cagr'] for r in rs))} | {pct(min(r['cagr'] for r in rs))} |")

# ───────── 4. 블록 부트스트랩 ─────────
w("\n## 4. 블록 부트스트랩 — 과거 1년 단위 구간을 무작위로 이어 붙인 10년 시나리오\n")
w("과거 한 번의 역사에 과적합되지 않았는지 확인한다(같은 해의 순서는 유지하고 해들의 순서를 섞는다).\n\n| 전략 | 10년 뒤 $1,000 미만 확률 | 중앙값 | 하위 5% | 상위 5% |\n|---|---|---|---|---|")
random.seed(42)
blocks = list(range(i85, N - 252, 21))
saved = (r1[:], r2[:], cash[:], idx1[:], idx2[:], ma200[:], vol20[:])
paths = []
for _ in range(600):
    seq = []
    for _ in range(10):
        b = random.choice(blocks); seq.extend(range(b, b + 252))
    paths.append(seq)
def remap(seq):
    global r1, r2, cash, idx1, idx2, ma200, vol20, N
    o1, o2, oc = saved[0], saved[1], saved[2]
    pre = list(range(i85 - 200, i85))  # 첫 200일선 계산용 실제 과거
    allx = pre + seq
    r1 = [o1[j] for j in allx]; r2 = [o2[j] for j in allx]; cash = [oc[j] for j in allx]
    idx1 = [1.0]; idx2 = [1.0]
    for i in range(1, len(allx)):
        idx1.append(idx1[-1] * (1 + r1[i])); idx2.append(idx2[-1] * (1 + r2[i]))
    ma200 = sma(idx1, 200)
    vol20 = [None] * len(allx)
    for i in range(21, len(allx)): vol20[i] = st.pstdev(r2[i - 19:i + 1]) * math.sqrt(252)
    N = len(allx); return 200
boot = {n: [] for n, _, _ in STRATS}
for seq in paths:
    s0 = remap(seq)
    for name, mk, band in STRATS:
        r = bench(s0, N) if mk is None else run(mk(), s0, N, band)
        boot[name].append(r["final"])
for name, _, _ in STRATS:
    f = sorted(boot[name]); n = len(f)
    w(f"| {name} | {sum(x<1000 for x in f)/n*100:.0f}% | ${st.median(f):,.0f} | ${f[int(n*0.05)]:,.0f} | ${f[int(n*0.95)]:,.0f} |")
w(f"\n(경로 {len(boot[STRATS[0][0]])}개)")
print("\n".join(out))
