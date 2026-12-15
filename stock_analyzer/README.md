# 06 종목분석기 (영업팀용 안내)

**무엇인가**: 종목 검색 → 캔들차트에 지지선/저항선과 매수·매도 포인트를 표시하고, 기술적 지표·거래량/수급·뉴스·재무·종합 판단(5축 점수 + 핵심 가격대)을 보여주는 Streamlit 웹 프로그램. 데이터는 네이버 증권 공개 API와 구글 뉴스 RSS에서 실시간으로 가져온다 (인터넷 필요). **고객 비용 0원**: 유료 API·API 키·회원가입·구독·증권사 API·KRX 로그인 전혀 없음. requirements.txt의 패키지도 전부 무료 오픈소스.

**배포 방법**: 이 폴더에서 `_work/` 와 `__pycache__/` 를 제외한 파일 전체를 zip으로 묶어 전달한다.
고객은 Python(3.10+)을 설치한 뒤 `run.bat` 더블클릭 → 브라우저가 `http://localhost:8503` 으로 열린다. 자세한 안내는 `설치및실행방법.md` (고객용) 참고.

**파일 구성**
- `app.py` — 화면(Streamlit). `indicators.py` — 지표·지지저항·시그널·점수 계산(순수 함수). `naver_data.py` — 네이버 증권 데이터 모듈(common 복사본, 독립 실행).
- `run.bat` — 더블클릭 실행(패키지 자동 설치 + 브라우저 오픈). `requirements.txt` — 의존 패키지.
- `test_indicators.py` — 지표 함수 테스트 (`python test_indicators.py`).

**Streamlit Community Cloud(무료) 배포**: 이 폴더(`_work/` 제외)를 GitHub 공개/비공개 저장소에 올리고 share.streamlit.io 에서 New app → 저장소 선택 → Main file `app.py` → Deploy. `requirements.txt`(버전 고정)와 `.streamlit/config.toml`(테마·headless)이 이미 들어 있다. 서버 시간대가 UTC여도 앱은 한국 시간 기준으로 동작한다. 모바일 폭에서는 KPI·표가 세로로 쌓이고 표는 핵심 컬럼만 보인다.

**개발자 실행**: `python -m streamlit run app.py --server.port 8503 --server.headless true`

**주의**: 브랜딩(채널명·로고)은 포함하지 않았다. 종합 판단·매수/매도 포인트는 규칙 기반 참고 정보이며 화면 하단에 면책 문구가 항상 표시된다.
