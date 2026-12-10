# -*- coding: utf-8 -*-
"""텔레그램 알림(그림 카드)과 버튼. 키는 .env 에서 텔레그램 두 줄만 읽음."""
import os, json, uuid, urllib.request, urllib.parse
import config as C
from util import log, now

TOKEN_NAMES = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_TOKEN", "TG_BOT_TOKEN", "TG_TOKEN", "BOT_TOKEN")
CHAT_NAMES = ("TELEGRAM_CHAT_ID", "TG_CHAT_ID", "CHAT_ID", "TELEGRAM_CHATID")
_keys = None

def keys():
    global _keys
    if _keys is None:
        from kis import read_env
        k = read_env(set(TOKEN_NAMES + CHAT_NAMES))
        tok = next((k[n] for n in TOKEN_NAMES if n in k), None)
        chat = next((k[n] for n in CHAT_NAMES if n in k), None)
        _keys = (tok, chat)
    return _keys

def key_names_found():
    from kis import read_env
    k = read_env(set(TOKEN_NAMES + CHAT_NAMES))
    return [n for n in TOKEN_NAMES + CHAT_NAMES if n in k]

MENU = {"keyboard": [[{"text": "📋 상태"}, {"text": "🛑 정지"}], [{"text": "▶ 다시 시작"}, {"text": "🚨 긴급 진행"}]],
        "resize_keyboard": True, "is_persistent": True}

def _api(method, fields=None, files=None, timeout=40):
    tok, chat = keys()
    if os.environ.get("ETF_AUTO_FAKE_TG"):
        log("[텔레그램 시험]", method, json.dumps(fields or {}, ensure_ascii=False)[:300], list((files or {}).values()))
        return {"ok": True, "result": []}
    if not tok:
        log("텔레그램 키 없음:", method); return {"ok": False}
    url = "https://api.telegram.org/bot%s/%s" % (tok, method)
    if files:
        bd = uuid.uuid4().hex
        body = b""
        for k, v in (fields or {}).items():
            body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (bd, k, v)).encode()
        for k, path in files.items():
            body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"card.png\"\r\nContent-Type: image/png\r\n\r\n" % (bd, k)).encode()
            body += open(path, "rb").read() + b"\r\n"
        body += ("--%s--\r\n" % bd).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "multipart/form-data; boundary=" + bd})
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(fields or {}).encode())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        log("텔레그램 실패", method, str(e)[:200]); return {"ok": False}

def send_text(text):
    _, chat = keys()
    return _api("sendMessage", {"chat_id": chat, "text": text, "reply_markup": json.dumps(MENU)})

# ---------- 그림 카드 ----------
COLORS = {"dark": "#111827", "info": "#257de0", "trade": "#257de0", "warn": "#f47230", "bad": "#d64545", "ok": "#2e9e5b", "gray": "#6b7280"}

def _font():
    import matplotlib
    from matplotlib import font_manager
    for p in (r"C:\Windows\Fonts\malgun.ttf", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"):
        if os.path.exists(p):
            font_manager.fontManager.addfont(p)
            matplotlib.rcParams["font.family"] = font_manager.FontProperties(fname=p).get_name()
            break
    matplotlib.rcParams["axes.unicode_minus"] = False

def card(title, rows, kind="info", note=None, sub=None):
    """rows: [(왼쪽, 오른쪽)] 또는 [(왼쪽, 오른쪽, 강조색)] 또는 ("—",) 구분선. 그림 파일 경로 반환."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _font()
    n = len(rows)
    h = 1.15 + 0.42 * n + (0.45 if note else 0) + (0.3 if sub else 0)
    fig = plt.figure(figsize=(6.2, h), dpi=150)
    dark = kind == "dark"
    fig.patch.set_facecolor("#1f2933" if dark else "white")
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 1); ax.set_ylim(0, h); ax.axis("off")
    col = COLORS.get(kind, kind)
    ax.add_patch(plt.Rectangle((0, h - 0.75), 1, 0.75, color=col))
    ax.text(0.04, h - 0.38, title, color="white", fontsize=15, fontweight="bold", va="center")
    ax.text(0.96, h - 0.38, now().strftime("%m/%d %H:%M"), color="white", fontsize=10, va="center", ha="right")
    y = h - 0.75 - 0.12
    if sub:
        y -= 0.25; ax.text(0.04, y, sub, fontsize=10, color="#555555", va="center"); y -= 0.05
    for r in rows:
        y -= 0.42
        if len(r) == 1:
            ax.plot([0.04, 0.96], [y + 0.21, y + 0.21], color="#dddddd", lw=1); y += 0.22; continue
        ax.text(0.04, y + 0.1, str(r[0]), fontsize=11.5, color="#cbd5e1" if dark else "#333333", va="center")
        ax.text(0.96, y + 0.1, str(r[1]), fontsize=11.5, va="center", ha="right",
                color=COLORS.get(r[2], r[2]) if len(r) > 2 and r[2] else ("#f9fafb" if dark else "#111111"),
                fontweight="bold" if len(r) > 2 and r[2] else "normal")
    if note:
        ax.text(0.04, 0.3, note, fontsize=9.5, color="#666666", va="center", wrap=True)
    path = os.path.join(C.CARDS, now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:4] + ".png")
    fig.savefig(path, dpi=150); plt.close(fig)
    return path

def send_card(title, rows, kind="info", note=None, sub=None):
    """그림으로 보내고, 그림이 실패하면 글로 보냄."""
    _, chat = keys()
    try:
        p = card(title, rows, kind, note, sub)
        r = _api("sendPhoto", {"chat_id": chat, "reply_markup": json.dumps(MENU)}, {"photo": p})
        if r.get("ok"):
            return True
    except Exception as e:
        log("그림 카드 실패, 글로 보냄:", str(e)[:200])
    lines = [title] + ([sub] if sub else []) + ["%s: %s" % (r[0], r[1]) for r in rows if len(r) > 1] + ([note] if note else [])
    return send_text("\n".join(lines)).get("ok", False)

def get_updates(offset, timeout=50):
    r = _api("getUpdates", {"offset": offset, "timeout": timeout}, timeout=timeout + 10)
    return r.get("result", []) if r.get("ok") else []
