#!/usr/bin/env python3
"""피보나치 되돌림(23.6·38.2·50·61.8·78.6%)이 통계적으로 특별한 지점인지 검증.

방법
1) 지그재그로 상승 구간 A(저점)→B(고점)를 찾는다(종가 기준, 전환 폭 5%·10%).
2) 고점 B 이후 가격이 되돌림 L(구간 크기 대비 비율)에 처음 닿았을 때,
   'L+10%p 더 내려가기 전에 B를 다시 넘는가'(=그 지점에서 반등 성공)를 센다.
3) L을 0.20~0.80까지 0.02 간격으로 바꿔 반등 확률을 비교한다.
   피보나치 비율이 특별하다면 그 근처에서만 반등 확률이 튀어야 한다.
4) 하락 구간(고점→저점 후 반등 저항)도 같은 방법으로 본다.
실행: python3 history/fibonacci_test.py > history/fibonacci_results.md
"""
import csv, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
FIB = [0.236, 0.382, 0.5, 0.618, 0.786]


def load(n):
    with open(os.path.join(HERE, "data", f"{n}.csv")) as f:
        return [float(r["close"]) for r in csv.DictReader(f)]


def zigzag(p, th):
    """전환점 목록 [(인덱스, 'H'|'L')]."""
    piv = []; trend = 0; ext_i = 0
    for i in range(1, len(p)):
        if trend == 0:
            if p[i] >= p[0] * (1 + th): trend = 1; piv.append((0, "L")); ext_i = i
            elif p[i] <= p[0] * (1 - th): trend = -1; piv.append((0, "H")); ext_i = i
            continue
        if trend == 1:
            if p[i] > p[ext_i]: ext_i = i
            elif p[i] <= p[ext_i] * (1 - th): piv.append((ext_i, "H")); trend = -1; ext_i = i
        else:
            if p[i] < p[ext_i]: ext_i = i
            elif p[i] >= p[ext_i] * (1 + th): piv.append((ext_i, "L")); trend = 1; ext_i = i
    return piv


def bounce_table(p, piv, up=True):
    grid = [round(0.20 + 0.02 * k, 2) for k in range(31)]
    hit = {L: 0 for L in grid}; ok = {L: 0 for L in grid}
    for (a, ta), (b, tb) in zip(piv, piv[1:]):
        if up and not (ta == "L" and tb == "H"): continue
        if not up and not (ta == "H" and tb == "L"): continue
        A, B = p[a], p[b]; size = abs(B - A)
        if size == 0: continue
        for L in grid:
            lvl = B - L * size if up else B + L * size
            stop = B - (L + 0.10) * size if up else B + (L + 0.10) * size
            touched = False
            for j in range(b + 1, len(p)):
                x = p[j]
                if not touched:
                    if (x <= lvl if up else x >= lvl): touched = True; hit[L] += 1
                    elif (x > B if up else x < B): break   # 닿기 전에 신고점/신저점 → 해당 없음
                    continue
                if (x > B if up else x < B): ok[L] += 1; break
                if (x <= stop if up else x >= stop): break
    return grid, hit, ok


def near_fib(L):
    return min(abs(L - f) for f in FIB) <= 0.011


out = []; w = out.append
w("# 피보나치 되돌림 검증 결과\n")
w("질문: 가격이 피보나치 비율(23.6·38.2·50·61.8·78.6%)만큼 되돌렸을 때, 다른 비율보다 반등(또는 저항)이 더 잘 일어나는가?\n")
w("'반등 성공' = 되돌림 L에 처음 닿은 뒤, L+10%p만큼 더 밀리기 전에 직전 고점(하락 구간이면 저점)을 다시 넘음.\n")
summary = []
for name in ("spx", "ndx", "qld"):
    p = load(name)
    for th in (0.05, 0.10):
        piv = zigzag(p, th)
        for up in (True, False):
            grid, hit, ok = bounce_table(p, piv, up)
            fib_h = sum(hit[L] for L in grid if near_fib(L)); fib_o = sum(ok[L] for L in grid if near_fib(L))
            oth_h = sum(hit[L] for L in grid if not near_fib(L)); oth_o = sum(ok[L] for L in grid if not near_fib(L))
            pf = fib_o / fib_h if fib_h else float("nan"); po = oth_o / oth_h if oth_h else float("nan")
            # 두 비율 차이의 근사 z값(같은 구간을 여러 L에서 세므로 실제 유의성은 이보다 더 약함)
            pp = (fib_o + oth_o) / (fib_h + oth_h)
            se = math.sqrt(pp * (1 - pp) * (1 / fib_h + 1 / oth_h)) if fib_h and oth_h else float("nan")
            z = (pf - po) / se if se else float("nan")
            legs = sum(1 for (a, ta), (b, tb) in zip(piv, piv[1:]) if (ta, tb) == (("L", "H") if up else ("H", "L")))
            summary.append((name.upper(), f"{th*100:.0f}%", "상승 후 되돌림(지지)" if up else "하락 후 반등(저항)", legs, pf, po, z))
            if name == "spx" and th == 0.05 and up:
                w("\n## S&P 500, 전환 폭 5%, 상승 구간 되돌림 — 비율별 반등 성공률\n\n| 되돌림 | 닿은 횟수 | 반등 성공률 | 피보나치? |\n|---|---|---|---|")
                for L in grid:
                    if hit[L]: w(f"| {L*100:.0f}% | {hit[L]} | {ok[L]/hit[L]*100:.0f}% | {f"◀ {min(FIB, key=lambda f: abs(L-f))*100:.1f}%" if near_fib(L) else ''} |")
w("\n## 요약 — 피보나치 근처(±1%p) vs 그 밖의 비율\n\n| 자산 | 전환 폭 | 구간 | 구간 수 | 피보나치 근처 성공률 | 그 밖 성공률 | 차이의 z값 |\n|---|---|---|---|---|---|---|")
for n, th, kind, legs, pf, po, z in summary:
    w(f"| {n} | {th} | {kind} | {legs} | {pf*100:.0f}% | {po*100:.0f}% | {z:+.2f} |")
w("\n- z값이 ±2를 넘어야 '우연이 아닐 가능성이 높다(약 95%)'고 본다. 같은 구간을 여러 비율에서 중복으로 세기 때문에, 실제 유의성은 표의 z값보다 더 약하다.")

# ───── 검증 2: 실제 반전 지점이 피보나치 비율에 몰리는가 ─────
w("\n## 검증 2 — 실제로 되돌림이 끝난 지점의 분포\n")
w("지그재그로 찾은 '상승 A→B 후 하락 B→C'에서 되돌림 비율 r=(B−C)/(B−A)를 모은다(하락 후 반등도 같은 방식).")
w("피보나치 비율 ±1.5%p 안에 들어간 비율을, 같은 폭의 '가짜 기준'(피보나치 비율을 ±5%p 옮긴 값) 안에 들어간 비율과 비교한다.\n")
w("| 자산 | 전환 폭 | 되돌림 수 | 피보나치 ±1.5%p 안 | 가짜 기준(±5%p 이동) 안 평균 | 판정 |\n|---|---|---|---|---|---|")
def frac(rs, levels, tol=0.015):
    return sum(1 for r in rs if any(abs(r - f) <= tol for f in levels)) / len(rs)
for name in ("spx", "ndx", "qld"):
    p = load(name)
    for th in (0.03, 0.05, 0.10):
        piv = zigzag(p, th); rs = []
        for (a, _), (b, _), (c, _) in zip(piv, piv[1:], piv[2:]):
            leg = abs(p[b] - p[a])
            if leg: rs.append(abs(p[b] - p[c]) / leg)
        rs = [r for r in rs if r <= 1.0]
        if len(rs) < 20: continue
        f0 = frac(rs, FIB)
        fakes = [frac(rs, [f + d for f in FIB]) for d in (-0.05, -0.03, 0.03, 0.05)]
        fm = sum(fakes) / len(fakes)
        verdict = "차이 없음" if abs(f0 - fm) < 2 * math.sqrt(fm * (1 - fm) / len(rs)) else ("피보나치에 몰림" if f0 > fm else "피보나치를 피함")
        w(f"| {name.upper()} | {th*100:.0f}% | {len(rs)} | {f0*100:.1f}% | {fm*100:.1f}% | {verdict} |")
w("\n- 판정 기준: 차이가 표준오차의 2배를 넘으면 의미 있는 차이로 본다.")
print("\n".join(out))
