# -*- coding: utf-8 -*-
"""규칙 계산. 백테스트(etf_scout.py make_scout, S&P500 100%·정찰병 1/2·20일선·비상 -15%)와 같은 순서로 하루씩 다시 계산.
매일 처음부터 다시 계산하므로, PC가 며칠 꺼져 있어도 상태가 어긋나지 않음."""
import config as C

def _ma(cl, n, i):
    if i + 1 < n:
        return None
    return sum(cl[i + 1 - n:i + 1]) / n

def replay(rows, last_is_month_end):
    """rows: [(날짜, 시가, 종가)] 오래된 순. last_is_month_end: 마지막 날이 그달 마지막 거래일인지.
    반환: 날짜별 기록 리스트(규칙 시작 전 날은 빠짐)."""
    dates = [r[0] for r in rows]; op = [r[1] for r in rows]; cl = [r[2] for r in rows]
    n = len(rows)
    ym = [d[:6] for d in dates]
    st = {"base": None, "ref": None, "scout": False, "prev": None, "exp": None}
    out = []
    for i in range(n):
        p = cl[i]
        m200 = _ma(cl, C.MA_LONG, i)
        if m200 is None:
            continue
        is_me = (ym[i + 1] != ym[i]) if i + 1 < n else bool(last_is_month_end)
        is_mf = i == 0 or ym[i - 1] != ym[i]
        ev = []
        if st["base"] is None:
            if not is_me:
                continue
            st["base"] = bool(p >= m200); st["ref"] = p
            ev.append("시작: " + ("200일선 위 → 보유" if st["base"] else "200일선 아래 → 쉼"))
        else:
            if is_mf:
                st["ref"] = op[i] if op[i] > 0 else p
            h = st["base"]; new = h
            if h:
                if p <= st["ref"] * (1 - C.DROP):
                    new = False; ev.append("비상 매도(기준가 대비 -%d%%)" % round(C.DROP * 100))
                elif is_me and p < m200:
                    new = False; ev.append("월말 200일선 아래 → 쉼")
            elif is_me and p >= m200:
                new = True; ev.append("월말 200일선 위 → 다시 보유")
            if new != h:
                st["base"] = new; st["scout"] = False
                if new:
                    st["ref"] = p
        mn = _ma(cl, C.MA_SCOUT, i)
        above = None if mn is None else bool(p > mn)
        if not st["base"] and above is not None:
            if not st["scout"] and above and st["prev"] is False:
                st["scout"] = True; ev.append("정찰병 매수(20일선 위로)")
            elif st["scout"] and not above:
                st["scout"] = False; ev.append("정찰병 매도(20일선 아래로)")
        st["prev"] = above
        exp = 1.0 if st["base"] else (C.SCOUT_FRAC if st["scout"] else 0.0)
        changed = st["exp"] is None or exp != st["exp"]
        st["exp"] = exp
        out.append({"date": dates[i], "open": op[i], "close": p, "ma200": m200, "ma20": mn, "ref": st["ref"],
                    "stop_line": st["ref"] * (1 - C.DROP) if st["base"] else None,
                    "base": st["base"], "scout": st["scout"], "exp": exp, "month_end": is_me,
                    "changed": changed, "trade": changed or is_me, "events": ev})
    return out

def weights(exp):
    w = {C.STOCK: exp}
    for k, y in C.SAFE.items():
        w[k] = (1 - exp) * y
    return w

def state_text(exp):
    return {1.0: "주식 100%", 0.5: "정찰병(주식 50%, 피할 곳 50%)", 0.0: "쉼(피할 곳 100%)"}.get(exp, "주식 %.0f%%" % (exp * 100))
