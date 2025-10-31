import streamlit as st

st.set_page_config(page_title="Protein Expression Search – Analytics", layout="wide")

st.markdown("<h1>Protein Expression Search</h1>", unsafe_allow_html=True)
st.caption("This sub-dashboard will display GA4 analytics for the Protein Expression Search.")

st.info("Analytics visualizations for this page will be added soon.")

col1, col2, col3, col4 = st.columns(4)
for c in (col1, col2, col3, col4):
    with c:
        st.metric("Placeholder Metric", "0", "0%")
