# -*- coding: utf-8 -*-
"""ETF 모의 자동매매.  python main.py [check|order|decide|record|bot|setup|status]
규칙: S&P500(TIGER 360750) 100% / 월말 200일선 아래면 국고채10년·금·달러 1/3씩 /
그달 기준가 대비 -15% 비상 매도 / 쉬는 동안 20일선 위로 넘으면 정찰병 1/2."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
from util import log, heartbeat, set_flag, err_text, today
import tg

def run(job):
    from kis import KIS
    k = KIS()
    import jobs, bot
    from util import alive
    if job == "bot":
        if alive("bot", 90):
            log("버튼 프로그램 이미 켜져 있음"); return
        return bot.loop(k)
    if job in ("order", "decide", "record") and alive(job, 180):
        log(job, "이미 도는 중 → 끝냄"); return
    heartbeat(job)
    if job == "check": return jobs.check(k)
    if job == "order": return jobs.order(k)
    if job == "decide": return jobs.decide(k, sys.argv[2] if len(sys.argv) > 2 else None)
    if job == "record": return jobs.record(k)
    if job == "status": return bot.status(k)
    if job == "setup": return setup(k)
    raise SystemExit("모르는 작업: " + job)

def setup(k):
    print("텔레그램 키 이름(값은 안 보임):", tg.key_names_found() or "못 찾음")
    import importlib
    for m in ("matplotlib",):
        try: importlib.import_module(m); print(m, "있음")
        except Exception: print(m, "없음 → pip install", m)
    p = k.price(C.STOCK); print("시세 조회 OK: S&P500 현재가", p["price"])
    hold, cash, total = k.balance(); print("모의계좌 조회 OK: 보유 %d종목, 예수금 %.0f원" % (len(hold), cash))
    print("오늘 개장일:", __import__("cal").is_open(k))
    ok = tg.send_card("설치 확인", [("시세 조회", "정상", "ok"), ("모의계좌 조회", "정상", "ok"), ("예수금", "{:,.0f}원".format(cash))], "ok")
    print("텔레그램 그림 보내기:", "OK" if ok else "실패")

if __name__ == "__main__":
    job = sys.argv[1] if len(sys.argv) > 1 else "status"
    try:
        run(job)
    except SystemExit:
        raise
    except Exception:
        e = err_text(); log("오류", job, e)
        try:
            last = [l for l in e.strip().splitlines() if l.strip()][-1][:60]
            tg.send_card("프로그램 오류", [("작업", job, "bad"), ("내용", last)], "bad", note="자세한 내용은 logs 폴더에 있어요. 다음 확인 때 다시 시도해요")
        except Exception:
            pass
        if job == "bot":
            time.sleep(30); os.execv(sys.executable, [sys.executable] + sys.argv)   # 버튼 프로그램은 다시 켬
        sys.exit(1)
