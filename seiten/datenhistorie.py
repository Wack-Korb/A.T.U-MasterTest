"""Datenhistorie: Importe ansehen und löschen, Duplikate bereinigen, Ordnerprüfungen."""

import json

import pandas as pd
import streamlit as st

from core import format
from core.importer import duplikate_bereinigen, finde_duplikate, import_loeschen
from ui.common import verbindung

st.title("Datenhistorie")
conn = verbindung()

m = st.session_state.pop("hist_meldung", None)
if m:
    st.success(m, icon=":material/check_circle:")

QUELLE = {"ordner": "Ordner", "upload": "Upload"}

imports = conn.execute("SELECT * FROM imports ORDER BY id DESC").fetchall()

# ---------------------------------------------------------------- Importe
st.subheader("Importe")
if not imports:
    st.info("Noch keine Importe vorhanden.")
else:
    tabelle = pd.DataFrame([{
        "ID": r["id"],
        "Datei": r["dateiname"],
        "Zeitpunkt": format.datum(r["zeitpunkt"]),
        "Quelle": QUELLE.get(r["quelle"], r["quelle"]),
        "Status": "✅ ok" if r["status"] == "ok" else "❌ Fehler",
        "Gelesen": r["zeilen_gelesen"],
        "Übernommen": r["zeilen_uebernommen"],
        "Übersprungen": r["zeilen_uebersprungen"],
        "KWs": format.kw_liste(json.loads(r["kws"] or "[]")),
        "Warnungen": len(json.loads(r["warnungen"] or "[]")),
        "Meldung": r["meldung"] or "",
    } for r in imports])
    st.dataframe(tabelle, hide_index=True, width="stretch")

    st.markdown("#### Details")
    auswahl = st.selectbox(
        "Import auswählen", [r["id"] for r in imports],
        format_func=lambda i: next(f"#{r['id']} · {r['dateiname']} · {format.datum(r['zeitpunkt'])}"
                                   for r in imports if r["id"] == i))
    imp = next(r for r in imports if r["id"] == auswahl)

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Zeilen gelesen", format.zahl(imp["zeilen_gelesen"]))
        c2.metric("Übernommen", format.zahl(imp["zeilen_uebernommen"]))
        c3.metric("Als Duplikat/ungültig übersprungen", format.zahl(imp["zeilen_uebersprungen"]))
        c4.metric("Menge übernommen", format.zahl((imp["menge_gelesen"] or 0) - (imp["menge_uebersprungen"] or 0)),
                  help="Querprüfung: Menge in der Datei minus Menge der übersprungenen Zeilen "
                       f"({format.zahl(imp['menge_gelesen'])} − {format.zahl(imp['menge_uebersprungen'])}).")
        if imp["meldung"] and imp["status"] != "ok":
            st.error(imp["meldung"])
        for w in json.loads(imp["warnungen"] or "[]"):
            with st.expander(f"⚠️ {w['text']}"):
                st.write(", ".join(map(str, w.get("werte", [])[:300])) or "–")

        uebersprungen = pd.read_sql_query(
            "SELECT grund AS Grund, vorgangsdatum AS Vorgangsdatum, verkaufsfiliale AS Filiale, "
            "artikelnummer AS Artikelnummer, bezeichnung AS Bezeichnung, verkaufsmenge AS Menge "
            "FROM skipped_rows WHERE import_id = ?", conn, params=(auswahl,))
        if not uebersprungen.empty:
            with st.expander(f"Übersprungene Zeilen ansehen ({len(uebersprungen)})"):
                st.dataframe(uebersprungen, hide_index=True, width="stretch")

        st.markdown("**Import löschen**")
        bestaetigt = st.checkbox(
            f"Ich möchte Import #{auswahl} mit allen {format.zahl(imp['zeilen_uebernommen'])} Zeilen löschen.",
            key=f"loeschen_ok_{auswahl}")
        if st.button("Import löschen", disabled=not bestaetigt, icon=":material/delete:"):
            import_loeschen(conn, auswahl)
            st.session_state["hist_meldung"] = f"Import #{auswahl} ({imp['dateiname']}) wurde gelöscht."
            st.rerun()

# ---------------------------------------------------------------- Duplikate
st.subheader("Duplikate bereinigen")
with st.container(border=True):
    st.caption("Sucht im gesamten Datenbestand nach Verkaufszeilen, die in allen Feldern identisch sind. "
               "Beim Bereinigen bleibt jeweils die älteste Zeile erhalten.")
    if st.button("Nach Duplikaten suchen", icon=":material/search:"):
        st.session_state["duplikate"] = [dict(r) for r in finde_duplikate(conn)]
    gefunden = st.session_state.get("duplikate")
    if gefunden is not None:
        if not gefunden:
            st.success("Keine identischen Zeilen gefunden.")
        else:
            zu_loeschen = sum(d["anzahl"] - 1 for d in gefunden)
            st.warning(f"{len(gefunden)} Gruppe(n) identischer Zeilen gefunden – "
                       f"{zu_loeschen} Kopie(n) würden gelöscht.")
            st.dataframe(pd.DataFrame(gefunden)[
                ["vorgangsdatum", "verkaufsfiliale", "artikelnummer", "bezeichnung", "verkaufsmenge", "anzahl"]
            ].rename(columns={"vorgangsdatum": "Vorgangsdatum", "verkaufsfiliale": "Filiale",
                              "artikelnummer": "Artikelnummer", "bezeichnung": "Bezeichnung",
                              "verkaufsmenge": "Menge", "anzahl": "Anzahl"}),
                hide_index=True, width="stretch")
            if st.button(f"{zu_loeschen} Kopie(n) löschen", type="primary"):
                n = duplikate_bereinigen(conn)
                st.session_state.pop("duplikate", None)
                st.session_state["hist_meldung"] = f"{n} doppelte Zeile(n) entfernt."
                st.rerun()

# ---------------------------------------------------------------- Ordnerprüfungen
st.subheader("Ordnerprüfungen")
laeufe = pd.read_sql_query(
    "SELECT zeitpunkt, ausloeser, ergebnis FROM job_runs ORDER BY id DESC LIMIT 100", conn)
if laeufe.empty:
    st.info("Noch keine Ordnerprüfung gelaufen.")
else:
    laeufe["zeitpunkt"] = laeufe["zeitpunkt"].map(format.datum)
    laeufe["ausloeser"] = laeufe["ausloeser"].map(
        {"zeitplan": "Zeitplan (Mo 10:00)", "manuell": "Button", "nachgeholt": "Nachgeholt beim Start"}
    ).fillna(laeufe["ausloeser"])
    laeufe.columns = ["Zeitpunkt", "Auslöser", "Ergebnis"]
    st.dataframe(laeufe, hide_index=True, width="stretch")
