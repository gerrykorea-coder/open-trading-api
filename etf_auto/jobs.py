# -*- coding: utf-8 -*-
"""판단(15:40)·주문(9:05)·기록(15:50)·점검(8:50)."""
import os, csv, math, time, datetime
import config as C
import rule, tg, cal
from util import log, jload, jsave, flag, set_flag, today, now, hm, won, fmtd, heartbeat, done_mark, is_done, alive
from kis import OrderBlocked

def pct(x): return "%+.1f%%" % (x * 100)

# ======================= 판단 =======================
def plan_prices(kis, asof):
    out = {}
    for c in C.ALLOWED:
        if asof == today():
            out[c] = kis.price(c)["price"]
        else:
            start = (datetime.datetime.strptime(asof, "%Y%m%d") - datetime.timedelta(days=14)).strftime("%Y%m%d")
            out[c] = kis.chart(c, start, asof)[-1][2]
    return out

def decide(kis, asof=None, force=False):
    asof = asof or today()
    if not cal.is_open(kis, asof):
        log("판단: 쉬는 날", asof); return None
    if asof == today() and hm() < (15, 35) and not force:
        log("판단: 아직 종가 전"); return None
    rows = kis.chart(C.STOCK, C.HISTORY_FROM, asof)
    if not rows or rows[-1][0] != asof:
        raise RuntimeError("%s 종가가 아직 안 나옴(마지막 %s)" % (asof, rows[-1][0] if rows else "-"))
    nxt = cal.next_open(kis, asof)
    rec = rule.replay(rows, nxt[:6] != asof[:6])
    last = rec[-1]
    ex = jload("executed.json")
    old = jload("plan.json")
    pending = old if old and old.get("status") == "pending" else None
    first = ex is None
    need = last["trade"] or first or ex.get("exp") != last["exp"] or pending is not None
    with open(os.path.join(C.STATE, "decisions.csv"), "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if f.tell() == 0:
            w.writerow(["날짜", "종가", "200일선", "20일선", "기준가", "비상선", "주식비중", "월말", "매매", "일"])
        w.writerow([asof, last["close"], round(last["ma200"], 1), round(last["ma20"] or 0, 1), round(last["ref"], 1),
                    round(last["stop_line"], 1) if last["stop_line"] else "", last["exp"], last["month_end"], need,
                    " / ".join(last["events"])])
    jsave("last_decision.json", {k: last[k] for k in ("date", "close", "ma200", "ma20", "ref", "stop_line", "exp", "month_end", "events")})
    if need:
        why = list(last["events"])
        if first: why.append("처음 시작: 지금 규칙 상태대로 사요")
        elif ex.get("exp") != last["exp"] and not last["events"]: why.append("지난번 주문이 덜 끝나서 다시 맞춤")
        if last["month_end"] and not last["events"]: why.append("월말 비율 맞춤")
        if pending: why.append("이전 대기 주문(%s 예정)을 새 계획으로 바꿈" % fmtd(pending["exec_date"]))
        plan = {"asof": asof, "exec_date": nxt, "exp": last["exp"], "weights": rule.weights(last["exp"]),
                "prices": plan_prices(kis, asof), "why": why, "status": "pending", "created": now().isoformat()}
        jsave("plan.json", plan)
        prev_exp = ex.get("exp") if ex else None
        rows_c = [("S&P500 종가 / 200일선", "%s / %s (%s)" % (won(last["close"]), won(last["ma200"]), pct(last["close"] / last["ma200"] - 1))),
                  ("지금 → 내일", "%s → %s" % ("처음" if prev_exp is None else rule.state_text(prev_exp), rule.state_text(last["exp"])),
                   "trade"), ("—",)]
        for c, wt in plan["weights"].items():
            rows_c.append((C.NAMES[c], "%.1f%%" % (wt * 100)))
        rows_c.append(("—",))
        rows_c.append(("주문", "%s 9:05부터 (파는 것 먼저)" % fmtd(nxt)))
        tg.send_card("내일 주문 예정", rows_c, "trade", note="이유: " + " · ".join(why))
    else:
        log("판단: 할 일 없음", asof, rule.state_text(last["exp"]))
    done_mark("decide", asof)
    return last, need

# ======================= 주문 =======================
def tick_up(p):
    t = 1 if p < 2000 else 5
    return int(math.ceil(p / t) * t)

class Trader:
    def __init__(self, kis):
        self.k = kis
        self.day = today()
        self.log_name = "orders_%s.json" % self.day
        self.orders = jload(self.log_name, [])
        self.warned = set()

    def stopped(self):
        return flag("STOP")

    def beat(self):
        heartbeat("order")

    def _check(self, side, code, qty, price, total, hold):
        """주문 직전 검사. 이상하면 막고 알림."""
        if code not in C.ALLOWED: raise OrderBlocked("허용 안 된 종목 %s" % code)
        if not isinstance(qty, int) or qty <= 0: raise OrderBlocked("수량 이상 %s" % qty)
        if price is None or price <= 0: raise OrderBlocked("가격 확인 안 됨")
        if qty * price > total * C.MAX_ORDER_SHARE: raise OrderBlocked("금액이 총자산보다 큼 %s" % won(qty * price))
        if side == "sell" and qty > hold.get(code, {}).get("sellable", 0): raise OrderBlocked("가진 것보다 많이 팔려 함")
        if len(self.orders) >= C.MAX_ORDERS_PER_DAY: raise OrderBlocked("오늘 주문 %d건 넘음" % C.MAX_ORDERS_PER_DAY)
        if self.stopped(): raise OrderBlocked("정지 중")
        if not ((9, 0) <= hm() < (15, 20)): raise OrderBlocked("장 시간 아님")

    def send(self, side, code, qty, limit, est_price, total, hold):
        try:
            self._check(side, code, qty, est_price, total, hold)
            r = self.k.order(side, code, qty, limit)
        except OrderBlocked as e:
            key = ("blk", code, str(e))
            if key not in self.warned:
                self.warned.add(key)
                tg.send_card("주문 막음", [(C.NAMES[code] if code in C.NAMES else code, "%s %d주" % ("매도" if side == "sell" else "매수", qty)),
                                         ("이유", str(e), "bad")], "bad")
            log("주문 막음", side, code, qty, e); return None
        except Exception as e:
            log("주문 실패", side, code, qty, e)
            key = ("err", code, str(e)[:60])
            if key not in self.warned:
                self.warned.add(key)
                tg.send_card("주문 실패", [(C.NAMES[code], "%s %d주" % ("매도" if side == "sell" else "매수", qty)), ("내용", str(e)[:40], "bad")], "bad",
                             note="다음 확인 때 다시 시도해요")
            return None
        rec = {"t": now().strftime("%H:%M:%S"), "side": side, "code": code, "qty": qty, "limit": limit, **r}
        self.orders.append(rec); jsave(self.log_name, self.orders)
        if len(self.orders) == 30:
            tg.send_card("주문 건수 많음", [("오늘 주문", "30건"), ("상한", "%d건" % C.MAX_ORDERS_PER_DAY)], "warn")
        log("주문", side, code, qty, "시장가" if limit is None else limit, r.get("odno"))
        return r

    def snapshot(self):
        hold, cash, _ = self.k.balance()
        ours = {c: hold[c] for c in C.ALLOWED if c in hold}
        others = {c: v for c, v in hold.items() if c not in C.ALLOWED}
        px = {c: self.k.price(c) for c in C.ALLOWED}
        total = cash + sum(ours[c]["qty"] * px[c]["price"] for c in ours)
        return ours, others, cash, total, px

    def targets(self, plan, total, px):
        return {c: int(total * (1 - C.CASH_BUFFER) * w // px[c]["price"]) for c, w in plan["weights"].items()}

    def wait_until(self, h, m):
        while hm() < (h, m):
            self.beat(); time.sleep(20)

    def open_orders(self, side=None):
        oo = [o for o in self.k.orders_today(only_open=True) if o["code"] in C.ALLOWED]
        return [o for o in oo if side is None or o["side"] == side]

    def cancel_open(self, side=None, code=None):
        for o in self.open_orders(side):
            if code and o["code"] != code: continue
            ok, msg = self.k.cancel(o["odno"], o["orgno"])
            log("취소", o["code"], o["odno"], ok, msg)
        time.sleep(2)

    def sell_rest(self, tq):
        """목표보다 많이 가진 것을 시장가로 팖(이미 걸린 매도 주문 몫은 빼고)."""
        ours, _, _, total, px = self.snapshot()
        opens = {}
        for o in self.open_orders("sell"):
            opens[o["code"]] = opens.get(o["code"], 0) + o["left"]
        for c in C.ALLOWED:
            q = min(ours.get(c, {}).get("qty", 0) - tq[c] - opens.get(c, 0), ours.get(c, {}).get("sellable", 0))
            if q > 0:
                self.send("sell", c, q, None, px[c]["price"], total, ours)

    def run(self):
        plan = jload("plan.json")
        if not plan or plan.get("status") != "pending" or plan["exec_date"] > self.day:
            log("주문: 오늘 할 일 없음"); return "none"
        if not cal.is_open(self.k, self.day):
            log("주문: 쉬는 날"); return "closed"
        if self.stopped():
            if not is_done("stop_notice"):
                tg.send_card("정지 중이라 주문하지 않았어요", [("대기 주문", "%s 판단분" % fmtd(plan["asof"])), ("다시 하려면", "▶ 다시 시작")], "warn")
                done_mark("stop_notice")
            return "stopped"
        if hm() >= C.ORDER_END:
            log("주문: 15시 넘음, 다음 거래일로"); return "late"
        self.wait_until(*C.ORDER_START)
        self.beat()
        late = hm() > (9, 10)
        ours, others, cash, total, px = self.snapshot()
        if others and not is_done("others_notice"):
            tg.send_card("다른 종목이 계좌에 있음", [(v["name"] or c, "%d주" % v["qty"]) for c, v in others.items()], "warn",
                         note="이 프로그램은 4개 ETF만 사고팔아요. 다른 종목은 건드리지 않아요")
            done_mark("others_notice")
        # 주문 가능 금액이 예수금보다 적으면 그 금액 기준으로 (모자라 거절되는 일 없게)
        try:
            _, psbl = self.k.buyable(C.STOCK, px[C.STOCK]["price"])
            if 0 < psbl < cash:
                total -= cash - psbl; log("주문 가능 금액 기준으로 계산", cash, "→", psbl)
        except Exception as e:
            log("주문 가능 금액 조회 실패", e)
        tq = self.targets(plan, total, px)
        start_rows = [(C.NAMES[c], "%d주 → %d주" % (ours.get(c, {}).get("qty", 0), tq[c])) for c in C.ALLOWED]
        log("목표", tq, "총액", total)
        # ---- 1) 팔기: 시장가, 막지 않음. 안 팔린 게 남으면 5분마다 다시 냄 ----
        t0 = time.time()
        last_sell = -1e9
        while True:
            self.beat()
            if time.time() - last_sell >= 300:
                last_sell = time.time()
                self.sell_rest(tq)
            time.sleep(20)
            ours, _, _, _, _ = self.snapshot()
            if not any(ours.get(c, {}).get("qty", 0) > tq[c] for c in C.ALLOWED):
                break
            if time.time() - t0 >= C.SELL_WAIT_MIN * 60 or self.stopped():
                break
        if any(ours.get(c, {}).get("qty", 0) > tq[c] for c in C.ALLOWED):
            tg.send_card("아직 안 팔린 것이 있어요", [(C.NAMES[c], "%d주 남음" % (ours[c]["qty"] - tq[c]))
                                              for c in C.ALLOWED if ours.get(c, {}).get("qty", 0) > tq[c]], "warn",
                         note="사기를 진행하면서 5분마다 다시 팔아요")
        # ---- 2) 사기: 지정가(+0.5%), 10분마다 다시, 14:30 시장가 ----
        reported = False
        held_notice = set()
        last_round = 0
        market_done = False
        market_rounds = 0
        while True:
            self.beat()
            if self.stopped():
                self.cancel_open(); tg.send_card("정지: 남은 주문을 취소했어요", [("상태", "정지")], "warn"); return "stopped"
            ours, others, cash, total_now, px = self.snapshot()
            openb = {o["code"]: o for o in self.open_orders("buy")}
            if time.time() - last_sell >= 300 and any(ours.get(c, {}).get("qty", 0) > tq[c] for c in C.ALLOWED):
                last_sell = time.time(); self.sell_rest(tq)
            remain = {c: tq[c] - ours.get(c, {}).get("qty", 0) for c in C.ALLOWED}
            todo = {c: q for c, q in remain.items() if q > 0}
            if not todo and not any(ours.get(c, {}).get("qty", 0) > tq[c] for c in C.ALLOWED):
                break
            market_time = hm() >= C.MARKET_AT
            urgent = flag("URGENT_" + self.day)
            if market_done:
                if not openb and not self.open_orders("sell"):
                    # 시장가는 상한가 기준으로 돈을 잡아서 덜 사질 수 있음 → 체결 뒤 남은 돈으로 나눠서 더 냄(최대 5번)
                    placed = False
                    if market_rounds < 5:
                        market_rounds += 1
                        for c, q in todo.items():
                            if c in held_notice and not urgent:
                                continue
                            _, cash_ok = self.k.buyable(c, px[c]["upper"])
                            qq = min(q, int(cash_ok // px[c]["upper"]) if cash_ok else 0)
                            if qq > 0:
                                placed = bool(self.send("buy", c, qq, None, px[c]["price"], total_now, ours)) or placed
                    if not placed:
                        break                   # 더 살 돈이 없거나 다 삼
            elif market_time or time.time() - last_round >= C.REORDER_MIN * 60 - 5:
                last_round = time.time()
                for c, q in todo.items():
                    p = px[c]["price"]; ref = plan["prices"].get(c) or p
                    if abs(p / ref - 1) > C.MOVE_LIMIT and not urgent:
                        if c not in held_notice:
                            held_notice.add(c); set_flag("HELD_" + self.day, True, c)
                            tg.send_card("매수 멈춤: 가격이 많이 움직임", [(C.NAMES[c], "%d주" % q),
                                         ("판단 때 / 지금", "%s / %s (%s)" % (won(ref), won(p), pct(p / ref - 1)), "warn")], "warn",
                                         note="10% 넘게 달라서 멈췄어요. 그래도 사려면 🚨 긴급 진행을 두 번 눌러 주세요. 안 누르면 10분마다 다시 확인해요")
                        continue
                    o = openb.get(c)
                    if market_time:
                        if o:
                            self.cancel_open("buy", c)
                            ours2, _, _, _, _ = self.snapshot(); q = tq[c] - ours2.get(c, {}).get("qty", 0)
                        _, cash_ok = self.k.buyable(c, px[c]["upper"])
                        qq = min(q, int(cash_ok // px[c]["upper"]) if cash_ok else 0)
                        if qq > 0:
                            self.send("buy", c, qq, None, p, total_now, ours)
                        continue
                    lim = min(tick_up(p * (1 + C.LIMIT_UP)), int(px[c]["upper"]))
                    if o:
                        if p <= o["price"]:
                            continue            # 아직 내 가격 아래 → 그대로 둠
                        self.cancel_open("buy", c)
                        ours2, _, _, _, _ = self.snapshot(); q = tq[c] - ours2.get(c, {}).get("qty", 0)
                        if q <= 0: continue
                    can, _ = self.k.buyable(c, lim)
                    qq = min(q, can)
                    if qq > 0:
                        self.send("buy", c, qq, lim, lim, total_now, ours)
                    elif ("cash", c) not in self.warned:
                        self.warned.add(("cash", c)); log("돈 부족", c, q)
            if not reported and (hm() >= (9, 40) or late and time.time() - t0 > 600):
                reported = True
                self.report(plan, tq, "주문 진행 중", "info")
            if market_time and not market_done:
                market_done = True
            if hm() >= (15, 20):
                break
            time.sleep(30 if not market_time else 20)
        # ---- 마무리 ----
        ours, _, cash, total_now, px = self.snapshot()
        left = {c: tq[c] - ours.get(c, {}).get("qty", 0) for c in C.ALLOWED if tq[c] - ours.get(c, {}).get("qty", 0) > 0}
        unsold = {c: ours[c]["qty"] - tq[c] for c in ours if c in C.ALLOWED and ours[c]["qty"] > tq[c]}
        if unsold:
            plan["note"] = "못 판 것 있음 → 다음 거래일 다시"; jsave("plan.json", plan)
            self.report(plan, tq, "못 판 것이 있어요 (다음 거래일 9:05에 다시)", "bad"); return "partial"
        if left and any(c in held_notice for c in left) and not flag("URGENT_" + self.day):
            plan["note"] = "가격 움직임으로 일부 못 삼 → 다음 거래일 다시"; jsave("plan.json", plan)
            self.report(plan, tq, "일부 못 샀어요 (다음 거래일에 다시)", "warn"); return "partial"
        plan["status"] = "done"; plan["done_at"] = now().isoformat(); jsave("plan.json", plan)
        jsave("executed.json", {"exp": plan["exp"], "date": self.day, "asof": plan["asof"]})
        set_flag("HELD_" + self.day, False)
        self.report(plan, tq, "주문 완료" if not left else "주문 끝(조금 남음)", "ok" if not left else "warn")
        return "done"

    def report(self, plan, tq, title, kind):
        ours, _, cash, total, px = self.snapshot()
        rows = []
        for c in C.ALLOWED:
            q = ours.get(c, {}).get("qty", 0)
            v = q * px[c]["price"]
            rows.append((C.NAMES[c], "%d/%d주 · %.0f%%" % (q, tq[c], v / total * 100 if total else 0),
                         None if q == tq[c] else "warn"))
        fills = [o for o in self.k.orders_today() if o["code"] in C.ALLOWED and o["filled"] > 0]
        rows += [("—",), ("현금", won(cash)), ("총액", won(total), "trade"), ("오늘 체결", "%d건" % len(fills))]
        tg.send_card(title, rows, kind, sub="목표: " + rule.state_text(plan["exp"]) + "  (보유/목표 주식 수)")

def order(kis):
    return Trader(kis).run()

def cancel_all(kis):
    n = 0
    for o in kis.orders_today(only_open=True):
        if o["code"] in C.ALLOWED:
            ok, _ = kis.cancel(o["odno"], o["orgno"]); n += ok
    return n

# ======================= 기록 (15:50) =======================
def record(kis):
    d = today()
    if not cal.is_open(kis, d):
        return
    hold, cash, _ = kis.balance()
    px = {c: kis.price(c)["price"] for c in C.ALLOWED}
    vals = {c: hold.get(c, {}).get("qty", 0) * px[c] for c in C.ALLOWED}
    total = cash + sum(vals.values())
    p = os.path.join(C.STATE, "daily.csv")
    with open(p, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if f.tell() == 0:
            w.writerow(["날짜", "총액", "현금"] + [C.SHORT[c] for c in C.ALLOWED] + ["S&P500 종가"])
        w.writerow([d, round(total), round(cash)] + [round(vals[c]) for c in C.ALLOWED] + [px[C.STOCK]])
    try:   # 매일 정상 작동 확인 그림(어두운 배경, 세 줄)
        ld0 = jload("last_decision.json") or {}
        st = "S&P500 보유" if ld0.get("exp") == 1.0 else ("정찰병(S&P500 절반)" if ld0.get("exp") == 0.5 else "쉼(국고채·금·달러)")
        tg.send_card("오늘 정상 작동", [("지금 상태", st), ("모의계좌 평가금액", won(total))], "dark")
    except Exception as e:
        log("정상 작동 그림 실패", e)
    ex = jload("executed.json"); plan = jload("plan.json") or {}
    if ex and plan.get("status") != "pending" and total > 0:
        want = rule.weights(ex["exp"])
        off = {c: vals[c] / total - want[c] for c in C.ALLOWED}
        if max(abs(x) for x in off.values()) > 0.10:
            tg.send_card("비중이 목표와 다름", [(C.NAMES[c], "%.0f%% (목표 %.0f%%)" % ((off[c] + want[c]) * 100, want[c] * 100),
                                              "warn" if abs(off[c]) > 0.1 else None) for c in C.ALLOWED], "warn",
                         note="월말에 자동으로 맞춰요. 급하면 알려 주세요")
    ld = jload("last_decision.json") or {}
    if ld.get("date") == d and ld.get("month_end"):
        monthly(kis, d)
    done_mark("record", d)

def monthly(kis, d):
    rows = []
    p = os.path.join(C.STATE, "daily.csv")
    data = list(csv.reader(open(p, encoding="utf-8-sig")))[1:]
    if len(data) < 2:
        return
    first = float(data[0][1]); last = float(data[-1][1])
    mon = [r for r in data if r[0][:6] == d[:6]]
    prev = [r for r in data if r[0][:6] < d[:6]]
    m0 = float(prev[-1][1]) if prev else float(mon[0][1])
    sp0 = float(prev[-1][-1]) if prev else float(mon[0][-1])
    rows = [("이번 달", pct(last / m0 - 1), "trade"), ("S&P500 그냥 보유(이번 달)", pct(float(mon[-1][-1]) / sp0 - 1)),
            ("시작(%s) 이후" % fmtd(data[0][0]), pct(last / first - 1)), ("S&P500 그냥 보유(시작 이후)", pct(float(data[-1][-1]) / float(data[0][-1]) - 1)),
            ("—",), ("총액", won(last))]
    tg.send_card("%s월 성적표" % int(d[4:6]), rows, "info", note="모의투자예요. 분배금·세금은 계좌에 들어온 그대로예요")

# ======================= 점검 (8:50) =======================
def check(kis):
    d = today()
    if not cal.is_open(kis, d):
        return
    probs = []
    try:
        hold, cash, total = kis.balance()
    except Exception as e:
        probs.append(("모의계좌 조회", str(e)[:40]))
    try:
        kis.price(C.STOCK)
    except Exception as e:
        probs.append(("시세 조회", str(e)[:40]))
    # 놓친 판단 따라잡기 (PC가 꺼져 있었던 경우)
    try:
        rows = kis.chart(C.STOCK, (now() - datetime.timedelta(days=15)).strftime("%Y%m%d"), d)
        prevd = [r[0] for r in rows if r[0] < d]
        ld = jload("last_decision.json") or {}
        if prevd and ld.get("date", "") < prevd[-1]:
            log("놓친 판단 실행", prevd[-1]); decide(kis, prevd[-1])
    except Exception as e:
        probs.append(("판단 따라잡기", str(e)[:40]))
    if not alive("bot", 300):
        probs.append(("버튼 프로그램", "꺼져 있음"))
    plan = jload("plan.json") or {}
    if flag("STOP"):
        probs.append(("정지 중", "▶ 다시 시작을 누르면 주문해요"))
    if probs:
        tg.send_card("아침 점검: 문제 있음", [(a, b, "bad") for a, b in probs], "bad")
    elif plan.get("status") == "pending" and plan["exec_date"] <= d:
        tg.send_card("오늘 9:05 주문", [("목표", rule.state_text(plan["exp"]), "trade")] +
                     [(C.NAMES[c], "%.1f%%" % (w * 100)) for c, w in plan["weights"].items()], "info")
    done_mark("check", d)
