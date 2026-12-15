# stock-tools

무료 주식 분석 도구 2종을 하나의 Streamlit 앱으로 묶은 저장소. 네이버 증권 공개 데이터 사용, 별도 비용·API 키 없음.

| 메뉴 | 코드 | 설명 |
|---|---|---|
| 수급 레이더 | `flow_radar/app.py` | 외국인·기관 순매수 TOP, 쌍끌이, 연속 순매수 스캐너, 종목별 수급 |
| 종목분석기 | `stock_analyzer/app.py` | 종목 검색 → 차트(지지·저항선, 매수·매도 포인트), 지표, 수급, 뉴스, 재무, 종합 판단 |

진입 파일은 `streamlit_app.py` (상단 메뉴로 두 도구 전환). Community Cloud 무료 플랜은 비공개 저장소 앱을 1개만 허용하므로 하나로 묶었다.

## Streamlit Community Cloud 배포
New app → 이 저장소 / `main` 브랜치 → Main file path `streamlit_app.py` → Deploy.

## 로컬 실행
```
pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```
(각 폴더의 `run.bat`은 PC 단독 배포용 원본 기준이며, 이 저장소의 복사본은 패키지 import 방식이라 루트에서 실행한다.)

본 도구는 투자 참고용이며 특정 종목의 매수·매도 권유가 아닙니다.
