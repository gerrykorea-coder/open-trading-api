# -*- coding: utf-8 -*-
# 조회만 함(주문 안 냄): 모의계좌 금액 항목들을 한투가 주는 그대로 보여줌. 계좌번호·키는 안 보임.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kis as K
k = K.KIS()
r, _ = k._call(K.MOCK, "GET", "/uapi/domestic-stock/v1/trading/inquire-balance", "VTTC8434R",
               {"CANO": k.cano, "ACNT_PRDT_CD": k.prod, "AFHR_FLPR_YN": "N", "OFL_YN": "", "INQR_DVSN": "02", "UNPR_DVSN": "01",
                "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "00", "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""})
o2 = (r.get("output2") or [{}])[0]
print("[잔고 조회]")
for f, n in (("dnca_tot_amt", "예수금 총금액"), ("nxdy_excc_amt", "다음날 정산 금액"), ("prvs_rcdl_excc_amt", "이틀 뒤 정산 금액"),
             ("thdt_buy_amt", "오늘 산 금액"), ("thdt_sll_amt", "오늘 판 금액"), ("thdt_tlex_amt", "오늘 수수료"), ("tot_evlu_amt", "총평가")):
    print(" ", n, o2.get(f))
for code, price in (("148070", 110000), ("132030", 21000), ("261240", 13700)):
    for dv, nm in (("00", "지정가"), ("01", "시장가")):
        r, _ = k._call(K.MOCK, "GET", "/uapi/domestic-stock/v1/trading/inquire-psbl-order", "VTTC8908R",
                       {"CANO": k.cano, "ACNT_PRDT_CD": k.prod, "PDNO": code, "ORD_UNPR": str(price if dv == "00" else 0),
                        "ORD_DVSN": dv, "CMA_EVLU_AMT_ICLD_YN": "N", "OVRS_ICLD_YN": "N"})
        o = r.get("output") or {}
        print("[매수가능 %s %s]" % (code, nm), "주문가능현금", o.get("ord_psbl_cash"), "/ 미수없는매수금액", o.get("nrcvb_buy_amt"),
              "/ 수량", o.get("nrcvb_buy_qty"), "/ 최대매수금액", o.get("max_buy_amt"), "/ 계산단가", o.get("psbl_qty_calc_unpr"), r.get("msg1", ""))
