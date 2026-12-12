# 종목 분석 절차 (TradingAgents 틀을 옮긴 것)

TradingAgents(Tauric Research, Apache-2.0)의 **full-analysis** 방식을 이 저장소에서 Claude가 직접 돌리도록 옮겼다.
원본은 별도 API 키(Tauric/OpenAI 등)로 도는 터미널 프로그램이라 그대로 쓰지 않고, 같은 분석 틀과 계산을
공식 무료 데이터(SEC EDGAR, Yahoo 일봉)로 다시 만들었다. 매매는 하지 않고 분석과 의견만 낸다.

## 요청 방법
채팅에 이렇게 쓰면 된다.
- `종목 분석: TSLA` — 전체 분석(아래 7단계) + PDF
- `종목 분석: NVDA, 비교군 AMD AVGO INTC` — 비교군을 직접 지정
- `종목 분석: AAPL, 6개월 관점` — 의견의 기간을 지정(기본 12개월)

## 7단계
| 단계 | 담당(원본의 전문가) | 하는 일 | 도구 |
|---|---|---|---|
| 1 | 데이터 | 가격 2년·벤치마크·금리·VIX, SEC 분기/연간 재무, 최근 공시 목록 | `python3 analysis/analyze.py TICKER` |
| 2 | Equity Research | 사업·실적(일회성 항목 분리)·현금흐름·재무상태, 공시 원문(10-Q/8-K/Form 4) 확인, 컨센서스·목표가 | SEC 원문, 웹 검색 |
| 3 | 밸류에이션 | 동종 배수 비교 + DCF(CAPM 할인율, 민감도 표, **현재가가 가정하는 성장률 역산**) | `python3 analysis/comps.py TICKER 비교군...` |
| 4 | Quant Research | 기간별 수익률, 변동성(20일 vs 1년), 최대낙폭, 베타, 기술지표(이평·RSI·MACD·ADX·볼린저·ATR)와 교차 날짜 | analyze.py 결과 |
| 5 | Macro Strategy | 금리·금리차·VIX·시장 국면 점수와 이 종목에 닿는 경로 | analyze.py + `history/regime.py` |
| 6 | Risk Analysis + 시나리오 | 가격·재무·이벤트 위험, 약세/기본/강세 시나리오(동인·가격 범위·조기 신호) | 위 결과 종합 |
| 7 | Thesis review | 반대 논리(가장 강한 반론), 사전 부검("1년 뒤 틀렸다면 왜"), 컨센서스와의 차이 → 의견 확정 | - |

## 의견 5단계 (기간과 함께만 의미가 있음)
| 의견 | 뜻 |
|---|---|
| Buy | 강한 확신, 진입·추가 |
| Overweight | 우호적, 점진적으로 비중 확대 |
| Hold | 보유 유지 |
| Underweight | 비중 축소·일부 차익, 미보유면 신규 매수 회피 |
| Sell | 정리·회피 |

의견은 `analysis/decisions.csv`에 기록하고 `python3 analysis/check_decisions.py`로 기간이 지나면 벤치마크 대비로 채점한다.
틀린 의견은 `lessons.md`로 옮겨 다음 분석에 반영한다(원본의 record_decision).

## 원칙
- 숫자마다 **출처와 기간**을 붙인다. 계산한 값은 "계산"이라고 쓴다. 추론은 추론이라고 표시한다.
- 일회성 항목(관세 환급, 규제 크레딧 환입 등)은 분리해서 실질 수익성을 본다.
- DCF는 목표가가 아니라 **가정의 범위**로 읽는다. 현재가가 가정하는 성장률이 더 유용하다.
- 모의투자 규칙(`lessons.md`, `knowledge/`)과 충돌하면 규칙이 우선: 국면 점수, 비용 0.6% 대비 기대수익 3% 이상, 손절 후 5거래일 재진입 금지.
- 빠진 데이터(예: 무료 컨센서스 추정치 없음)는 보고서에 "확인 못 함"으로 남긴다.

## 결과물
`analysis/reports/<TICKER>/<날짜>/` 아래 `data.md`(원자료), `comps.md`(동종 비교), `report.md`·`report.pdf`(보고서).
PDF: `sh analysis/tools/make_pdf.sh analysis/reports/TSLA/2026-12-11/report.md "TSLA 종목 분석"`

## 한계
- 컨센서스 추정치·목표가는 무료 API가 없어 웹 검색 보도로 확인한다(출처 표기).
- SEC XBRL은 미국 상장 보통주만 해당. 외국 기업(20-F, IFRS)은 재무 표가 비거나 일부만 나온다.
- Yahoo 일봉은 비공식 API. 실전 전환 시 증권사 공식 데이터로 교체(LIVE_READINESS 참조).
