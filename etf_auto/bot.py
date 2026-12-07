# -*- coding: utf-8 -*-
"""텔레그램 버튼 + 놓친 작업 다시 시작(감시). 로그인하면 켜지고 계속 돔."""
import os, sys, time, subprocess
import config as C
import tg, cal, rule, jobs
from util import log, jload, jsave, flag, set_flag, today, now, hm, won, fmtd, heartbeat, alive, is_done

PY = sys.executable
MAIN = os.path.join(C.ROOT, "main.py")

def launch(job):
    log("감시: 작업 시작", job)
    flags = 0x08000000 if os.name == "nt" else 0   # 창 안 띄움
    subprocess.Popen([PY, MAIN, job], cwd=C.ROOT, creationflags=flags)

def tries(job):
    t = jload("tries_%s.json" % today(), {})
    return t.get(job, [])

def add_try(job):
    t = jload("tries_%s.json" % today(), {})
    t.setdefault(job, []).append(time.time()); jsave("tries_%s.json" % today(), t)

def watchdog(kis):
    d = today()
    if not cal.is_open(kis, d):
        return
    t = hm()
    plan = jload("plan.json") or {}
    # 주문: 9:07~15:00, 대기 주문 있는데 주문 프로그램이 안 돌고 있으면 시작 (5분 간격, 하루 6번까지)
    if (9, 7) <= t < C.ORDER_END and plan.get("status") == "pending" and plan.get("exec_date", "99") <= d \
            and not flag("STOP") and not alive("order") and not plan.get("note"):
        tr = tries("order")
        if len(tr) < 6 and (not tr or time.time() - tr[-1] > 300):
            add_try("order"); launch("order")
    if t >= (15, 45) and not is_done("decide", d) and not alive("decide"):
        tr = tries("decide")
        if len(tr) < 4 and (not tr or time.time() - tr[-1] > 300):
            add_try("decide"); launch("decide")
    if t >= (15, 55) and is_done("decide", d) and not is_done("record", d) and not alive("record"):
        tr = tries("record")
        if len(tr) < 3 and (not tr or time.time() - tr[-1] > 300):
            add_try("record"); launch("record")

def status(kis):
    ld = jload("last_decision.json") or {}
    plan = jload("plan.json") or {}
    rows = []
    if ld:
        rows.append(("규칙 상태(%s)" % fmtd(ld["date"]), rule.state_text(ld["exp"]), "trade"))
        rows.append(("S&P500 / 200일선", "%s / %s" % (won(ld["close"]), won(ld["ma200"]))))
        if ld.get("stop_line"):
            rows.append(("비상 매도선", "%s (%.1f%% 남음)" % (won(ld["stop_line"]), (ld["close"] / ld["stop_line"] - 1) * 100)))
    rows.append(("—",))
    try:
        hold, cash, _ = kis.balance()
        px = {c: kis.price(c)["price"] for c in C.ALLOWED}
        tot = cash + sum(hold.get(c, {}).get("qty", 0) * px[c] for c in C.ALLOWED)
        for c in C.ALLOWED:
            q = hold.get(c, {}).get("qty", 0)
            rows.append((C.NAMES[c], "%d주 · %.0f%%" % (q, q * px[c] / tot * 100 if tot else 0)))
        rows.append(("현금", won(cash))); rows.append(("총액", won(tot), "trade"))
    except Exception as e:
        rows.append(("계좌 조회 실패", str(e)[:30], "bad"))
    rows.append(("—",))
    rows.append(("대기 주문", ("%s 9:05" % fmtd(plan["exec_date"])) if plan.get("status") == "pending" else "없음"))
    rows.append(("오늘 주문 건수", "%d건" % len(jload("orders_%s.json" % today(), []))))
    rows.append(("정지", "정지 중" if flag("STOP") else "아니오", "bad" if flag("STOP") else None))
    tg.send_card("상태", rows, "info")

def handle(kis, text, st):
    text = (text or "").strip()
    if "상태" in text:
        status(kis)
    elif "정지" in text:
        set_flag("STOP", True)
        n = 0
        try:
            n = jobs.cancel_all(kis)
        except Exception as e:
            log("취소 실패", e)
        tg.send_card("정지했어요", [("새 주문", "내지 않아요"), ("오늘 남은 주문", "%d건 취소" % n)], "bad", note="다시 하려면 ▶ 다시 시작을 눌러 주세요")
    elif "다시" in text:
        set_flag("STOP", False)
        tg.send_card("다시 시작했어요", [("대기 주문", "있으면 곧 주문해요" if (jload("plan.json") or {}).get("status") == "pending" else "없음")], "ok")
    elif "긴급" in text:
        if not flag("HELD_" + today()) or not ((9, 5) <= hm() < (15, 0)):
            tg.send_card("긴급 진행", [("지금", "멈춘 매수가 없어요")], "gray"); return
        if time.time() - st.get("urgent_ask", 0) < 120:
            set_flag("URGENT_" + today(), True)
            p = jload("plan.json") or {}
            if p.get("note"):
                p.pop("note"); jsave("plan.json", p)
            tg.send_card("긴급 진행: 멈춘 매수 진행", [("다음 확인 때", "사요 (최대 10분 안)")], "warn")
            st["urgent_ask"] = 0
        else:
            st["urgent_ask"] = time.time()
            tg.send_card("정말 살까요?", [("멈춘 이유", "가격이 판단 때보다 10% 넘게 움직임"), ("진행하려면", "2분 안에 🚨 한 번 더 눌러 주세요")], "warn")
    else:
        tg.send_text("버튼: 📋 상태 / 🛑 정지 / ▶ 다시 시작 / 🚨 긴급 진행")

def loop(kis):
    _, chat = tg.keys()
    st = {}
    off = (jload("tg_offset.json") or {}).get("offset", 0)
    last_wd = 0
    log("버튼 프로그램 시작")
    while True:
        heartbeat("bot")
        try:
            if time.time() - last_wd > 60:
                last_wd = time.time(); watchdog(kis)
        except Exception as e:
            log("감시 오류", str(e)[:200])
        try:
            ups = tg.get_updates(off, 25)
        except Exception as e:
            log("텔레그램 받기 오류", e); ups = []; time.sleep(10)
        for u in ups:
            off = u["update_id"] + 1; jsave("tg_offset.json", {"offset": off})
            m = u.get("message") or {}
            if str(m.get("chat", {}).get("id")) != str(chat):
                continue                      # 내 대화방 말고는 무시
            try:
                handle(kis, m.get("text"), st)
            except Exception as e:
                log("버튼 처리 오류", str(e)[:200])
        if not ups and os.environ.get("ETF_AUTO_FAKE_TG"):
            time.sleep(5)
