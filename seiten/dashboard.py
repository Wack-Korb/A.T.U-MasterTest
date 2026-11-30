"""Dashboard: Wochenanalyse (Kennzahlen, Kurve, Karte, Ranking, Tabellen) und Jahresüberblick."""

import hashlib

import pandas as pd
import streamlit as st

from core import analysen, auswertung, berichte, export, format
from ui import diagramme
from ui.common import lade_daten, lade_filialen, tabelle_formatieren
from ui.filter import filter_seitenleiste, filter_vormerken

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

st.title("Dashboard")

df = lade_daten()
if df.empty:
    st.info("Es sind noch keine Verkaufsdaten vorhanden. Bitte zuerst die Stammdaten und "
            "eine Wochendatei importieren.")
    st.page_link("seiten/stammdaten.py", label="Zu den Stammdaten", icon=":material/storefront:")
    st.page_link("seiten/datenimport.py", label="Zum Datenimport", icon=":material/upload_file:")
    st.stop()

fdf = lade_filialen()
f = filter_seitenleiste(df)
filter_schluessel = hashlib.md5(repr(f).encode()).hexdigest()[:10]

ansicht = st.segmented_control("Ansicht", ["Wochenanalyse", "Jahresüberblick"], default="Wochenanalyse",
                               key="ansicht", label_visibility="collapsed") or "Wochenanalyse"


def delta(wert):
    return None if wert is None else f"{format.prozent(wert)} ggü. VJ"


def pdf_knopf(titel: str, schluessel: str, erzeugen, dateiname: str) -> None:
    """PDF erst auf Klick erzeugen (kann bei vielen Daten einige Sekunden dauern), dann herunterladen."""
    speicher = f"pdf_{schluessel}_{filter_schluessel}"
    if speicher in st.session_state:
        st.download_button(f"{titel} herunterladen", data=st.session_state[speicher], file_name=dateiname,
                           mime="application/pdf", icon=":material/picture_as_pdf:", type="primary",
                           key=f"dl_{speicher}")
    elif st.button(f"{titel} erstellen", icon=":material/picture_as_pdf:", key=f"btn_{speicher}"):
        with st.spinner(f"{titel} wird erstellt …"):
            st.session_state[speicher] = erzeugen()
        st.rerun()


# ================================================================= Wochenanalyse
if ansicht == "Wochenanalyse":
    st.markdown(f"<div class='untertitel'>{f.beschreibung()} · Vergleich: gleiche KWs {f.jahr - 1}</div>",
                unsafe_allow_html=True)

    # ---------------------------------------------------------------- Kennzahlen
    k = auswertung.kennzahlen(df, fdf, f)
    umsatz_pro_filiale = k.umsatz / k.aktive_filialen if k.aktive_filialen else None
    umsatz_pro_filiale_vj = k.umsatz_vj / k.aktive_filialen if k.aktive_filialen else None

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Abverkauf Stück", format.zahl(k.stueck), delta(k.stueck_veraenderung),
              help=f"Vorjahr: {format.zahl(k.stueck_vj)} Stück")
    c2.metric("Umsatz (UVP netto)", format.euro(k.umsatz, 0), delta(k.umsatz_veraenderung),
              help=f"Vorjahr: {format.euro(k.umsatz_vj, 0)}. Umsatz = Menge × ATU-UVP ohne MwSt des Jahres.")
    c3.metric("Aktive Filialen", format.zahl(k.aktive_filialen),
              help="Filialen mit Status „aktiv“ im gewählten Filterbereich (laut Stammdaten).")
    c4.metric("Stück pro Filiale", format.zahl(k.stueck_pro_filiale, 2), delta(k.pro_filiale_veraenderung),
              help="Stück geteilt durch die Anzahl aktiver Filialen.")
    c5.metric("Umsatz pro Filiale", format.euro(umsatz_pro_filiale),
              delta(auswertung.veraenderung(umsatz_pro_filiale or 0, umsatz_pro_filiale_vj or 0)
                    if umsatz_pro_filiale is not None else None))

    # ---------------------------------------------------------------- Highlight 1: Kurve
    kopf, schalter = st.columns([3, 1])
    kopf.subheader(f"Abverkauf je Kalenderwoche: {f.jahr} gegen {f.jahr - 1}")
    mass_name = schalter.segmented_control("Kennzahl", ["Umsatz", "Stück"], default="Umsatz",
                                           key="mass", label_visibility="collapsed") or "Umsatz"
    mass = "umsatz" if mass_name == "Umsatz" else "stueck"
    verlauf = analysen.wochenverlauf(df, f)
    veraend = auswertung.veraenderung(verlauf[mass].sum(), verlauf[f"{mass}_vj"].sum())
    st.markdown(
        f"<div class='untertitel'>KW {f.kw_von}–{f.kw_bis}: "
        f"<b style='color:var(--gold)'>{format.prozent(veraend)}</b> {mass_name} ggü. Vorjahr</div>",
        unsafe_allow_html=True)
    st.plotly_chart(diagramme.jahresvergleich(verlauf, f.jahr, mass), width="stretch",
                    config={"displaylogo": False, "locale": "de"})

    # ---------------------------------------------------------------- Highlight 3 + 2: Karte und Ranking
    links, rechts = st.columns([1.1, 1], gap="large")
    with links:
        st.subheader("Deutschlandkarte nach Städten")
        kd = analysen.karte(df, fdf, f)
        st.caption(f"Punktgröße und Farbe = {mass_name}. Klick auf einen Punkt filtert nach der Stadt.")
        ereignis = st.plotly_chart(
            diagramme.karte(kd, mass), width="stretch", on_select="rerun", selection_mode="points",
            key=f"karte_{filter_schluessel}_{mass}", config={"displaylogo": False, "scrollZoom": True})
        punkte = (ereignis or {}).get("selection", {}).get("points", []) if ereignis else []
        staedte = [p.get("customdata") for p in punkte if isinstance(p.get("customdata"), str)]
        if staedte and staedte != f.staedte:
            filter_vormerken("staedte", staedte[:1])
            st.rerun()
        if f.staedte:
            st.caption(f"Gefiltert auf: {', '.join(f.staedte)} – zum Aufheben „Stadt“ in der Seitenleiste leeren.")
        if kd.ueber_ort is not None and not kd.ueber_ort.empty:
            with st.expander(f"{len(kd.ueber_ort)} Filiale(n) ohne gültige PLZ – Position über den Ortsnamen"):
                st.caption("Die PLZ fehlt oder ist ungültig (z. B. „#REF!“ aus der Excel-Datei). Die Filiale "
                           "wird in der Ortsmitte angezeigt. Bitte die PLZ unter „Stammdaten“ korrigieren.")
                st.dataframe(kd.ueber_ort.rename(columns={"filial_id": "Filial-ID", "filiale": "Filiale",
                                                          "stadt": "Ort", "plz": "PLZ"}),
                             hide_index=True, width="stretch")
        if not kd.ohne_position.empty:
            with st.expander(f"{len(kd.ohne_position)} Filiale(n) ohne Position auf der Karte "
                             f"({format.prozent(kd.anteil_verortet * 100, 0, vorzeichen=False)} verortet)"):
                st.caption("Die PLZ dieser Filialen ist unbekannt oder leer. Bitte unter „Stammdaten“ prüfen.")
                st.dataframe(kd.ohne_position.rename(columns={"filial_id": "Filial-ID", "filiale": "Filiale",
                                                              "stadt": "Ort", "plz": "PLZ"}),
                             hide_index=True, width="stretch")

    with rechts:
        st.subheader("Ranking")
        a, b = st.columns(2)
        dimension = a.selectbox("Rangliste für", list(analysen.RANKING_DIMENSIONEN), key="rank_dim")
        kennzahl = b.selectbox("Sortiert nach", list(analysen.RANKING_KENNZAHLEN), key="rank_kz")
        rt = analysen.ranking(df, fdf, f, dimension, kennzahl)
        ist_eur = analysen.RANKING_KENNZAHLEN[kennzahl][0] == "umsatz"
        if rt.empty:
            st.info("Keine Daten für das Ranking im gewählten Bereich.")
        else:
            medaille = {1: "🥇", 2: "🥈", 3: "🥉"}

            def trend(x):
                if pd.isna(x):
                    return "neu" if f.kw_bis > f.kw_von else "–"
                return f"▲ {int(x)}" if x > 0 else f"▼ {int(-x)}" if x < 0 else "＝"

            fmt = (lambda v: format.euro(v, 0 if v >= 100 else 2)) if ist_eur else (lambda v: format.zahl(v, 1))
            anzeige = pd.DataFrame({
                "Rang": [f"{medaille.get(r, '')} {r}".strip() for r in rt["rang"]],
                dimension: rt["name"],
                kennzahl: [fmt(v) for v in rt["wert"]],
                "ggü. Vorwoche": [trend(x) for x in rt["rang_aenderung"]],
                "Vorjahr": [fmt(v) for v in rt["wert_vj"]],
                "Diff. %": [format.prozent(p) for p in rt["diff_pct"]],
            })
            st.dataframe(anzeige, hide_index=True, width="stretch", height=380)
            st.caption(f"„ggü. Vorwoche“: Rangveränderung gegenüber dem Stand bis KW {f.kw_bis - 1}."
                       if f.kw_bis > f.kw_von else "Für die Rangveränderung mind. zwei KWs wählen.")

            st.markdown(f"**Gewinner und Verlierer ggü. Vorjahr** ({kennzahl})")
            gewinner, verlierer = analysen.gewinner_verlierer(rt, 5)
            if gewinner.empty and verlierer.empty:
                st.caption("Keine Veränderungen zum Vorjahr.")
            else:
                st.plotly_chart(diagramme.gewinner_verlierer(gewinner, verlierer, ist_eur), width="stretch",
                                config={"displaylogo": False})

    # ---------------------------------------------------------------- nicht zugeordnet
    if k.zeilen_nicht_zugeordnet:
        with st.expander(f"⚠️ {format.zahl(k.zeilen_nicht_zugeordnet)} Verkaufszeilen im Filterbereich "
                         "sind nicht vollständig zugeordnet", expanded=False):
            st.caption("Diese Zeilen sind in allen Summen enthalten. Fehlende Filialen, Artikel oder Preise "
                       "können unter „Stammdaten“ ergänzt werden – die Zuordnung wirkt dann sofort.")
            st.dataframe(tabelle_formatieren(auswertung.nicht_zugeordnet(df, f)), hide_index=True)

    # ---------------------------------------------------------------- Tabellen und Export
    st.subheader("Auswertungen")
    tabellen = {name: auswertung.vergleichstabelle(df, fdf, f, gruppen)
                for name, gruppen in auswertung.TABELLEN.items()}
    dateikopf = f"ATU-Auswertung_{f.jahr}_KW{f.kw_von:02d}-{f.kw_bis:02d}"

    e1, e2, _ = st.columns([1, 1, 2])
    with e1:
        st.download_button("Alle Tabellen als Excel", data=export.als_excel(tabellen, info=f.beschreibung()),
                           file_name=f"{dateikopf}.xlsx", icon=":material/download:", type="primary",
                           mime=XLSX)
    with e2:
        # Highlight 4: Ein-Klick-Wochenreport
        details = st.checkbox("Filialdetails je Vertriebsleiter anhängen", value=bool(f.vls),
                              help="Wie im Blatt „Vertriebsleiter Ausdruck“: je Vertriebsleiter eine Tabelle "
                                   "seiner Filialen. Ohne Filter auf Vertriebsleiter wird der Bericht lang.",
                              key="wr_details")
        pdf_knopf(f"Wochenreport KW {f.kw_bis} (PDF)", f"woche_{int(details)}",
                  lambda: berichte.wochenreport_pdf(df, fdf, f, mit_vl_details=details),
                  f"ATU-Wochenreport_{f.jahr}_KW{f.kw_bis:02d}.pdf")

    for tab, (name, t) in zip(st.tabs(list(tabellen)), tabellen.items()):
        with tab:
            st.caption(f"{format.zahl(len(t))} Zeilen · Spaltenköpfe anklicken zum Sortieren")
            st.dataframe(tabelle_formatieren(t), hide_index=True, width="stretch",
                         height=min(640, 38 + 35 * max(len(t), 1)))
            st.download_button(
                f"„{name}“ als Excel", data=export.als_excel({name: t}, info=f.beschreibung()),
                file_name=f"{dateikopf}_{name.replace(' × ', '_x_')}.xlsx", icon=":material/download:",
                mime=XLSX, key=f"dl_{name}",
            )

# ================================================================= Jahresüberblick
else:
    j = analysen.jahresueberblick(df, fdf, f)
    st.markdown(f"<div class='untertitel'>Seit Jahresbeginn: KW 1–{j.bis_kw}/{j.jahr} gegen den gleichen "
                f"Zeitraum {j.jahr - 1}. Weitere Filter aus der Seitenleiste gelten mit; "
                f"„KW von“ wird hier nicht berücksichtigt.</div>", unsafe_allow_html=True)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric(f"Umsatz KW 1–{j.bis_kw}", format.euro(j.umsatz, 0), delta(j.umsatz_veraenderung),
              help=f"{j.jahr - 1}: {format.euro(j.umsatz_vj, 0)}")
    c2.metric(f"Stück KW 1–{j.bis_kw}", format.zahl(j.stueck), delta(j.stueck_veraenderung),
              help=f"{j.jahr - 1}: {format.zahl(j.stueck_vj)}")
    c3.metric("Ø Umsatz pro Filiale", format.euro(j.umsatz_pro_filiale, 0),
              delta(auswertung.veraenderung(j.umsatz_pro_filiale or 0, j.umsatz_pro_filiale_vj or 0)
                    if j.umsatz_pro_filiale is not None else None))
    c4.metric("Ø Stück pro Filiale", format.zahl(j.stueck_pro_filiale, 1),
              delta(auswertung.veraenderung(j.stueck_pro_filiale or 0, j.stueck_pro_filiale_vj or 0)
                    if j.stueck_pro_filiale is not None else None))
    c5.metric("Aktive Filialen", format.zahl(j.aktive_filialen))

    kopf, s1, s2 = st.columns([2, 1, 1])
    kopf.subheader("Entwicklung je Monat bzw. Quartal")
    zeitraum = s1.segmented_control("Zeitraum", ["Monat", "Quartal"], default="Monat", key="j_zeit",
                                    label_visibility="collapsed") or "Monat"
    j_mass = s2.segmented_control("Kennzahl", ["Umsatz", "Stück"], default="Umsatz", key="j_mass",
                                  label_visibility="collapsed") or "Umsatz"
    tab_zeit = j.monate if zeitraum == "Monat" else j.quartale
    st.plotly_chart(diagramme.monatsvergleich(tab_zeit, j.jahr, "umsatz" if j_mass == "Umsatz" else "stueck"),
                    width="stretch", config={"displaylogo": False, "locale": "de"})

    links, rechts = st.columns(2, gap="large")
    with links:
        st.subheader("Anteil der Produktgruppen am Umsatz")
        if j.produktgruppen.empty:
            st.info("Keine Daten.")
        else:
            st.plotly_chart(diagramme.anteile(j.produktgruppen), width="stretch", config={"displaylogo": False})
    with rechts:
        st.subheader(f"Mehrjahresvergleich (KW 1–{j.bis_kw})")
        if len(j.mehrjahr) > 2:
            st.plotly_chart(diagramme.mehrjahr(j.mehrjahr, j.jahr, "umsatz"), width="stretch",
                            config={"displaylogo": False})
        else:
            st.info("Der Mehrjahresvergleich erscheint, sobald Daten aus mehr als zwei Jahren vorliegen.")

    st.subheader("Top 5 und Flop 5 (Veränderung Umsatz in € ggü. Vorjahr)")
    tabellen_j = analysen.jahresueberblick_tabellen(j)
    for tab, art in zip(st.tabs(["Produkte", "Gebiete"]), ["Produkte", "Gebiete"]):
        with tab:
            t1, t2 = st.columns(2)
            t1.markdown("**▲ Top 5**")
            t1.dataframe(tabelle_formatieren(tabellen_j[f"Top 5 {art}"]), hide_index=True, width="stretch")
            t2.markdown("**▼ Flop 5**")
            t2.dataframe(tabelle_formatieren(tabellen_j[f"Flop 5 {art}"]), hide_index=True, width="stretch")

    with st.expander("Alle Tabellen des Jahresüberblicks"):
        for name, t in tabellen_j.items():
            st.markdown(f"**{name}**")
            st.dataframe(tabelle_formatieren(t), hide_index=True, width="stretch")

    st.subheader("Ausgabe als Gesprächsunterlage")
    e1, e2, _ = st.columns([1, 1, 2])
    with e1:
        st.download_button("Jahresüberblick als Excel",
                           data=export.als_excel(tabellen_j, info=f"Jahresüberblick {j.jahr} · KW 1–{j.bis_kw}"),
                           file_name=f"ATU-Jahresueberblick_{j.jahr}_KW{j.bis_kw:02d}.xlsx",
                           icon=":material/download:", type="primary", mime=XLSX)
    with e2:
        pdf_knopf("Jahresüberblick (PDF)", "jahr", lambda: berichte.jahresueberblick_pdf(j, f),
                  f"ATU-Jahresueberblick_{j.jahr}_KW{j.bis_kw:02d}.pdf")
