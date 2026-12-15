# 05. 외국인·기관 수급 레이더 (영업팀용 안내)

**무엇인가**: 무료 자료 신청 랜딩 페이지 ⑤번 항목의 결과물. 고객 PC에서 더블클릭으로 실행되는 Streamlit 프로그램으로, 네이버 증권 데이터를 받아 외국인·기관 순매수 TOP 20, 쌍끌이 종목, 연속 순매수 스캐너, 종목별 상세 수급, 시장 전체 수급 흐름을 보여준다. 브랜딩(로고·채널명)은 넣지 않았으므로 필요하면 `app.py` 상단 `st.title` 문구와 사이드바 제목만 바꾸면 된다.

**비용**: 고객 부담 0원. 유료 API·API 키·회원가입·구독·KRX 로그인·증권사 API를 전혀 쓰지 않고 Python + Streamlit + 네이버 증권 공개 API(naver_data.py)만 사용한다. requirements.txt의 패키지(streamlit, plotly, pandas, pyarrow, requests, feedparser)는 모두 무료 오픈소스다.

**배포 방법**
1. 이 폴더 전체를 ZIP으로 압축해 고객에게 전달한다. 단, `data_cache/`와 `_work/` 폴더는 지우고 보낸다(없어도 자동 생성됨).
2. 고객은 `설치및실행방법.md`를 따라 Python 설치 → `run.bat` 더블클릭. 첫 실행 때 `requirements.txt`의 패키지가 자동 설치된다(인터넷 필요).
3. 포트 8502를 쓴다. 고객 PC에서 다른 Streamlit 프로그램(예: 종목분석기 8503)과 동시에 실행 가능.

**Streamlit Community Cloud(무료) 배포 — 고객이 핸드폰 브라우저로도 보게 할 때**
1. GitHub 무료 계정으로 새 저장소를 만들고 이 폴더의 `app.py`, `naver_data.py`, `requirements.txt`, `.streamlit/config.toml`을 올린다(`data_cache/`, `_work/`, `run.bat`은 올리지 않아도 됨).
2. https://share.streamlit.io 에 GitHub로 로그인 → "Create app" → 저장소·브랜치 선택, Main file path는 `app.py`, Python version 3.11.
3. 배포 후 나오는 `https://<앱이름>.streamlit.app` 주소를 고객에게 전달한다. 첫 접속자가 "데이터 수집 시작"을 누르면 서버 메모리와 디스크에 1시간 캐시되어 다른 접속자는 재수집 없이 바로 본다.
4. 클라우드 기본 수집 종목 수는 KOSPI 200 + KOSDAQ 100(자원 고려). 사이드바에서 조절 가능. 무료 플랜 앱은 일정 시간 접속이 없으면 잠들며 다음 접속 때 다시 깨어난다(캐시는 사라질 수 있음).
5. 모바일: 화면 상단의 탭(수급 레이더/연속 순매수/종목 상세/시장 흐름)으로 전환하고, 표는 핵심 컬럼만 보이며 "전체 컬럼 보기"를 펼치면 전체가 나온다.

**파일 구성**
- `app.py` — 프로그램 본체(4개 화면, 사이드바 메뉴)
- `naver_data.py` — 네이버 증권 데이터 모듈(공통 모듈 복사본, 단독 동작)
- `run.bat` — 더블클릭 실행기(패키지 자동 설치 + 브라우저 자동 오픈)
- `requirements.txt`(버전 고정), `.streamlit/config.toml`(테마·headless), `설치및실행방법.md`(고객용), `README.md`(이 문서)
- `data_cache/` — 실행 시 자동 생성. `investor_YYYYMMDD.parquet`(수급), `universe_YYYYMMDD.parquet`(종목 목록), `meta_YYYYMMDD.json`, `industry_map.parquet`(업종 매핑, 7일 캐시)

**데이터 기준**: 네이버 증권 모바일 API. 순매수 금액은 수량×종가 추정치(억원). 당일 수급은 장 마감 후 저녁에 확정되므로 고객에게 "저녁 이후 새로고침" 안내가 필요하다. 2026-12-15 기준 실제 데이터로 4개 화면 모두 동작 확인했다.

**현재 폴더 상태**: 제작 테스트용으로 `data_cache/`에 KOSPI 60 + KOSDAQ 30 종목(2026-12-15 수집, 최근 거래일 12-14) 캐시와 업종 매핑이 들어 있다. 고객 배포 전에 `data_cache/`와 `_work/`를 지우면 고객 첫 실행 시 기본 200/100으로 새로 수집된다.

**주의**: 네이버 API 사양이 바뀌면 `naver_data.py` 수정이 필요하다. 수집은 4스레드로 종목당 약 0.1~0.3초 걸린다(450종목 기준 약 1분).
