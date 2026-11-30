"""Gemeinsame Hilfen für alle Seiten: Konfiguration, Datenbank, Zwischenspeicher, Anmeldung, Stil."""

from __future__ import annotations

import hmac
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from core import auswertung, db, export, format
from core.config import PROJEKT_ORDNER, lade_konfiguration
from core.ordnerpruefung import ordner_pruefen, pruefung_faellig

pd.set_option("styler.render.max_elements", 5_000_000)


@st.cache_resource
def konfiguration():
    cfg = lade_konfiguration()
    # Standard-Importordner im Projekt automatisch anlegen
    try:
        if cfg.import_ordner.resolve().is_relative_to(PROJEKT_ORDNER):
            cfg.import_ordner.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return cfg


def verbindung():
    """Eine Datenbankverbindung je Browser-Sitzung."""
    if "conn" not in st.session_state:
        st.session_state.conn = db.verbinden(konfiguration().db_pfad)
    return st.session_state.conn


def stand() -> tuple:
    """Kennung des Datenstands (ändert sich bei jedem Import/jeder Stammdatenänderung)."""
    return db.datenstand(verbindung())


# Der Datenstand ist Teil des Schlüssels: Neue Daten (auch aus der Aufgabenplanung)
# führen automatisch zu einem frischen Laden, alte Stände fallen aus dem Speicher.
@st.cache_data(show_spinner="Daten werden geladen …", max_entries=3)
def _daten(datenstand: tuple) -> pd.DataFrame:
    conn = db.verbinden(konfiguration().db_pfad)
    try:
        return auswertung.lade_daten(conn)
    finally:
        conn.close()


@st.cache_data(show_spinner=False, max_entries=3)
def _filialen(datenstand: tuple) -> pd.DataFrame:
    conn = db.verbinden(konfiguration().db_pfad)
    try:
        return auswertung.lade_filialen_df(conn)
    finally:
        conn.close()


def lade_daten() -> pd.DataFrame:
    """Angereicherte Verkaufsdaten (zwischengespeichert)."""
    return _daten(stand())


def lade_filialen() -> pd.DataFrame:
    return _filialen(stand())


# ---------------------------------------------------------------- Anmeldung


def anmelden() -> bool:
    """Passwortsperre. Gibt True zurück, wenn angemeldet."""
    if st.session_state.get("angemeldet"):
        return True
    try:
        passwort = st.secrets["passwort"]
    except Exception:
        st.title("A.T.U Abverkaufs-Dashboard")
        st.error(
            "Es ist noch kein Passwort eingerichtet. Bitte die Datei "
            "`.streamlit/secrets.toml.example` nach `.streamlit/secrets.toml` kopieren "
            "und dort ein Passwort eintragen. Danach die Seite neu laden."
        )
        return False

    links, mitte, rechts = st.columns([1, 1.2, 1])
    with mitte:
        st.markdown("<div class='login-abstand'></div>", unsafe_allow_html=True)
        st.title("A.T.U Abverkauf")
        st.caption("Bitte melde dich mit dem gemeinsamen Passwort an.")
        with st.form("anmeldung"):
            eingabe = st.text_input("Passwort", type="password")
            ok = st.form_submit_button("Anmelden", type="primary", width="stretch")
        if ok:
            if hmac.compare_digest(eingabe.encode(), str(passwort).encode()):
                st.session_state.angemeldet = True
                st.rerun()
            else:
                st.error("Das Passwort ist falsch.")
    return False


# ---------------------------------------------------------------- Ordnerprüfung nachholen


@st.cache_resource(show_spinner="Verpasste Ordnerprüfung wird nachgeholt …")
def _nachholen_einmal() -> str | None:
    """Läuft einmal pro Serverstart: holt eine ausgefallene Montagsprüfung nach."""
    cfg = konfiguration()
    conn = db.verbinden(cfg.db_pfad)
    try:
        if pruefung_faellig(conn, datetime.now(), cfg.pruef_wochentag, cfg.pruef_stunde, cfg.pruef_minute):
            return ordner_pruefen(conn, cfg.import_ordner, "nachgeholt").zusammenfassung()
        return None
    finally:
        conn.close()


def nachholen():
    ergebnis = _nachholen_einmal()
    if ergebnis and not st.session_state.get("nachhol_hinweis"):
        st.session_state.nachhol_hinweis = True
        st.toast(f"Ordnerprüfung nachgeholt: {ergebnis}")


# ---------------------------------------------------------------- Stil


def stil_laden():
    css = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def tabelle_formatieren(t: pd.DataFrame):
    """Deutsche Zahlenformate und farbige Differenzen für st.dataframe."""
    formate = {}
    diff_spalten = []
    for spalte in t.columns:
        art = export.spalten_art(str(spalte))
        if art == "int":
            formate[spalte] = lambda x: format.zahl(x)
        elif art == "dez":
            formate[spalte] = lambda x: format.zahl(x, 2)
        elif art == "eur":
            formate[spalte] = lambda x: format.euro(x)
        elif art == "pct":
            formate[spalte] = lambda x: format.prozent(x)
        elif art == "anteil":
            formate[spalte] = lambda x: format.prozent(x, vorzeichen=False)
        if str(spalte).startswith("Diff"):
            diff_spalten.append(spalte)

    def farbe(v):
        if v is None or pd.isna(v) or v == 0:
            return ""
        return "color: #6FCF97" if v > 0 else "color: #EB5757"

    s = t.style.format(formate, na_rep="–")
    if diff_spalten:
        s = s.map(farbe, subset=diff_spalten)
    return s
