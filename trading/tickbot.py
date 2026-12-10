#!/usr/bin/env python3
"""초 단위 가격 수신 + 가상 체결 기록 봇 (모의투자, 실제 주문 없음).

- 장중(뉴욕 9:30~16:00) 매 INTERVAL초마다 Yahoo Finance에서 현재가를 받는다.
- rules.json(Claude가 작성)을 매 루프마다 다시 읽어 대기 주문·손절·익절·진입 조건을 적용한다.
- 체결은 받은 현재가로 처리하고 trades.csv / portfolio.json 에 기록한다.
  portfolio.json 은 봇만 쓴다. Claude는 rules.json 만 고친다.
- 가격 기록: ticks/YYYY-MM-DD.csv (git에는 올리지 않음), 1분 요약: minute/YYYY-MM-DD.csv

사용법:
  python3 tickbot.py                # 실시간
  python3 tickbot.py --simulate     # 네트워크 없이 가짜 가격으로 로직 점검
"""
import argparse, csv, json, os, random, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

from newswatch import NewsWatch

ET = ZoneInfo("America/New_York")
BASE = os.path.dirname(os.path.abspath(__file__))
P = lambda *a: os.path.join(BASE, *a)
MAX_POSITION_PCT = 0.30  # 한 종목 최대 비중
MIN_CASH_PCT = 0.20      # 최소 현금 비중


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def append_csv(path, header, row):
    new = not os.path.exists(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(header)
        w.writerow(row)


# ---------------- 가격 ----------------
def yahoo_price(sym):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1m&range=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=5) as r:
        meta = json.load(r)["chart"]["result"][0]["meta"]
    return float(meta["regularMarketPrice"])


class Feed:
    def __init__(self, simulate):
        self.simulate = simulate
        self.sim = {}
        self.pool = ThreadPoolExecutor(max_workers=8)
        self.backoff = 0

    def prices(self, syms):
        if self.simulate:
            for s in syms:
                p = self.sim.get(s, 100.0)
                self.sim[s] = round(p * (1 + random.gauss(0, 0.004)), 4)
            return dict(self.sim)
        out = {}
        futs = {s: self.pool.submit(yahoo_price, s) for s in syms}
        for s, f in futs.items():
            try:
                out[s] = f.result()
            except Exception as e:  # 429 등 → 잠시 쉬기
                self.backoff = min(max(self.backoff * 2, 2), 60)
                log(f"가격 실패 {s}: {e} (대기 {self.backoff}s)")
        if len(out) == len(syms):
            self.backoff = 0
        return out


# ---------------- 체결 ----------------
def log(msg):
    line = f"{datetime.now(ET):%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    append_csv(P("live", "logs", f"{datetime.now(ET):%Y-%m-%d}.log.csv"), ["log"], [line])


def equity(pf, px):
    return pf["cash"] + sum(p["shares"] * px.get(p["symbol"], p["avg_price"]) for p in pf["positions"])


def find_pos(pf, sym):
    return next((p for p in pf["positions"] if p["symbol"] == sym), None)


def costs():
    c = load(P("costs.json"), {})
    return c.get("commission_pct", 0.0) / 100, c.get("slippage_pct", 0.0) / 100


def fill(pf, sym, side, price, usd=None, shares=None, reason="", rule_id=""):
    """실전 대비: 호가 차이(슬리피지)만큼 불리하게 체결하고 수수료를 현금에서 뺀다.
    평단(avg_price)에는 매수 수수료를 포함(세금 계산의 취득가액과 같은 방식)."""
    now = datetime.now(ET)
    pos = find_pos(pf, sym)
    comm, slip = costs()
    quote = price
    if side == "buy":
        price = round(quote * (1 + slip), 4)
        usd = min(usd, pf["cash"])
        if usd < 1:
            return False
        sh = round(usd / (1 + comm) / price, 6)
        fee = round(sh * price * comm, 4)
        cost_per_share = (sh * price + fee) / sh
        if pos:
            tot = pos["shares"] + sh
            pos["avg_price"] = round((pos["avg_price"] * pos["shares"] + cost_per_share * sh) / tot, 4)
            pos["shares"] = tot
        else:
            pos = {"symbol": sym, "shares": sh, "avg_price": round(cost_per_share, 4), "opened": now.isoformat(timespec="seconds")}
            pf["positions"].append(pos)
        pf["cash"] = round(pf["cash"] - sh * price - fee, 4)
    else:
        if not pos:
            return False
        price = round(quote * (1 - slip), 4)
        sh = pos["shares"] if shares is None else min(shares, pos["shares"])
        fee = round(sh * price * comm, 4)
        pnl = (price - pos["avg_price"]) * sh - fee
        pf["realized_pnl"] = round(pf.get("realized_pnl", 0) + pnl, 4)
        pf["cash"] = round(pf["cash"] + sh * price - fee, 4)
        pos["shares"] = round(pos["shares"] - sh, 6)
        if pos["shares"] <= 1e-6:
            pf["positions"].remove(pos)
        reason = f"{reason} (실현손익 수수료 포함 {pnl:+.2f}$)"
    pf["fees_paid"] = round(pf.get("fees_paid", 0) + fee, 4)
    pf["trade_count"] = pf.get("trade_count", 0) + 1
    pf.setdefault("traded_today", {}).setdefault(now.strftime("%Y-%m-%d"), []).append(f"{sym}:{side}")
    append_csv(P("trades.csv"),
               ["datetime_et", "symbol", "side", "shares", "price", "amount_usd", "reason", "price_source"],
               [now.isoformat(timespec="seconds"), sym, side, sh, price, round(sh * price, 2),
                f"[{rule_id}] {reason} | 시세 {quote}, 슬리피지 {slip*100:.2f}%, 수수료 ${fee:.2f}",
                "yahoo chart (tickbot)"])
    log(f"체결 {side} {sym} {sh}주 @ {price} (시세 {quote}, 수수료 ${fee:.2f}) — {reason}")
    return True


def round_trips_today(pf, sym):
    today = datetime.now(ET).strftime("%Y-%m-%d")
    return pf.get("traded_today", {}).get(today, []).count(f"{sym}:sell")


def stopped_recently(sym, days=7):
    """lessons 📚2: 손절(STOP) 매도 후 5거래일(달력 7일) 동안 같은 종목 재진입 금지."""
    try:
        with open(P("trades.csv")) as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        return False
    cutoff = (datetime.now(ET) - timedelta(days=days)).isoformat()
    return any(r.get("symbol") == sym and r.get("side") == "sell" and "[STOP]" in (r.get("reason") or "")
               and (r.get("datetime_et") or "") >= cutoff[:19] for r in rows)


def apply_rules(pf, rules, px, state, news=None):
    eq = equity(pf, px)
    risk_off = bool(news and news.risk_off())
    # 1) 대기 주문 (장 시작 후 첫 가격으로 체결)
    for o in rules.get("pending_orders", []):
        if o.get("done") or o["id"] in state["done"]:
            continue
        today = datetime.now(ET).strftime("%Y-%m-%d")
        if o.get("execute_on", today) > today or o["symbol"] not in px:
            continue
        price = px[o["symbol"]]
        lim = o.get("limit_price")
        if lim and ((o["side"] == "buy" and price > lim) or (o["side"] == "sell" and price < lim)):
            continue
        ok = False
        if o["side"] == "buy" and risk_off:
            continue  # 거시 악재 뉴스 직후 15분은 신규 매수 보류
        if o["side"] == "buy":
            usd = min(o["notional_usd"], MAX_POSITION_PCT * eq, pf["cash"] - MIN_CASH_PCT * eq)
            ok = fill(pf, o["symbol"], "buy", price, usd=usd, reason=o.get("thesis", ""), rule_id=o["id"])
        else:
            ok = fill(pf, o["symbol"], "sell", price, shares=o.get("shares"), reason=o.get("thesis", ""), rule_id=o["id"])
        state["done"].add(o["id"])
        if ok:
            pos = find_pos(pf, o["symbol"])
            if pos:  # 손절/익절가 설정
                if "stop_loss_pct" in o:
                    pos["stop_price"] = round(pos["avg_price"] * (1 + o["stop_loss_pct"] / 100), 4)
                if "take_profit_pct" in o:
                    pos["take_price"] = round(pos["avg_price"] * (1 + o["take_profit_pct"] / 100), 4)
    # 1.5) 뉴스 경보: 보유 종목 강한 악재 → 손절선을 현재가 -2%까지 좁힘 (방어만, 자동 매수 없음)
    if news:
        for sym, sc, title in news.pop_alerts():
            if sym == "MACRO":
                log(f"거시 위험 뉴스 → 15분 신규 매수 보류: {title}")
                continue
            pos = find_pos(pf, sym)
            if pos and sym in px:
                new_stop = round(px[sym] * 0.98, 4)
                if new_stop > (pos.get("stop_price") or 0):
                    pos["stop_price"] = new_stop
                    log(f"{sym} 악재 뉴스(점수 {sc}) → 손절선 {new_stop}로 상향: {title}")
    # 2) 보유 종목 손절/익절 (rules.json 의 overrides 가 우선)
    ov = rules.get("position_overrides", {})
    for pos in list(pf["positions"]):
        s = pos["symbol"]
        if s not in px:
            continue
        stop = ov.get(s, {}).get("stop_price", pos.get("stop_price"))
        take = ov.get(s, {}).get("take_price", pos.get("take_price"))
        if stop and px[s] <= stop:
            fill(pf, s, "sell", px[s], reason=f"손절선 {stop} 도달", rule_id="STOP")
        elif take and px[s] >= take:
            fill(pf, s, "sell", px[s], reason=f"익절선 {take} 도달", rule_id="TAKE")
    # 3) 조건부 진입 (예: price_below / price_above)
    for c in rules.get("conditional_entries", []):
        if c["id"] in state["done"] or c["symbol"] not in px:
            continue
        price = px[c["symbol"]]
        hit = ("price_below" in c and price <= c["price_below"]) or ("price_above" in c and price >= c["price_above"])
        # lessons ❌1: 개장 직후(기본 09:45 전)에는 조건부 신규 매수도 하지 않음
        nb = c.get("not_before", "09:45")
        if datetime.now(ET).strftime("%H:%M") < nb:
            continue
        if not hit or risk_off or round_trips_today(pf, c["symbol"]) >= 1:
            continue
        if stopped_recently(c["symbol"]):
            log(f"조건 진입 {c['id']} {c['symbol']} 건너뜀 — 최근 손절 종목(5거래일 재진입 금지)")
            state["done"].add(c["id"]); continue
        usd = min(c["notional_usd"], MAX_POSITION_PCT * eq, pf["cash"] - MIN_CASH_PCT * eq)
        if fill(pf, c["symbol"], "buy", price, usd=usd, reason=c.get("thesis", "조건 진입"), rule_id=c["id"]):
            pos = find_pos(pf, c["symbol"])
            if "stop_loss_pct" in c:
                pos["stop_price"] = round(pos["avg_price"] * (1 + c["stop_loss_pct"] / 100), 4)
            if "take_profit_pct" in c:
                pos["take_price"] = round(pos["avg_price"] * (1 + c["take_profit_pct"] / 100), 4)
        state["done"].add(c["id"])


def market_open(now):
    return now.weekday() < 5 and dtime(9, 30) <= now.time() < dtime(16, 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--simulate", action="store_true", help="가짜 가격으로 로직 점검 (장 시간 무시)")
    ap.add_argument("--max-seconds", type=float, default=None)
    ap.add_argument("--no-news", action="store_true", help="뉴스 수집 끄기")
    a = ap.parse_args()

    if a.simulate:
        # 12/9 사고: 시뮬레이션이 실제 장부(portfolio.json·trades.csv)에 가짜 체결을 씀.
        # 시뮬레이션은 항상 임시 복사본 폴더에서만 실행한다.
        import shutil, tempfile
        global BASE
        sim = tempfile.mkdtemp(prefix="tickbot-sim-")
        for f in ("portfolio.json", "rules.json", "tickbot_state.json", "trades.csv", "costs.json"):
            if os.path.exists(P(f)):
                shutil.copy(P(f), os.path.join(sim, f))
        BASE = sim
        print(f"[simulate] 임시 폴더에서 실행: {sim}")

    feed = Feed(a.simulate)
    state = {"done": set(load(P("tickbot_state.json"), {}).get("done", []))}
    start = time.time()
    last_minute = None
    log(f"tickbot 시작 (간격 {a.interval}s, simulate={a.simulate})")
    news = None
    if not a.simulate and not a.no_news:
        news = NewsWatch(BASE, log)
        r0, p0 = load(P("rules.json"), {}), load(P("portfolio.json"), {})
        news.set_symbols(sorted({o["symbol"] for o in r0.get("pending_orders", [])}
                                | {p["symbol"] for p in p0.get("positions", [])}
                                | set(r0.get("watchlist", []))))
        news.start()
    while True:
        if a.max_seconds and time.time() - start > a.max_seconds:
            break
        now = datetime.now(ET)
        if not a.simulate and not market_open(now):
            if now.time() >= dtime(16, 0):
                log("장 마감 — 종료")
                break
            time.sleep(5)
            continue
        rules = load(P("rules.json"), {})
        pf = load(P("portfolio.json"), {})
        syms = sorted({o["symbol"] for o in rules.get("pending_orders", [])}
                      | {p["symbol"] for p in pf.get("positions", [])}
                      | {c["symbol"] for c in rules.get("conditional_entries", [])}
                      | set(rules.get("watchlist", [])) | {"SPY"})
        if news:
            news.set_symbols(syms)
        px = feed.prices(syms)
        if px:
            apply_rules(pf, rules, px, state, news)
            before = json.dumps({k: v for k, v in load(P("portfolio.json"), {}).items() if k != "last_tick"}, sort_keys=True)
            pf.pop("last_tick", None)
            if json.dumps(pf, sort_keys=True) != before:
                save(P("portfolio.json"), pf)
            pf["last_tick"] = {"time": now.isoformat(timespec="seconds"), "equity": round(equity(pf, px), 2)}
            save(P("tickbot_state.json"), {"done": sorted(state["done"])})
            save(P("live", "status.json"), pf["last_tick"])
            day = now.strftime("%Y-%m-%d")
            for s, v in px.items():
                append_csv(P("live", "ticks", f"{day}.csv"), ["time_et", "symbol", "price"],
                           [now.isoformat(timespec="seconds"), s, v])
            if now.strftime("%H:%M") != last_minute:
                last_minute = now.strftime("%H:%M")
                append_csv(P("live", "minute", f"{day}.csv"), ["time_et", "equity", "cash"] + syms,
                           [last_minute, pf["last_tick"]["equity"], round(pf["cash"], 2)] + [px.get(s, "") for s in syms])
        time.sleep(a.interval + feed.backoff)


if __name__ == "__main__":
    main()
