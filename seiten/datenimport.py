"""Datenimport: automatische Ordnerprüfung und manueller Upload."""

from datetime import datetime

import streamlit as st

from core import format
from core.importer import ImportErgebnis, importiere
from core.ordnerpruefung import letzter_lauf, naechster_termin, neue_dateien_im_ordner, ordner_pruefen
from ui.common import konfiguration, verbindung

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

st.title("Datenimport")
cfg = konfiguration()
conn = verbindung()

if conn.execute("SELECT COUNT(*) FROM stores").fetchone()[0] == 0:
    st.warning("Es sind noch keine Stammdaten vorhanden. Importierte Verkäufe erscheinen sonst als "
               "„nicht zugeordnet“. Tipp: zuerst unter „Stammdaten“ die Master-Datei hochladen.")


def fortschrittsbalken(titel: str):
    """Fortschrittsbalken mit Prozentangabe. Gibt (Melde-Funktion, Balken) zurück."""
    balken = st.progress(0, text=f"{titel} – 0 %")

    def melden(anteil: float, text: str) -> None:
        prozent = int(round(max(0.0, min(1.0, anteil)) * 100))
        balken.progress(prozent, text=f"**{prozent} %** · {text}")

    return melden, balken


def zeige_ergebnis(e: ImportErgebnis) -> None:
    if e.status == "ok":
        st.success(f"**{e.dateiname}**: {e.meldung}", icon=":material/check_circle:")
    elif e.status == "duplikat":
        st.info(f"**{e.dateiname}**: {e.meldung}", icon=":material/content_copy:")
    else:
        st.error(f"**{e.dateiname}**: {e.meldung}", icon=":material/error:")
    for w in e.warnungen:
        with st.expander(f"⚠️ {w['text']}"):
            if w.get("werte"):
                st.write(", ".join(map(str, w["werte"][:200]))
                         + (" …" if len(w["werte"]) > 200 else ""))


# ---------------------------------------------------------------- Ordner
st.subheader("Automatische Ordnerprüfung")
with st.container(border=True):
    termin = naechster_termin(datetime.now(), cfg.pruef_wochentag, cfg.pruef_stunde, cfg.pruef_minute)
    lauf = letzter_lauf(conn)
    neue = neue_dateien_im_ordner(conn, cfg.import_ordner)

    a, b, c = st.columns([2, 1, 1])
    a.markdown(f"**Ordner**  \n`{cfg.import_ordner}`")
    if not cfg.import_ordner.is_dir():
        a.error("Ordner nicht gefunden. Pfad in `config.toml` prüfen.")
    b.markdown("**Letzte Prüfung**  \n"
               + (f"{format.datum(lauf['zeitpunkt'])} ({lauf['ausloeser']})  \n{lauf['ergebnis']}"
                  if lauf else "noch nie"))
    c.markdown(f"**Nächste Prüfung**  \n{WOCHENTAGE[cfg.pruef_wochentag]}, "
               f"{termin.strftime('%d.%m.%Y, %H:%M')} Uhr")

    st.markdown(f"**Neue Dateien im Ordner:** {', '.join(neue) if neue else 'keine'}")
    if st.button("Ordner jetzt prüfen", type="primary", icon=":material/folder_open:"):
        melden, _ = fortschrittsbalken("Ordner wird geprüft")
        st.session_state["ordner_ergebnis"] = ordner_pruefen(
            conn, cfg.import_ordner, "manuell", fortschritt=melden)
        st.rerun()

    erg = st.session_state.pop("ordner_ergebnis", None)
    if erg is not None:
        st.markdown(f"**Ergebnis:** {erg.zusammenfassung()}")
        for e in erg.ergebnisse:
            zeige_ergebnis(e)
        for name, grund in erg.uebersprungen:
            st.info(f"**{name}**: übersprungen – {grund}")

# ---------------------------------------------------------------- Upload
st.subheader("Datei hochladen")
with st.container(border=True):
    st.caption("Wöchentliche ATU-Datei(en) im Format **CSV**. Trennzeichen (; , Tab) und Zeichensatz "
               "werden automatisch erkannt. Bereits importierte Dateien und identische Verkaufszeilen "
               "werden automatisch erkannt und nicht doppelt gezählt.")
    dateien = st.file_uploader("Dateien auswählen oder hierher ziehen", type=["csv", "xlsx"],
                               accept_multiple_files=True, key=f"upload_{st.session_state.get('upload_nr', 0)}")
    if st.button("Importieren", type="primary", disabled=not dateien, icon=":material/upload:"):
        ergebnisse = []
        melden, _ = fortschrittsbalken("Import startet")
        anzahl = len(dateien)
        for nr, d in enumerate(dateien):
            def melde_datei(anteil: float, text: str, nr=nr, name=d.name):
                melden((nr + anteil) / anzahl, f"Datei {nr + 1}/{anzahl} · {name}: {text}")
            ergebnisse.append(importiere(conn, d.getvalue(), d.name, "upload", melde_datei))
        melden(1.0, f"Fertig – {anzahl} Datei(en) verarbeitet")
        st.session_state["upload_ergebnisse"] = ergebnisse
        st.session_state["upload_nr"] = st.session_state.get("upload_nr", 0) + 1  # Feld leeren
        st.rerun()

    for e in st.session_state.pop("upload_ergebnisse", []):
        zeige_ergebnis(e)
