# -*- coding: utf-8 -*-
import os, json, datetime, time, traceback
import config as C

def now():
    s = os.environ.get("ETF_AUTO_NOW")          # 시험용 시각 고정
    return datetime.datetime.strptime(s, "%Y%m%d%H%M") if s else datetime.datetime.now()

def today():
    return now().strftime("%Y%m%d")

def hm():
    n = now(); return (n.hour, n.minute)

def log(*a):
    s = now().strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a)
    print(s, flush=True)
    with open(os.path.join(C.LOGS, now().strftime("%Y-%m") + ".log"), "a", encoding="utf-8-sig") as f:
        f.write(s + "\n")

def jload(name, default=None):
    p = os.path.join(C.STATE, name)
    if not os.path.exists(p):
        return default
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def jsave(name, obj):
    p = os.path.join(C.STATE, name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)

def flag(name):
    return os.path.exists(os.path.join(C.STATE, name))

def set_flag(name, on=True, text=""):
    p = os.path.join(C.STATE, name)
    if on:
        with open(p, "w", encoding="utf-8") as f:
            f.write(text or now().isoformat())
    elif os.path.exists(p):
        os.remove(p)

def won(x):
    return "{:,.0f}원".format(x)

def fmtd(d):
    return "%s.%s.%s" % (d[:4], d[4:6], d[6:8])

# 작업 실행 기록: 같은 날 같은 작업이 두 번 돌지 않게
def heartbeat(job):
    set_flag("hb_" + job, True, str(time.time()))

def alive(job, sec=180):
    p = os.path.join(C.STATE, "hb_" + job)
    if not os.path.exists(p):
        return False
    try:
        return time.time() - float(open(p).read().strip()) < sec
    except Exception:
        return False

def done_mark(job, day=None):
    set_flag("done_%s_%s" % (job, day or today()))

def is_done(job, day=None):
    return flag("done_%s_%s" % (job, day or today()))

def err_text():
    return traceback.format_exc()[-1500:]
