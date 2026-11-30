"""A.T.U Abverkaufs-Dashboard – Startpunkt.

Start:  streamlit run app.py
"""

import streamlit as st

from ui.common import anmelden, nachholen, stil_laden

st.set_page_config(page_title="A.T.U Abverkauf", page_icon="📈", layout="wide")
stil_laden()

if not anmelden():
    st.stop()

nachholen()

seiten = st.navigation([
    st.Page("seiten/dashboard.py", title="Dashboard", icon=":material/insights:", default=True),
    st.Page("seiten/datenimport.py", title="Datenimport", icon=":material/upload_file:"),
    st.Page("seiten/stammdaten.py", title="Stammdaten", icon=":material/storefront:"),
    st.Page("seiten/datenhistorie.py", title="Datenhistorie", icon=":material/history:"),
])

with st.sidebar:
    st.markdown("<div class='marke'>A.T.U · ABVERKAUF</div>", unsafe_allow_html=True)

seiten.run()

with st.sidebar:
    st.divider()
    if st.button("Abmelden", icon=":material/logout:", width="stretch"):
        st.session_state.clear()
        st.rerun()
