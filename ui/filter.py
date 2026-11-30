"""Filter in der Seitenleiste. Der Zustand wird in der Adresszeile (URL) gespeichert."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.auswertung import FILTER_SPALTEN, Filter

MEHRFACH = {
    "gebiete": "Gebiet",
    "bps": "Business Partner",
    "vls": "Vertriebsleiter",
    "staedte": "Stadt",
    "filialen": "Filiale",
    "artikel": "Artikel",
    "produktgruppen": "Produktgruppe",
}


def _aus_url_laden(jahre: list[int]) -> None:
    """Beim ersten Aufruf der Sitzung: Filter aus der URL übernehmen."""
    if st.session_state.get("_filter_geladen"):
        return
    qp = st.query_params
    try:
        jahr = int(qp.get("jahr", max(jahre)))
    except ValueError:
        jahr = max(jahre)
    st.session_state["f_jahr"] = jahr if jahr in jahre else max(jahre)
    try:
        von, bis = int(qp.get("kw_von", 1)), int(qp.get("kw_bis", 53))
        st.session_state["f_kw"] = (max(1, min(von, 53)), max(1, min(bis, 53)))
    except ValueError:
        pass
    for name in MEHRFACH:
        werte = qp.get_all(name)
        if werte:
            st.session_state[f"f_{name}"] = werte
    st.session_state["_filter_geladen"] = True


def _zuruecksetzen() -> None:
    for k in list(st.session_state):
        if k.startswith("f_"):
            del st.session_state[k]
    st.query_params.clear()
    st.session_state["_filter_geladen"] = True


def filter_vormerken(name: str, werte: list[str]) -> None:
    """Setzt einen Filter beim nächsten Durchlauf (z. B. nach Klick auf die Karte).

    Direktes Setzen ist nicht möglich, weil das Filterfeld in diesem Durchlauf schon gezeichnet wurde.
    """
    st.session_state.setdefault("_filter_vorgemerkt", {})[name] = werte


def filter_seitenleiste(df: pd.DataFrame) -> Filter:
    jahre = sorted(int(j) for j in df["jahr"].unique())
    _aus_url_laden(jahre)
    for name, werte in st.session_state.pop("_filter_vorgemerkt", {}).items():
        st.session_state[f"f_{name}"] = werte

    sb = st.sidebar
    sb.markdown("### Filter")
    if st.session_state.get("f_jahr") not in jahre:
        st.session_state["f_jahr"] = max(jahre)
    jahr = sb.selectbox("Jahr", jahre[::-1], key="f_jahr",
                        help="Verglichen wird immer mit denselben Kalenderwochen des Vorjahres.")

    max_kw = int(df.loc[df["jahr"] == jahr, "kw"].max())
    if "f_kw" not in st.session_state:
        st.session_state["f_kw"] = (1, max_kw)
    kw_von, kw_bis = sb.slider("Kalenderwoche", 1, 53, key="f_kw")

    bereich = df[df["jahr"].isin([jahr, jahr - 1])]
    werte: dict[str, list[str]] = {}
    for name, titel in MEHRFACH.items():
        optionen = sorted(bereich[FILTER_SPALTEN[name]].dropna().astype(str).unique())
        key = f"f_{name}"
        if key in st.session_state:  # nur gültige Werte behalten (sonst Fehler im Widget)
            st.session_state[key] = [v for v in st.session_state[key] if v in optionen]
        werte[name] = sb.multiselect(titel, optionen, key=key, placeholder="Alle")

    sb.button("Filter zurücksetzen", on_click=_zuruecksetzen, width="stretch")

    # Zustand in die URL schreiben (z. B. zum Teilen eines Links)
    url = {"jahr": str(jahr), "kw_von": str(kw_von), "kw_bis": str(kw_bis)}
    url.update({k: v for k, v in werte.items() if v})
    st.query_params.from_dict(url)

    return Filter(jahr=jahr, kw_von=kw_von, kw_bis=kw_bis, **werte)
