# -*- coding: utf-8 -*-
"""한국투자 오픈API 연결.
- 주문·잔고: 모의투자 서버만 (실전 주문 코드는 아예 없음. 주소·거래코드를 주문 직전에 다시 검사)
- 시세·휴장일: 실전 서버 (조회만)
- 키: .env 에서 필요한 줄만 읽음. 값은 출력·기록하지 않음.
"""
import os, json, time, datetime, urllib.request, urllib.error, urllib.parse
import config as C
from util import log, jload, jsave, today

MOCK = "https://openapivts.koreainvestment.com:29443"
REAL = "https://openapi.koreainvestment.com:9443"

def read_env(names):
    got = {}
    with open(C.ENV_FILE, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if "=" not in line or line.startswith("#"):
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            if k in names:
                got[k] = v.strip().strip('"').strip("'")
    return got

class OrderBlocked(Exception):
    pass

class KIS:
    def __init__(self):
        need = ["KIS_MOCK_APP_KEY", "KIS_MOCK_APP_SECRET", "KIS_MOCK_CANO", "KIS_MOCK_ACNT_PRDT_CD",
                "KIS_REAL_APP_KEY", "KIS_REAL_APP_SECRET"]
        k = read_env(set(need))
        miss = [n for n in need if n not in k]
        if miss:
            raise RuntimeError(".env 에 키 이름이 없음: " + ", ".join(miss))
        self.mock = (k["KIS_MOCK_APP_KEY"], k["KIS_MOCK_APP_SECRET"])
        self.real = (k["KIS_REAL_APP_KEY"], k["KIS_REAL_APP_SECRET"])
        self.cano, self.prod = k["KIS_MOCK_CANO"], k["KIS_MOCK_ACNT_PRDT_CD"]
        self._next = {MOCK: 0.0, REAL: 0.0}
        self.gap = {MOCK: 0.6, REAL: 0.1}   # 모의 초당 2건 미만, 실전 초당 10건

    # ---------- 기본 ----------
    def _http(self, method, url, headers, body=None, timeout=20):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8")), dict(r.headers)
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode("utf-8")), dict(e.headers or {})
            except Exception:
                return {"rt_cd": "9", "msg_cd": str(e.code), "msg1": str(e)}, {}

    def _token(self, base):
        key, sec = self.mock if base == MOCK else self.real
        name = "token_mock.json" if base == MOCK else "token_real.json"
        t = jload(name)
        if t and t.get("exp", 0) > time.time() + 600:
            return t["token"]
        for i in range(4):
            r, _ = self._http("POST", base + "/oauth2/tokenP", {"content-type": "application/json"},
                              {"grant_type": "client_credentials", "appkey": key, "appsecret": sec})
            if r.get("access_token"):
                jsave(name, {"token": r["access_token"], "exp": time.time() + int(r.get("expires_in", 86400))})
                return r["access_token"]
            log("토큰 실패", "모의" if base == MOCK else "실전", r.get("error_code") or r.get("msg_cd"), r.get("error_description") or r.get("msg1"))
            time.sleep(65)   # 토큰은 1분에 1번만 발급됨
        raise RuntimeError("토큰 발급 실패")

    def _call(self, base, method, path, tr_id, params, tr_cont="", tries=5):
        key, sec = self.mock if base == MOCK else self.real
        for i in range(tries):
            w = self._next[base] - time.time()
            if w > 0:
                time.sleep(w)
            self._next[base] = time.time() + self.gap[base]
            h = {"content-type": "application/json; charset=utf-8", "authorization": "Bearer " + self._token(base),
                 "appkey": key, "appsecret": sec, "tr_id": tr_id, "custtype": "P", "tr_cont": tr_cont}
            try:
                if method == "GET":
                    r, hd = self._http("GET", base + path + "?" + urllib.parse.urlencode(params), h)
                else:
                    r, hd = self._http("POST", base + path, h, params)
            except Exception as e:
                r, hd = {"rt_cd": "9", "msg_cd": "NET", "msg1": str(e)[:200]}, {}
            if r.get("rt_cd") == "0":
                return r, hd
            msg = "%s %s" % (r.get("msg_cd"), r.get("msg1"))
            if "EGW00123" in msg or "token" in msg.lower() and "expired" in msg.lower():
                jsave("token_mock.json" if base == MOCK else "token_real.json", {})
            if method == "POST":           # 주문은 같은 걸 두 번 내지 않도록 재시도 안 함
                return r, hd
            log("  재시도", i + 1, tr_id, msg)
            time.sleep(1 + i * 2)
        return r, hd

    # ---------- 시세 (실전 서버, 조회만) ----------
    def price(self, code):
        r, _ = self._call(REAL, "GET", "/uapi/domestic-stock/v1/quotations/inquire-price", "FHKST01010100",
                          {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})
        if r.get("rt_cd") != "0":
            raise RuntimeError("현재가 조회 실패 %s %s" % (code, r.get("msg1")))
        o = r["output"]
        return {"price": float(o["stck_prpr"]), "upper": float(o["stck_mxpr"]), "lower": float(o["stck_llam"]),
                "open": float(o.get("stck_oprc") or 0)}

    def chart(self, code, start=None, end=None):
        """일봉(수정주가: 분배금 반영). [(날짜, 시가, 종가)] 오래된 순."""
        end = end or today()
        start = start or C.HISTORY_FROM
        rows = {}
        e = datetime.datetime.strptime(end, "%Y%m%d")
        s0 = datetime.datetime.strptime(start, "%Y%m%d")
        while e >= s0:
            s = max(s0, e - datetime.timedelta(days=130))
            r, _ = self._call(REAL, "GET", "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
                              "FHKST03010100", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code,
                                                "FID_INPUT_DATE_1": s.strftime("%Y%m%d"), "FID_INPUT_DATE_2": e.strftime("%Y%m%d"),
                                                "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "0"})
            if r.get("rt_cd") != "0":
                raise RuntimeError("일봉 조회 실패 %s %s" % (code, r.get("msg1")))
            for x in r.get("output2") or []:
                d = x.get("stck_bsop_date")
                if d and x.get("stck_clpr") and float(x["stck_clpr"]) > 0:
                    rows[d] = (d, float(x["stck_oprc"]), float(x["stck_clpr"]))
            e = s - datetime.timedelta(days=1)
        return [rows[d] for d in sorted(rows)]

    def holidays(self, base_date):
        """base_date 부터 앞으로 며칠간 {날짜: 개장일 여부}. 하루 1번만 부르도록 저장해 둠."""
        cache = jload("holidays.json", {})
        if cache.get("fetched") == today() and base_date in cache.get("days", {}):
            return cache["days"]
        r, _ = self._call(REAL, "GET", "/uapi/domestic-stock/v1/quotations/chk-holiday", "CTCA0903R",
                          {"BASS_DT": base_date, "CTX_AREA_FK": "", "CTX_AREA_NK": ""})
        if r.get("rt_cd") != "0":
            raise RuntimeError("휴장일 조회 실패 %s" % r.get("msg1"))
        days = dict(cache.get("days", {}))
        for x in r.get("output") or []:
            days[x["bass_dt"]] = (x.get("opnd_yn") == "Y")
        jsave("holidays.json", {"fetched": today(), "days": days})
        return days

    # ---------- 계좌 (모의 서버) ----------
    def balance(self):
        """(보유 {코드: {qty, sellable, price, value, name}}, 예수금, 총평가)"""
        hold, fk, nk, cont, out2 = {}, "", "", "", None
        for _ in range(10):
            r, hd = self._call(MOCK, "GET", "/uapi/domestic-stock/v1/trading/inquire-balance", "VTTC8434R",
                               {"CANO": self.cano, "ACNT_PRDT_CD": self.prod, "AFHR_FLPR_YN": "N", "OFL_YN": "",
                                "INQR_DVSN": "02", "UNPR_DVSN": "01", "FUND_STTL_ICLD_YN": "N",
                                "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "00",
                                "CTX_AREA_FK100": fk, "CTX_AREA_NK100": nk}, tr_cont=cont)
            if r.get("rt_cd") != "0":
                raise RuntimeError("잔고 조회 실패 %s" % r.get("msg1"))
            for x in r.get("output1") or []:
                q = int(float(x.get("hldg_qty") or 0))
                if q > 0:
                    hold[x["pdno"]] = {"qty": q, "sellable": int(float(x.get("ord_psbl_qty") or 0)),
                                       "price": float(x.get("prpr") or 0), "value": float(x.get("evlu_amt") or 0),
                                       "name": x.get("prdt_name", "")}
            o2 = r.get("output2") or []
            out2 = o2[0] if isinstance(o2, list) and o2 else (o2 if isinstance(o2, dict) else out2)
            if hd.get("tr_cont") in ("M", "F") and r.get("ctx_area_nk100", "").strip():
                fk, nk, cont = r.get("ctx_area_fk100", ""), r.get("ctx_area_nk100", ""), "N"
            else:
                break
        # 이틀 뒤 들어올 돈까지 계산한 예수금(오늘 사고판 것 반영). 없으면 그냥 예수금
        cash = float(out2.get("prvs_rcdl_excc_amt") or out2.get("dnca_tot_amt") or 0) if out2 else 0.0
        total = float(out2.get("tot_evlu_amt") or 0) if out2 else 0.0
        return hold, cash, total

    def buyable(self, code, price):
        """미수 없이 살 수 있는 수량·금액 (지정가 기준)"""
        r, _ = self._call(MOCK, "GET", "/uapi/domestic-stock/v1/trading/inquire-psbl-order", "VTTC8908R",
                          {"CANO": self.cano, "ACNT_PRDT_CD": self.prod, "PDNO": code, "ORD_UNPR": str(int(price)),
                           "ORD_DVSN": "00", "CMA_EVLU_AMT_ICLD_YN": "N", "OVRS_ICLD_YN": "N"})
        if r.get("rt_cd") != "0":
            raise RuntimeError("매수가능 조회 실패 %s" % r.get("msg1"))
        o = r["output"]
        return int(float(o.get("nrcvb_buy_qty") or 0)), float(o.get("ord_psbl_cash") or 0)

    def orders_today(self, only_open=False):
        """오늘 주문 목록 [{odno, orgno, code, side('buy'/'sell'), qty, filled, left, price}]"""
        out, fk, nk, cont = [], "", "", ""
        d = today()
        for _ in range(20):
            r, hd = self._call(MOCK, "GET", "/uapi/domestic-stock/v1/trading/inquire-daily-ccld", "VTTC0081R",
                               {"CANO": self.cano, "ACNT_PRDT_CD": self.prod, "INQR_STRT_DT": d, "INQR_END_DT": d,
                                "SLL_BUY_DVSN_CD": "00", "PDNO": "", "CCLD_DVSN": "02" if only_open else "00",
                                "INQR_DVSN": "00", "INQR_DVSN_3": "00", "ORD_GNO_BRNO": "", "ODNO": "",
                                "INQR_DVSN_1": "", "CTX_AREA_FK100": fk, "CTX_AREA_NK100": nk,
                                "EXCG_ID_DVSN_CD": "KRX"}, tr_cont=cont)
            if r.get("rt_cd") != "0":
                raise RuntimeError("주문 내역 조회 실패 %s" % r.get("msg1"))
            for x in r.get("output1") or []:
                if x.get("cncl_yn") == "Y":
                    continue
                out.append({"odno": x.get("odno"), "orgno": x.get("ord_gno_brno"), "code": x.get("pdno"),
                            "side": "sell" if x.get("sll_buy_dvsn_cd") == "01" else "buy",
                            "qty": int(float(x.get("ord_qty") or 0)), "filled": int(float(x.get("tot_ccld_qty") or 0)),
                            "left": int(float(x.get("rmn_qty") or 0)), "price": float(x.get("ord_unpr") or 0),
                            "avg": float(x.get("avg_prvs") or 0), "time": x.get("ord_tmd", "")})
            if hd.get("tr_cont") in ("M", "F") and (r.get("ctx_area_nk100") or "").strip():
                fk, nk, cont = r.get("ctx_area_fk100", ""), r.get("ctx_area_nk100", ""), "N"
            else:
                break
        if only_open:
            out = [o for o in out if o["left"] > 0]
        return out

    # ---------- 주문 (모의 서버만) ----------
    def _order_guard(self, base, tr_id):
        if base != MOCK or "openapivts" not in base or not tr_id.startswith("V"):
            raise OrderBlocked("실전 주문은 막혀 있음")

    def order(self, side, code, qty, price=None):
        """price=None 이면 시장가. 주문번호 반환."""
        tr_id = "VTTC0011U" if side == "sell" else "VTTC0012U"
        self._order_guard(MOCK, tr_id)
        body = {"CANO": self.cano, "ACNT_PRDT_CD": self.prod, "PDNO": code,
                "ORD_DVSN": "01" if price is None else "00", "ORD_QTY": str(int(qty)),
                "ORD_UNPR": "0" if price is None else str(int(price)), "EXCG_ID_DVSN_CD": "KRX",
                "SLL_TYPE": "01" if side == "sell" else "", "CNDT_PRIC": ""}
        r, _ = self._call(MOCK, "POST", "/uapi/domestic-stock/v1/trading/order-cash", tr_id, body)
        if r.get("rt_cd") != "0":
            raise RuntimeError("주문 거절: %s %s" % (r.get("msg_cd"), r.get("msg1")))
        o = r.get("output") or {}
        return {"odno": o.get("ODNO"), "orgno": o.get("KRX_FWDG_ORD_ORGNO")}

    def cancel(self, odno, orgno):
        tr_id = "VTTC0013U"
        self._order_guard(MOCK, tr_id)
        body = {"CANO": self.cano, "ACNT_PRDT_CD": self.prod, "KRX_FWDG_ORD_ORGNO": orgno, "ORGN_ODNO": odno,
                "ORD_DVSN": "00", "RVSE_CNCL_DVSN_CD": "02", "ORD_QTY": "0", "ORD_UNPR": "0",
                "QTY_ALL_ORD_YN": "Y", "EXCG_ID_DVSN_CD": "KRX"}
        r, _ = self._call(MOCK, "POST", "/uapi/domestic-stock/v1/trading/order-rvsecncl", tr_id, body)
        return r.get("rt_cd") == "0", r.get("msg1")
