#!/usr/bin/env python3
"""종목 분석 데이터 수집·계산기 (TradingAgents의 full-analysis 틀을 옮긴 것).

사용: python3 analysis/analyze.py TSLA [--benchmark SPY]
출력: analysis/reports/<TICKER>/<YYYY-MM-DD>/data.json, data.md

- 가격: Yahoo v8 chart (일봉 2년: 종목, 벤치마크, ^TNX, ^IRX, ^VIX)
- 재무: SEC EDGAR companyfacts (분기·연간 손익, 현금흐름, 재무상태) + submissions (최근 공시 목록)
- 계산: 수익률·변동성·낙폭·VaR/ES·베타·소르티노·칼마, 기술지표(RSI·MACD·이평·볼린저·ATR·ADX),
  밸류에이션 배수, DCF(CAPM 할인율 + 민감도 표)
표준 라이브러리만 사용. 숫자마다 출처와 기간을 함께 기록한다.
"""
import json, math, os, statistics as st, sys, urllib.request
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
UA_YH = "Mozilla/5.0 (X11; Linux x86_64) research-script"
UA_SEC = "PaperTradingResearch contact@example.com"   # SEC는 연락처 형식의 UA를 요구. 개인정보 대신 일반 값.


def get(url, ua):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


# ---------------- 가격 ----------------
def bars(sym, rng="2y"):
    j = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d", UA_YH)
    r = j["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    out = []
    for t, o, h, l, c, v in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"]):
        if None in (o, h, l, c):
            continue
        out.append({"d": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d"), "o": o, "h": h, "l": l, "c": c, "v": v or 0})
    return out, r["meta"]


def rets(c):
    return [c[i] / c[i - 1] - 1 for i in range(1, len(c))]


def mdd(c, d):
    peak, pi, best = c[0], 0, (0, 0, 0)
    for i, x in enumerate(c):
        if x > peak:
            peak, pi = x, i
        dd = x / peak - 1
        if dd < best[0]:
            best = (dd, pi, i)
    dd, a, b = best
    rec = next((d[k] for k in range(b, len(c)) if c[k] >= c[a]), None)
    return {"mdd_pct": round(dd * 100, 1), "peak": d[a], "trough": d[b], "recovered": rec}


def risk_stats(b, bm, rf_pct):
    c = [x["c"] for x in b][-253:]
    d = [x["d"] for x in b][-253:]
    r = rets(c)
    ann = (c[-1] / c[0]) ** (252 / len(r)) - 1
    vol = st.pstdev(r) * math.sqrt(252)
    vol20 = st.pstdev(r[-20:]) * math.sqrt(252)
    down = [min(0, x - rf_pct / 100 / 252) for x in r]
    dsd = math.sqrt(sum(x * x for x in down) / len(down)) * math.sqrt(252)
    srt = sorted(r)
    k = max(1, int(len(srt) * 0.05))
    var95, es95 = -srt[k - 1], -sum(srt[:k]) / k
    m = mdd(c, d)
    # 베타: 날짜 맞춰 정렬
    bmap = {x["d"]: x["c"] for x in bm}
    pairs = [(x["c"], bmap[x["d"]]) for x in b[-253:] if x["d"] in bmap]
    ra = rets([p[0] for p in pairs]); rb = rets([p[1] for p in pairs])
    mb = st.mean(rb); ma = st.mean(ra)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb)) / (len(ra) - 1)
    beta = cov / st.variance(rb)
    resid = [x - ma - beta * (y - mb) for x, y in zip(ra, rb)]
    se = math.sqrt(sum(e * e for e in resid) / (len(ra) - 2) / sum((y - mb) ** 2 for y in rb))
    corr = cov / (st.stdev(ra) * st.stdev(rb))
    big = sorted(zip(r, d[1:]), key=lambda x: abs(x[0]), reverse=True)[:5]
    return {
        "window": f"{d[0]} ~ {d[-1]} (일봉 {len(r)}개)",
        "ann_return_pct": round(ann * 100, 1), "vol_1y_pct": round(vol * 100, 1), "vol_20d_pct": round(vol20 * 100, 1),
        "sharpe": round((ann - rf_pct / 100) / vol, 2), "sortino": round((ann - rf_pct / 100) / dsd, 2) if dsd else None,
        "calmar": round(ann / abs(m["mdd_pct"] / 100), 2) if m["mdd_pct"] else None,
        "var95_1d_pct": round(var95 * 100, 2), "es95_1d_pct": round(es95 * 100, 2),
        "beta_vs_bm": round(beta, 2), "beta_se": round(se, 2), "corr_vs_bm": round(corr, 2),
        "max_drawdown": m, "largest_moves": [{"date": dd, "pct": round(x * 100, 1)} for x, dd in big],
    }


def window_returns(b):
    c = [x["c"] for x in b]; d = [x["d"] for x in b]
    out = {}
    for name, n in [("1주", 5), ("1개월", 21), ("3개월", 63), ("6개월", 126), ("1년", 252)]:
        if len(c) > n:
            out[name] = round((c[-1] / c[-1 - n] - 1) * 100, 1)
    y = d[-1][:4]
    i0 = max(i for i, x in enumerate(d) if x < y + "-01-01") if d[0] < y else 0
    out["연초 대비"] = round((c[-1] / c[i0] - 1) * 100, 1)
    return out


def ema(xs, n):
    k = 2 / (n + 1); e = [xs[0]]
    for x in xs[1:]:
        e.append(x * k + e[-1] * (1 - k))
    return e


def wilder(xs, n):
    out = [sum(xs[:n]) / n]
    for x in xs[n:]:
        out.append((out[-1] * (n - 1) + x) / n)
    return out


def technicals(b):
    c = [x["c"] for x in b]; h = [x["h"] for x in b]; l = [x["l"] for x in b]; d = [x["d"] for x in b]
    ch = rets(c)
    gain = wilder([max(0, x) for x in [c[i] - c[i - 1] for i in range(1, len(c))]], 14)
    loss = wilder([max(0, -x) for x in [c[i] - c[i - 1] for i in range(1, len(c))]], 14)
    rsi = [100 - 100 / (1 + g / lo) if lo else 100 for g, lo in zip(gain, loss)]
    macd = [a - b_ for a, b_ in zip(ema(c, 12), ema(c, 26))]
    sig = ema(macd, 9)
    sma = lambda n, i: sum(c[i - n + 1:i + 1]) / n
    ma50 = sma(50, len(c) - 1); ma200 = sma(200, len(c) - 1)
    bb_mid = sma(20, len(c) - 1); bb_sd = st.pstdev(c[-20:])
    tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    atr = wilder(tr, 14)
    # ADX
    pdm = [max(h[i] - h[i - 1], 0) if (h[i] - h[i - 1]) > (l[i - 1] - l[i]) else 0 for i in range(1, len(c))]
    ndm = [max(l[i - 1] - l[i], 0) if (l[i - 1] - l[i]) > (h[i] - h[i - 1]) else 0 for i in range(1, len(c))]
    trs, ps, ns = wilder(tr, 14), wilder(pdm, 14), wilder(ndm, 14)
    pdi = [100 * p / t for p, t in zip(ps, trs)]; ndi = [100 * n / t for n, t in zip(ns, trs)]
    dx = [100 * abs(p - n) / (p + n) if p + n else 0 for p, n in zip(pdi, ndi)]
    adx = wilder(dx, 14)
    # 교차(최근 1년)
    events = []
    for i in range(max(200, len(c) - 252), len(c)):
        a0, a1 = sma(50, i - 1) - sma(200, i - 1), sma(50, i) - sma(200, i)
        if a0 <= 0 < a1: events.append((d[i], "골든크로스(50일선이 200일선 위로)"))
        if a0 >= 0 > a1: events.append((d[i], "데드크로스(50일선이 200일선 아래로)"))
        p0, p1 = c[i - 1] - sma(200, i - 1), c[i] - sma(200, i)
        if p0 <= 0 < p1: events.append((d[i], "종가가 200일선 위로"))
        if p0 >= 0 > p1: events.append((d[i], "종가가 200일선 아래로"))
    off = len(c) - len(rsi)
    over = [(d[i + off], round(v, 1)) for i, v in enumerate(rsi) if i + off >= len(c) - 252 and (v >= 70 or v <= 30)]
    last252 = c[-252:]
    hi = max(range(len(last252)), key=lambda i: last252[i]); lo = min(range(len(last252)), key=lambda i: last252[i])
    return {
        "as_of": d[-1], "close": round(c[-1], 2),
        "ma50": round(ma50, 2), "ma200": round(ma200, 2),
        "vs_ma50_pct": round((c[-1] / ma50 - 1) * 100, 1), "vs_ma200_pct": round((c[-1] / ma200 - 1) * 100, 1),
        "rsi14": round(rsi[-1], 1), "rsi14_20d_ago": round(rsi[-21], 1),
        "macd": round(macd[-1], 2), "macd_signal": round(sig[-1], 2), "macd_hist": round(macd[-1] - sig[-1], 2),
        "bollinger": {"lower": round(bb_mid - 2 * bb_sd, 2), "mid": round(bb_mid, 2), "upper": round(bb_mid + 2 * bb_sd, 2)},
        "atr14": round(atr[-1], 2), "atr14_pct": round(atr[-1] / c[-1] * 100, 1),
        "adx14": round(adx[-1], 1), "plus_di": round(pdi[-1], 1), "minus_di": round(ndi[-1], 1),
        "high_52w": {"price": round(last252[hi], 2), "date": d[-252:][hi]},
        "low_52w": {"price": round(last252[lo], 2), "date": d[-252:][lo]},
        "crossings_1y": [{"date": a, "event": e} for a, e in events[-8:]],
        "rsi_extremes_1y_count": {"over70": sum(1 for _, v in over if v >= 70), "under30": sum(1 for _, v in over if v <= 30)},
        "rsi_extremes_recent": [{"date": a, "rsi": v} for a, v in over[-5:]],
        "avg_volume_20d": int(st.mean([x["v"] for x in b[-20:]])),
    }


# ---------------- SEC ----------------
def cik_of(ticker):
    t = get("https://www.sec.gov/files/company_tickers.json", UA_SEC)
    for v in t.values():
        if v["ticker"].upper() == ticker.upper():
            return str(v["cik_str"]).zfill(10), v["title"]
    raise SystemExit(f"SEC에서 {ticker}를 찾지 못함(미국 상장 보통주가 아니면 재무 섹션은 비움)")


FLOW = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "rnd": ["ResearchAndDevelopmentExpense"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "tax": ["IncomeTaxExpenseBenefit"],
    "pretax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "interest_paid": ["InterestPaidNet", "InterestPaid"],
}
INSTANT = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "st_investments": ["ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "debt_total": ["LongTermDebt", "DebtLongtermAndShorttermCombinedAmount", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"],
    "debt_current": ["DebtCurrent", "LongTermDebtCurrent"],
    "equity": ["StockholdersEquity"],
    "inventory": ["InventoryNet"],
    "total_assets": ["Assets"],
}


def days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def series(g, names, unit_pref=("USD", "USD/shares")):
    """후보 개념 중 가장 최근까지 보고된 것을 고른다(회사가 개념 이름을 바꾸는 경우 대비)."""
    best = (None, None, [])
    for n in names:
        if n in g:
            u = g[n]["units"]
            unit = next((x for x in unit_pref if x in u), list(u)[0])
            fs = [f for f in u[unit] if f.get("form") in ("10-Q", "10-K", "10-Q/A", "10-K/A")]
            if fs and (not best[2] or max(f["end"] for f in fs) > max(f["end"] for f in best[2])):
                best = (n, unit, fs)
    return best


def latest_by(facts, key):
    best = {}
    for f in facts:
        k = key(f)
        if k and (k not in best or f["filed"] > best[k]["filed"]):
            best[k] = f
    return best


def quarterly_flow(facts):
    q = latest_by([f for f in facts if "start" in f and 80 <= days(f["start"], f["end"]) <= 100], lambda f: f["end"])
    a = latest_by([f for f in facts if "start" in f and 350 <= days(f["start"], f["end"]) <= 380], lambda f: f["end"])
    ytd = latest_by([f for f in facts if "start" in f and 170 <= days(f["start"], f["end"]) <= 280], lambda f: (f["start"], f["end"]))
    out = {e: f["val"] for e, f in q.items()}
    # 현금흐름표처럼 누적(YTD)만 보고되는 항목: 연속 누적치 차이로 분기 값 계산
    by_start = {}
    for (s, e), f in ytd.items():
        by_start.setdefault(s, []).append((e, f["val"]))
    for s, lst in by_start.items():
        lst.sort()
        prev_e = None; prev_v = None
        for e, v in lst:
            if prev_e is None:
                # 첫 누적이 6개월이면 그 앞 분기(Q1)가 필요
                q1 = [val for end, val in out.items() if end < e and days(s, end) in range(80, 101)]
                if days(s, e) <= 200 and q1 and e not in out:
                    out[e] = v - q1[-1]
            elif e not in out:
                out[e] = v - prev_v
            prev_e, prev_v = e, v
    for e, f in a.items():          # Q4 = 연간 - (Q1~Q3)
        s = f["start"]
        ins = [out[x] for x in out if s < x < e and days(s, x) > 60]
        if e not in out and len(ins) == 3:
            out[e] = f["val"] - sum(ins)
    annual = {e: f["val"] for e, f in a.items()}
    return dict(sorted(out.items())), dict(sorted(annual.items()))


def financials(ticker):
    cik, title = cik_of(ticker)
    facts = get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", UA_SEC)
    g = facts["facts"].get("us-gaap", {})
    res = {"cik": cik, "name": title, "source": f"SEC EDGAR companyfacts CIK{cik}", "quarterly": {}, "annual": {}, "instant": {}, "concepts": {}}
    for k, names in FLOW.items():
        n, unit, fs = series(g, names)
        if not n:
            continue
        res["concepts"][k] = n
        qv, av = quarterly_flow(fs)
        res["quarterly"][k] = dict(list(qv.items())[-9:])
        res["annual"][k] = dict(list(av.items())[-5:])
    for k, names in INSTANT.items():
        n, unit, fs = series(g, names)
        if not n:
            continue
        res["concepts"][k] = n
        v = latest_by([f for f in fs if "start" not in f], lambda f: f["end"])
        res["instant"][k] = {e: f["val"] for e, f in sorted(v.items())[-5:]}
    sh = facts["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    if sh:
        last = max(sh, key=lambda f: f["end"])
        res["shares_outstanding"] = {"val": last["val"], "as_of": last["end"], "form": last.get("form")}
    sub = get(f"https://data.sec.gov/submissions/CIK{cik}.json", UA_SEC)
    r = sub["filings"]["recent"]
    keep = ("10-K", "10-Q", "8-K", "DEF 14A", "4", "SC 13G", "SC 13D", "S-3", "424B5")
    res["recent_filings"] = [
        {"form": r["form"][i], "filed": r["filingDate"][i], "report": r["reportDate"][i],
         "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{r['accessionNumber'][i].replace('-', '')}/{r['primaryDocument'][i]}",
         "items": r.get("items", [""] * len(r["form"]))[i]}
        for i in range(min(len(r["form"]), 300)) if r["form"][i] in keep][:25]
    res["sic"] = sub.get("sicDescription")
    res["fiscal_year_end"] = sub.get("fiscalYearEnd")
    return res


def ttm(qdict):
    ks = list(qdict)[-4:]
    return (sum(qdict[k] for k in ks), ks) if len(ks) == 4 else (None, ks)


# ---------------- DCF ----------------
def dcf(base_fcf, stages, tg, disc, net_debt, shares):
    flows, f = [], base_fcf
    for yrs, g in stages:
        for _ in range(yrs):
            f *= 1 + g / 100
            flows.append(f)
    pv = sum(x / (1 + disc / 100) ** (i + 1) for i, x in enumerate(flows))
    tv = flows[-1] * (1 + tg / 100) / (disc / 100 - tg / 100)
    pv_tv = tv / (1 + disc / 100) ** len(flows)
    ev = pv + pv_tv
    return {"ev": ev, "equity": ev - net_debt, "per_share": (ev - net_debt) / shares, "tv_share_of_ev_pct": round(pv_tv / ev * 100, 1)}


def implied_growth(base_fcf, tg, disc, net_debt, shares, price, years=10):
    lo, hi = -20.0, 80.0
    for _ in range(60):
        mid = (lo + hi) / 2
        v = dcf(base_fcf, [(years, mid)], tg, disc, net_debt, shares)["per_share"]
        lo, hi = (mid, hi) if v < price else (lo, mid)
    return round((lo + hi) / 2, 1)


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if not a:
        raise SystemExit(__doc__)
    tk = a[0].upper()
    bm_sym = sys.argv[sys.argv.index("--benchmark") + 1] if "--benchmark" in sys.argv else "SPY"
    b, meta = bars(tk); bm, _ = bars(bm_sym)
    tnx, _ = bars("^TNX", "1y"); irx, _ = bars("^IRX", "1y"); vix, _ = bars("^VIX", "1y")
    rf10, rf3m = tnx[-1]["c"], irx[-1]["c"]
    out = {"ticker": tk, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "price": {"last": round(b[-1]["c"], 2), "date": b[-1]["d"], "currency": meta.get("currency"), "exchange": meta.get("fullExchangeName"), "source": "Yahoo v8 chart 일봉"},
           "returns": window_returns(b), "benchmark": bm_sym, "benchmark_returns": window_returns(bm),
           "risk": risk_stats(b, bm, rf3m), "technicals": technicals(b),
           "macro": {"us10y_pct": round(rf10, 2), "us3m_pct": round(rf3m, 2), "curve_10y_3m_pp": round(rf10 - rf3m, 2), "vix": round(vix[-1]["c"], 1), "as_of": tnx[-1]["d"], "source": "Yahoo ^TNX ^IRX ^VIX"}}
    try:
        fin = financials(tk)
    except SystemExit as e:
        fin = {"error": str(e)}
    out["financials"] = fin
    if "quarterly" in fin:
        Q = fin["quarterly"]; I = fin["instant"]
        sh = fin.get("shares_outstanding", {}).get("val")
        px = out["price"]["last"]
        last_i = lambda k: list(I[k].values())[-1] if I.get(k) else 0
        cash = last_i("cash") + last_i("st_investments"); debt = last_i("debt_total") or last_i("debt_current")  # LongTermDebt는 유동분 포함 총액
        rev, rk = ttm(Q.get("revenue", {})); ni, _ = ttm(Q.get("net_income", {})); oi, _ = ttm(Q.get("operating_income", {}))
        ocf, _ = ttm(Q.get("ocf", {})); capex, _ = ttm(Q.get("capex", {}))
        fcf = ocf - capex if ocf is not None and capex is not None else None
        mcap = px * sh if sh else None
        v = {"ttm_quarters": rk, "market_cap": mcap, "cash_and_st_inv": cash, "debt": debt, "net_debt": debt - cash,
             "ttm_revenue": rev, "ttm_net_income": ni, "ttm_operating_income": oi, "ttm_fcf": fcf,
             "pe_ttm": round(mcap / ni, 1) if mcap and ni and ni > 0 else None,
             "ps_ttm": round(mcap / rev, 2) if mcap and rev else None,
             "ev_sales": round((mcap + debt - cash) / rev, 2) if mcap and rev else None,
             "ev_ebit": round((mcap + debt - cash) / oi, 1) if mcap and oi and oi > 0 else None,
             "fcf_yield_pct": round(fcf / mcap * 100, 2) if mcap and fcf is not None else None,
             "pb": round(mcap / last_i("equity"), 1) if mcap and last_i("equity") else None,
             "op_margin_ttm_pct": round(oi / rev * 100, 1) if oi is not None and rev else None,
             "note": "TTM = 최근 4개 분기 합(SEC 분기값, 누적치 차이로 계산한 분기 포함). 시가총액 = 최근 종가 × SEC 표지 주식 수."}
        # YoY 성장
        for k in ("revenue", "net_income", "operating_income"):
            q = Q.get(k, {}); ks = list(q)
            if len(ks) >= 5 and q[ks[-5]]:
                v[f"{k}_yoy_last_q_pct"] = round((q[ks[-1]] / q[ks[-5]] - 1) * 100, 1)
        # DCF
        beta = out["risk"]["beta_vs_bm"]
        erp = 5.0
        coe = rf10 + beta * erp
        cod = rf10 + 1.5
        w_e = mcap / (mcap + debt) if mcap else 1
        tax = 21.0
        wacc = w_e * coe + (1 - w_e) * cod * (1 - tax / 100)
        if fcf and fcf > 0 and sh:
            g1 = max(min(v.get("revenue_yoy_last_q_pct") or 10, 30), 0)
            base = dcf(fcf, [(5, g1), (5, g1 / 2)], 2.5, wacc, debt - cash, sh)
            grid = {}
            for dr in (wacc - 1, wacc, wacc + 1):
                grid[f"{dr:.1f}%"] = {f"g{tg}": round(dcf(fcf, [(5, g1), (5, g1 / 2)], tg, dr, debt - cash, sh)["per_share"], 1) for tg in (2.0, 2.5, 3.0)}
            v["dcf"] = {"inputs": {"base_fcf_ttm": fcf, "growth_1_5y_pct": g1, "growth_6_10y_pct": g1 / 2, "terminal_growth_pct": 2.5,
                                   "risk_free_pct": rf10, "beta": beta, "erp_pct": erp, "cost_of_equity_pct": round(coe, 2),
                                   "cost_of_debt_pct": cod, "tax_pct": tax, "wacc_pct": round(wacc, 2)},
                        "value_per_share": round(base["per_share"], 1), "tv_share_of_ev_pct": base["tv_share_of_ev_pct"],
                        "grid_value_per_share": grid,
                        "implied_10y_fcf_growth_pct": implied_growth(fcf, 2.5, wacc, debt - cash, sh, px),
                        "note": "성장률 1~5년 = 최근 분기 매출 YoY(0~30%로 제한), 6~10년 = 절반. 가정이 결과를 좌우하므로 범위로 읽을 것."}
        out["valuation"] = v
    day = out["price"]["date"]
    od = os.path.join(HERE, "reports", tk, day)
    os.makedirs(od, exist_ok=True)
    json.dump(out, open(os.path.join(od, "data.json"), "w"), ensure_ascii=False, indent=1)
    open(os.path.join(od, "data.md"), "w").write(to_md(out))
    print(os.path.join(od, "data.md"))


def fmt_b(x):
    return "-" if x is None else f"{x/1e9:,.2f}B"


def to_md(o):
    L = [f"# {o['ticker']} 데이터 시트 ({o['price']['date']} 종가 기준)", f"생성: {o['generated']} · 가격 {o['price']['last']} {o['price']['currency']} ({o['price']['source']})", ""]
    L += ["## 수익률(%)", "| 기간 | " + " | ".join(o["returns"]) + " |", "|" + "---|" * (len(o["returns"]) + 1),
          f"| {o['ticker']} | " + " | ".join(str(x) for x in o["returns"].values()) + " |",
          f"| {o['benchmark']} | " + " | ".join(str(o['benchmark_returns'].get(k, '-')) for k in o["returns"]) + " |", ""]
    r = o["risk"]
    L += ["## 위험 지표 (" + r["window"] + ")", "```", json.dumps(r, ensure_ascii=False, indent=1), "```", ""]
    L += ["## 기술 지표", "```", json.dumps(o["technicals"], ensure_ascii=False, indent=1), "```", ""]
    L += ["## 매크로", "```", json.dumps(o["macro"], ensure_ascii=False), "```", ""]
    f = o["financials"]
    if "quarterly" in f:
        L += [f"## 재무 ({f['source']}, {f.get('sic')})", "### 분기(백만 달러, EPS는 달러)"]
        ks = list(f["quarterly"].get("revenue", {}))
        L += ["| 항목 | " + " | ".join(ks) + " |", "|" + "---|" * (len(ks) + 1)]
        for k, q in f["quarterly"].items():
            L.append(f"| {k} | " + " | ".join(("-" if e not in q else (f"{q[e]:.2f}" if k == 'eps_diluted' else f"{q[e]/1e6:,.0f}")) for e in ks) + " |")
        L += ["", "### 연간(백만 달러)"]
        ks = list(f["annual"].get("revenue", {}))
        L += ["| 항목 | " + " | ".join(ks) + " |", "|" + "---|" * (len(ks) + 1)]
        for k, q in f["annual"].items():
            L.append(f"| {k} | " + " | ".join(("-" if e not in q else (f"{q[e]:.2f}" if k == 'eps_diluted' else f"{q[e]/1e6:,.0f}")) for e in ks) + " |")
        L += ["", "### 재무상태(시점)", "```", json.dumps(f["instant"], ensure_ascii=False, indent=1), "```",
              f"주식 수: {f.get('shares_outstanding')}", "", "### 최근 공시"]
        L += [f"- {x['filed']} {x['form']} {x['items'] or ''} {x['url']}" for x in f["recent_filings"]]
    else:
        L += ["## 재무", f.get("error", "없음")]
    if "valuation" in o:
        L += ["", "## 밸류에이션", "```", json.dumps(o["valuation"], ensure_ascii=False, indent=1, default=str), "```"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
