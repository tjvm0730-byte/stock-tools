import streamlit as st

st.set_page_config(page_title="주식 분석 도구", page_icon="📈", layout="wide")

radar = st.Page("flow_radar/app.py", title="수급 레이더", icon="📡", url_path="radar", default=True)
analyzer = st.Page("stock_analyzer/app.py", title="종목분석기", icon="📈", url_path="analyzer")
pg = st.navigation([radar, analyzer], position="hidden")

c1, c2 = st.columns(2)
with c1:
    st.page_link(radar, label="📡 외국인·기관 수급 레이더", use_container_width=True)
with c2:
    st.page_link(analyzer, label="📈 종목분석기", use_container_width=True)

pg.run()
