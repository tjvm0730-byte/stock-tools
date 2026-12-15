# stock-tools

무료 주식 분석 도구 2종 (Streamlit). 네이버 증권 공개 데이터 사용, 별도 비용·API 키 없음.

| 앱 | 진입 파일 | 설명 |
|---|---|---|
| 외국인·기관 수급 레이더 | `flow_radar/app.py` | 외국인·기관 순매수 TOP, 쌍끌이, 연속 순매수 스캐너, 종목별 수급 |
| 종목분석기 | `stock_analyzer/app.py` | 종목 검색 → 차트(지지·저항선, 매수·매도 포인트), 지표, 수급, 뉴스, 재무, 종합 판단 |

## Streamlit Community Cloud 배포
앱마다 New app → 이 저장소 / `main` 브랜치 → Main file path 에 위 진입 파일 경로 입력 → Deploy.

## 로컬 실행
각 폴더의 `run.bat` 더블클릭 (설치 안내: 각 폴더의 `설치및실행방법.md`).

본 도구는 투자 참고용이며 특정 종목의 매수·매도 권유가 아닙니다.
