# -*- coding: utf-8 -*-
"""설정값. 숫자는 백테스트에서 확정한 그대로 (바꾸려면 사용자와 먼저 합의)."""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.environ.get("ETF_AUTO_ENV", r"C:\MoneyPrinter\.env")
STATE = os.environ.get("ETF_AUTO_STATE", os.path.join(ROOT, "state"))
LOGS = os.path.join(ROOT, "logs")
CARDS = os.path.join(ROOT, "cards")
for _d in (STATE, LOGS, CARDS):
    os.makedirs(_d, exist_ok=True)

# 종목 (이 4개 말고는 절대 주문하지 않음)
STOCK = "360750"                      # TIGER 미국S&P500
SAFE = {"148070": 1 / 3,              # KIWOOM 국고채10년
        "132030": 1 / 3,              # KODEX 골드선물(H)
        "261240": 1 / 3}              # KODEX 미국달러선물
NAMES = {"360750": "TIGER 미국S&P500", "148070": "KIWOOM 국고채10년",
         "132030": "KODEX 골드선물(H)", "261240": "KODEX 미국달러선물"}
SHORT = {"360750": "S&P500", "148070": "국고채10년", "132030": "금", "261240": "달러"}
ALLOWED = (STOCK,) + tuple(SAFE)

# 규칙
MA_LONG = 200        # 월말 종가가 이 평균선 아래면 쉼
MA_SCOUT = 20        # 쉬는 동안 종가가 이 평균선을 아래→위로 넘으면 정찰병
SCOUT_FRAC = 0.5     # 정찰병 크기
DROP = 0.15          # 그달 기준가 대비 이만큼 떨어지면 비상 매도
HISTORY_FROM = "20200801"   # 360750 상장 직후부터 기록을 다시 계산

# 주문
ORDER_START = (9, 5)       # 주문 시작
SELL_WAIT_MIN = 30         # 매도 체결 기다리는 최대 시간(분)
REORDER_MIN = 10           # 지정가 매수 다시 걸기 간격(분)
LIMIT_UP = 0.005           # 매수 지정가 = 현재가 +0.5%
MARKET_AT = (14, 30)       # 이때까지 안 산 것은 시장가
ORDER_END = (15, 0)        # 이후에는 새로 시작 안 함(다음 거래일로 넘김)
DECIDE_AT = (15, 40)       # 판단 시각
MOVE_LIMIT = 0.10          # 판단 가격보다 10% 넘게 달라지면 매수 멈추고 물어봄(매도는 안 막음)
CASH_BUFFER = 0.01         # 수수료·호가 대비 현금 1% 남김
MAX_ORDERS_PER_DAY = 40    # 하루 주문 건수 상한(30건에 알림)
MAX_ORDER_SHARE = 1.05     # 한 주문 금액이 총자산의 105%를 넘으면 막음
