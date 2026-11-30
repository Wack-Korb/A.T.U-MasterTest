"""Stammdaten: Filialen, Artikel & Preise, Aktualisieren per Excel, Änderungsprotokoll."""

from datetime import date

import pandas as pd
import streamlit as st

from core import export, format, stammdaten as sd
from core.importer import datei_hash
from ui.common import verbindung

st.title("Stammdaten")
conn = verbindung()

FILIAL_BEARBEITBAR = [f for f in sd.FILIAL_FELDER if f != "filial_id"]


def meldung_anzeigen():
    m = st.session_state.pop("sd_meldung", None)
    if m:
        st.success(m, icon=":material/check_circle:")


def suche(df: pd.DataFrame, text: str) -> pd.DataFrame:
    if not text:
        return df
    maske = df.astype(str).apply(lambda s: s.str.contains(text, case=False, regex=False)).any(axis=1)
    return df[maske]


def unterschiede(alt: pd.DataFrame, neu: pd.DataFrame, schluessel: str, felder: list[str]) -> list[dict]:
    """Vergleicht Editor-Inhalt mit dem Ausgangsstand (gleiche Zeilen)."""
    aenderungen = []
    for i in alt.index:
        for f in felder:
            a, n = alt.at[i, f], neu.at[i, f]
            a = None if (a is None or (isinstance(a, float) and pd.isna(a)) or a == "") else a
            n = None if (n is None or (isinstance(n, float) and pd.isna(n)) or n == "") else n
            if a != n:
                aenderungen.append({"schluessel": alt.at[i, schluessel], "feld": f, "neu": n})
    return aenderungen


meldung_anzeigen()
tab_f, tab_a, tab_upd, tab_log = st.tabs(
    ["Filialen", "Artikel & Preise", "Aktualisieren (Excel)", "Änderungsprotokoll"])

# ================================================================= Filialen
with tab_f:
    filialen = sd.lade_filialen(conn)
    if not filialen:
        st.info("Noch keine Filialen vorhanden. Bitte im Tab „Aktualisieren (Excel)“ die "
                "Master-Datei hochladen (Erstbefüllung).")
    else:
        df_f = pd.DataFrame(filialen.values())[list(sd.FILIAL_FELDER)]
        aktiv = (df_f["status"].str.lower() == "aktiv").sum()
        st.caption(f"{len(df_f)} Filialen, davon {aktiv} aktiv. Änderungen direkt in der Tabelle "
                   "vornehmen und mit „Änderungen speichern“ übernehmen.")
        such = st.text_input("Suchen", key="such_f", placeholder="z. B. Filial-ID, Ort, Vertriebsleiter …")
        teil = suche(df_f, such).reset_index(drop=True)
        spalten_cfg = {f: st.column_config.TextColumn(t) for f, t in sd.FILIAL_FELDER.items()}
        spalten_cfg["status"] = st.column_config.SelectboxColumn("Status", options=["aktiv", "inaktiv"])
        bearbeitet = st.data_editor(
            teil, column_config=spalten_cfg, disabled=["filial_id"], hide_index=True,
            num_rows="fixed", width="stretch", height=460, key=f"ed_f_{such}_{len(teil)}",
        )
        aenderungen = unterschiede(teil, bearbeitet, "filial_id", FILIAL_BEARBEITBAR)
        if st.button(f"Änderungen speichern ({len(aenderungen)})", type="primary",
                     disabled=not aenderungen, key="speichern_f"):
            n = sd.aendern(conn, "filialen", aenderungen)
            st.session_state["sd_meldung"] = f"{n} Änderung(en) gespeichert."
            st.rerun()

        with st.expander("Mehrfachbearbeitung – z. B. neuen Vertriebsleiter für ein ganzes Gebiet"):
            auswahl_nach = st.selectbox("Filialen auswählen nach",
                                        ["gebiet", "vertriebsleiter", "bp1", "bp2", "bezirk", "ort", "filial_id"],
                                        format_func=lambda x: sd.FILIAL_FELDER[x])
            optionen = sorted(v for v in df_f[auswahl_nach].unique() if v)
            gewaehlt = st.multiselect("Werte", optionen, key=f"mb_werte_{auswahl_nach}")
            betroffen = df_f[df_f[auswahl_nach].isin(gewaehlt)]["filial_id"].tolist()
            c1, c2 = st.columns(2)
            feld = c1.selectbox("Feld ändern", FILIAL_BEARBEITBAR, format_func=lambda x: sd.FILIAL_FELDER[x],
                                index=FILIAL_BEARBEITBAR.index("vertriebsleiter"))
            wert = c2.text_input("Neuer Wert", key="mb_wert")
            st.caption(f"Betroffen: **{len(betroffen)} Filiale(n)**")
            if st.button(f"Für {len(betroffen)} Filiale(n) übernehmen", disabled=not betroffen,
                         type="primary", key="mb_los"):
                n = sd.mehrfach_aendern(conn, betroffen, feld, wert)
                st.session_state["sd_meldung"] = (f"{sd.FILIAL_FELDER[feld]} bei {n} Filiale(n) geändert.")
                st.rerun()

    with st.expander("Neue Filiale anlegen"):
        with st.form("neu_f", clear_on_submit=True):
            spalten = st.columns(3)
            eingaben = {}
            for i, (f, titel) in enumerate(sd.FILIAL_FELDER.items()):
                if f == "status":
                    eingaben[f] = spalten[i % 3].selectbox(titel, ["aktiv", "inaktiv"])
                else:
                    eingaben[f] = spalten[i % 3].text_input(titel + (" *" if f == "filial_id" else ""))
            if st.form_submit_button("Anlegen", type="primary"):
                try:
                    sd.neu_anlegen(conn, "filialen", eingaben)
                    st.session_state["sd_meldung"] = f"Filiale {eingaben['filial_id']} angelegt."
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))

# ================================================================= Artikel & Preise
with tab_a:
    artikel = sd.lade_artikel(conn)
    jahre = sd.preisjahre(conn)
    if jahre:
        jahre = sorted(set(jahre) | {max(jahre) + 1})   # leere Spalte für das nächste Jahr
    else:
        jahre = [date.today().year]
    preis_felder = [f"{art}_{j}" for j in sorted(jahre, reverse=True) for art in ("uvp", "ek")]

    if not artikel:
        st.info("Noch keine Artikel vorhanden. Bitte im Tab „Aktualisieren (Excel)“ die "
                "Master-Datei hochladen (Erstbefüllung).")
    else:
        zeilen = [{**{f: a.get(f, "") for f in sd.ARTIKEL_FELDER},
                   **{p: a.get(p) for p in preis_felder}} for a in artikel.values()]
        df_a = pd.DataFrame(zeilen)
        for p in preis_felder:
            df_a[p] = pd.to_numeric(df_a[p], errors="coerce")
        st.caption(f"{len(df_a)} Artikel. Umsatz = Menge × UVP (ohne MwSt) des Verkaufsjahres. "
                   f"Die Spalten für {max(jahre)} sind für neue Preise vorbereitet.")
        such_a = st.text_input("Suchen", key="such_a", placeholder="z. B. ATU-Ref, Name, Produktgruppe …")
        teil_a = suche(df_a, such_a).reset_index(drop=True)
        gruppen = sorted({*df_a["produktgruppe"].dropna(), "A1", "P21S", "CW", "Zubehör", "Bars"} - {""})
        cfg_a = {f: st.column_config.TextColumn(t) for f, t in sd.ARTIKEL_FELDER.items()}
        cfg_a["produktgruppe"] = st.column_config.SelectboxColumn("Produktgruppe", options=gruppen)
        for p in preis_felder:
            cfg_a[p] = st.column_config.NumberColumn(sd.feldname("artikel", p), format="%.2f €",
                                                     min_value=0.0, step=0.01)
        bearbeitet_a = st.data_editor(
            teil_a, column_config=cfg_a, disabled=["atu_ref"], hide_index=True, num_rows="fixed",
            width="stretch", height=460, key=f"ed_a_{such_a}_{len(teil_a)}",
        )
        aenderungen_a = unterschiede(teil_a, bearbeitet_a, "atu_ref",
                                     [f for f in sd.ARTIKEL_FELDER if f != "atu_ref"] + preis_felder)
        if st.button(f"Änderungen speichern ({len(aenderungen_a)})", type="primary",
                     disabled=not aenderungen_a, key="speichern_a"):
            n = sd.aendern(conn, "artikel", aenderungen_a)
            st.session_state["sd_meldung"] = f"{n} Änderung(en) gespeichert."
            st.rerun()

    with st.expander("Neuen Artikel anlegen"):
        with st.form("neu_a", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            ref = c1.text_input("ATU-Ref *")
            wack = c2.text_input("Dr. Wack-Ref")
            name = c3.text_input("Artikelname")
            gruppe = c1.selectbox("Produktgruppe", ["(automatisch aus Dr. Wack-Ref)", "A1", "P21S", "CW",
                                                    "Zubehör", "Bars"])
            jahr = c2.number_input("Preisjahr", min_value=2020, max_value=2100, value=date.today().year)
            uvp = c3.number_input("UVP ohne MwSt (€)", min_value=0.0, step=0.01, format="%.2f")
            notiz = st.text_input("Notiz")
            if st.form_submit_button("Anlegen", type="primary"):
                daten = {"atu_ref": ref, "wack_ref": wack, "name": name, "notiz": notiz,
                         "produktgruppe": "" if gruppe.startswith("(") else gruppe}
                if uvp:
                    daten[f"uvp_{int(jahr)}"] = uvp
                try:
                    sd.neu_anlegen(conn, "artikel", daten)
                    st.session_state["sd_meldung"] = f"Artikel {ref} angelegt."
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))

# ================================================================= Aktualisieren
with tab_upd:
    st.markdown(
        "Lade eine Excel-Datei mit aktuellen Stammdaten hoch – z. B. die **Master-Datei** "
        "(Blätter „Filialen mit Gebieten (neu)“ und „ATU Preise“) oder eine einfache Tabelle mit der "
        "Spalte **Filial-ID** bzw. **ATU-Ref**. Vor dem Übernehmen siehst du alle Änderungen. "
        "Es werden nur Spalten verglichen, die in der Datei vorkommen."
    )
    datei = st.file_uploader("Stammdaten-Datei (.xlsx / .xlsm)", type=["xlsx", "xlsm"],
                             key=f"sd_upload_{st.session_state.get('sd_upload_nr', 0)}")
    if datei is not None:
        inhalt = datei.getvalue()
        sha = datei_hash(inhalt)
        if st.session_state.get("sd_datei_sha") != sha:
            try:
                with st.spinner("Datei wird gelesen …"):
                    st.session_state["sd_gelesen"] = sd.lies_stammdaten_datei(inhalt)
                st.session_state["sd_datei_sha"] = sha
            except ValueError as e:
                st.session_state.pop("sd_gelesen", None)
                st.session_state.pop("sd_datei_sha", None)
                st.error(str(e))

        gelesen = st.session_state.get("sd_gelesen")
        if gelesen is not None:
            vorschauen = [v for v in (sd.vorschau_filialen(conn, gelesen), sd.vorschau_artikel(conn, gelesen)) if v]
            fehlende_inaktiv = False
            for v in vorschauen:
                titel = "Filialen" if v.tabelle == "filialen" else "Artikel & Preise"
                schluessel = "filial_id" if v.tabelle == "filialen" else "atu_ref"
                st.subheader(titel)
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Neu", len(v.neu))
                m2.metric("Geänderte Felder", len(v.geaendert))
                m3.metric("Nicht in der Datei", len(v.fehlend))
                m4.metric("Doppelt in der Datei", len(v.doppelt))
                if v.doppelt:
                    st.warning("Mehrfach in der Datei (nur der erste Eintrag zählt): " + ", ".join(v.doppelt))
                if v.geaendert:
                    st.markdown("**Änderungen (alt → neu)**")
                    st.dataframe(pd.DataFrame([{
                        "Schlüssel": g["schluessel"], "Feld": sd.feldname(v.tabelle, g["feld"]),
                        "Alt": "" if g["alt"] is None else str(g["alt"]),
                        "Neu": "" if g["neu"] is None else str(g["neu"])} for g in v.geaendert]),
                        hide_index=True, width="stretch")
                if v.neu:
                    with st.expander(f"Neue Datensätze ({len(v.neu)})"):
                        anzeige = [f for f in v.felder if not f.startswith("_")]
                        st.dataframe(pd.DataFrame(v.neu)[anzeige].rename(
                            columns=lambda c: sd.feldname(v.tabelle, c)), hide_index=True, width="stretch")
                if v.fehlend:
                    with st.expander(f"Im Bestand, aber nicht in der Datei ({len(v.fehlend)})"):
                        st.write(", ".join(v.fehlend))
                    if v.tabelle == "filialen":
                        fehlende_inaktiv = st.checkbox(
                            f"Diese {len(v.fehlend)} Filiale(n) auf „inaktiv“ setzen", value=False)

            leer = all(v.leer for v in vorschauen) and not fehlende_inaktiv
            if leer:
                st.info("Keine Änderungen gegenüber dem aktuellen Stand.")
            if st.button("Änderungen übernehmen", type="primary", disabled=leer, icon=":material/done_all:"):
                ergebnisse = []
                for v in vorschauen:
                    tabelle = "stores" if v.tabelle == "filialen" else "articles"
                    erst = conn.execute(f"SELECT COUNT(*) FROM {tabelle}").fetchone()[0] == 0
                    a = sd.uebernehmen(conn, v, "erstimport" if erst else "import",
                                       fehlende_inaktiv=fehlende_inaktiv)
                    titel = "Filialen" if v.tabelle == "filialen" else "Artikel"
                    ergebnisse.append(f"{titel}: {a['neu']} neu, {a['geaendert']} Felder geändert"
                                      + (f", {a['inaktiv']} auf inaktiv gesetzt" if a["inaktiv"] else ""))
                st.session_state["sd_meldung"] = "Übernommen. " + " · ".join(ergebnisse)
                for k in ("sd_gelesen", "sd_datei_sha"):
                    st.session_state.pop(k, None)
                st.session_state["sd_upload_nr"] = st.session_state.get("sd_upload_nr", 0) + 1
                st.rerun()

# ================================================================= Protokoll
with tab_log:
    log = pd.read_sql_query(
        "SELECT zeitpunkt, tabelle, schluessel, feld, alt, neu, quelle FROM masterdata_changes "
        "ORDER BY id DESC", conn)
    if log.empty:
        st.info("Noch keine Änderungen protokolliert.")
    else:
        log["feld"] = [sd.feldname(t, f) for t, f in zip(log["tabelle"], log["feld"])]
        log["zeitpunkt"] = log["zeitpunkt"].map(format.datum)
        log["tabelle"] = log["tabelle"].map({"filialen": "Filiale", "artikel": "Artikel"})
        log.columns = ["Zeitpunkt", "Bereich", "Schlüssel", "Feld", "Alt", "Neu", "Quelle"]
        such_l = st.text_input("Suchen", key="such_l", placeholder="z. B. F_0001 oder Vertriebsleiter")
        teil_l = suche(log, such_l)
        st.caption(f"{len(teil_l)} Einträge")
        st.dataframe(teil_l, hide_index=True, width="stretch", height=500)
        st.download_button("Protokoll als Excel", data=export.als_excel({"Änderungsprotokoll": teil_l}),
                           file_name="Stammdaten_Aenderungsprotokoll.xlsx", icon=":material/download:",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
