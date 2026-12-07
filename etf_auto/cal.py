# -*- coding: utf-8 -*-
"""거래일 판단 (한투 휴장일 조회, 하루 1번 저장)."""
import datetime
from util import today, log

def _d(s): return datetime.datetime.strptime(s, "%Y%m%d")
def _s(d): return d.strftime("%Y%m%d")

def is_open(kis, d=None):
    d = d or today()
    try:
        days = kis.holidays(d)
        if d in days:
            return days[d]
    except Exception as e:
        log("휴장일 조회 실패, 평일로 판단:", str(e)[:150])
    return _d(d).weekday() < 5

def next_open(kis, d):
    x = _d(d)
    try:
        days = kis.holidays(d)
    except Exception:
        days = {}
    for _ in range(20):
        x += datetime.timedelta(days=1)
        k = _s(x)
        if k in days:
            if days[k]:
                return k
        elif x.weekday() < 5:
            return k
    return None
