"""Stammdaten: Filialen und Artikel/Preise.

- Lesen aus der Master-Datei (.xlsm) oder einer einfachen Excel-Tabelle
- Abgleich mit dem Bestand -> Vorschau (neu / geändert / fehlend)
- Übernehmen inkl. Änderungsprotokoll
- Manuelle Änderungen (Einzel- und Mehrfachbearbeitung)
"""

from __future__ import annotations

import io
import re
import sqlite3
from dataclasses import dataclass, field

from openpyxl import load_workbook

from core.db import jetzt
from core.importer import normalisiere_kopf, text

BLATT_FILIALEN = "Filialen mit Gebieten (neu)"
BLATT_PREISE = "ATU Preise"

# Feld -> Anzeigename
FILIAL_FELDER: dict[str, str] = {
    "filial_id": "Filial-ID",
    "nr": "Nr.",
    "name": "Name",
    "name_nr": "Filiale + Nr.",
    "bezirk": "Bezirk",
    "bundesland": "Bundesland",
    "strasse": "Straße",
    "plz": "PLZ",
    "ort": "Ort",
    "land": "Land",
    "vertriebsleiter": "Vertriebsleiter",
    "bp1": "Business Partner 1",
    "bp2": "Business Partner 2",
    "filialleiter": "Filialleiter",
    "gebiet": "Gebiet",
    "status": "Status",
}
# Position (0 = Spalte A) im Master-Blatt "Filialen mit Gebieten (neu)"
FILIAL_POSITIONEN = {
    "filial_id": 0, "nr": 1, "bezirk": 3, "name": 4, "name_nr": 5, "bundesland": 6,
    "strasse": 7, "land": 8, "plz": 9, "ort": 10, "vertriebsleiter": 11, "bp1": 12,
    "bp2": 13, "filialleiter": 14, "gebiet": 15, "status": 16,
}
# Alternative Spaltennamen für einfache Tabellen (normalisiert)
FILIAL_ALIASE = {
    "filialid": "filial_id", "nr": "nr", "filialnr": "nr", "name": "name", "filialname": "name",
    "filialenr": "name_nr", "filialenummer": "name_nr", "bezirk": "bezirk",
    "bundesland": "bundesland", "strasse": "strasse", "plz": "plz", "ort": "ort", "stadt": "ort",
    "land": "land", "vertriebsleiter": "vertriebsleiter", "vl": "vertriebsleiter",
    "businesspartner1": "bp1", "bp1": "bp1", "businesspartner2": "bp2", "bp2": "bp2",
    "filialleiter": "filialleiter", "gebiet": "gebiet", "adm": "gebiet", "status": "status",
}

ARTIKEL_FELDER: dict[str, str] = {
    "atu_ref": "ATU-Ref",
    "wack_ref": "Dr. Wack-Ref",
    "name": "Artikelname",
    "produktgruppe": "Produktgruppe",
    "notiz": "Notiz",
}
ARTIKEL_ALIASE = {
    "aturef": "atu_ref", "artikelnummer": "atu_ref",
    "drwackref": "wack_ref", "wackref": "wack_ref", "lieferantenartikelnummer": "wack_ref",
    "artname": "name", "artikelname": "name", "bezeichnung": "name",
    "produktgruppe": "produktgruppe", "note": "notiz", "notiz": "notiz",
}
RE_UVP = re.compile(r"uvp.*?(20\d\d)")
RE_EK = re.compile(r"(purchasingprice|einkaufspreis|ek).*?(20\d\d)")


def produktgruppe_aus_ref(wack_ref: str | None) -> str:
    """Regel aus der Excel-Formel (Spalte P im Blatt 'Daten')."""
    r = (wack_ref or "").strip()
    if r.startswith("2"):
        return "A1"
    if r.startswith("12"):
        return "P21S"
    if r.startswith("17"):
        return "CW"
    if r.startswith("8"):
        return "Zubehör"
    return "Bars"


def _zahl(wert) -> float | None:
    if wert is None or wert == "":
        return None
    if isinstance(wert, bool):
        return None
    if isinstance(wert, (int, float)):
        return round(float(wert), 4)
    s = str(wert).strip().replace("€", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 4)
    except ValueError:
        return None


# ---------------------------------------------------------------- Lesen


@dataclass
class GeleseneStammdaten:
    filialen: list[dict] | None = None      # None = nicht in der Datei
    filial_felder: list[str] = field(default_factory=list)
    artikel: list[dict] | None = None        # flach: atu_ref, ..., uvp_2026, ek_2026
    artikel_felder: list[str] = field(default_factory=list)


def _kopfzeile_suchen(ws, schluessel: str, max_zeilen: int = 10):
    for nr, row in enumerate(ws.iter_rows(min_row=1, max_row=max_zeilen, values_only=True)):
        normal = [normalisiere_kopf(v) for v in row]
        if schluessel in normal:
            return nr, normal
    return None, None


def _lies_filialen_master(ws) -> list[dict]:
    filialen = []
    for row in ws.iter_rows(min_row=5, values_only=True):
        if not row or row[0] is None or str(row[0]).strip() == "":
            continue
        d = {f: (text(row[i]) if i < len(row) else "") for f, i in FILIAL_POSITIONEN.items()}
        filialen.append(d)
    return filialen


def _lies_filialen_tabelle(ws) -> tuple[list[dict], list[str]] | None:
    nr, normal = _kopfzeile_suchen(ws, "filialid")
    if nr is None:
        return None
    zuordnung = {}
    for i, k in enumerate(normal):
        f = FILIAL_ALIASE.get(k)
        if f and f not in zuordnung:
            zuordnung[f] = i
    filialen = []
    for row in ws.iter_rows(min_row=nr + 2, values_only=True):
        if not row:
            continue
        fid = text(row[zuordnung["filial_id"]]) if zuordnung["filial_id"] < len(row) else ""
        if not fid:
            continue
        filialen.append({f: (text(row[i]) if i < len(row) else "") for f, i in zuordnung.items()})
    return filialen, list(zuordnung)


def _lies_artikel(ws) -> tuple[list[dict], list[str]] | None:
    nr, normal = _kopfzeile_suchen(ws, "aturef")
    if nr is None:
        nr, normal = _kopfzeile_suchen(ws, "artikelnummer")
    if nr is None:
        return None
    zuordnung: dict[str, int] = {}
    for i, k in enumerate(normal):
        if not k:
            continue
        m = RE_UVP.search(k)
        if m and "gap" not in k:
            zuordnung.setdefault(f"uvp_{m.group(1)}", i)
            continue
        m = RE_EK.search(k)
        if m and "gap" not in k:
            zuordnung.setdefault(f"ek_{m.group(2)}", i)
            continue
        f = ARTIKEL_ALIASE.get(k)
        if f and f not in zuordnung:
            zuordnung[f] = i
    if "atu_ref" not in zuordnung:
        return None
    artikel = []
    for row in ws.iter_rows(min_row=nr + 2, values_only=True):
        if not row:
            continue
        ref = text(row[zuordnung["atu_ref"]]) if zuordnung["atu_ref"] < len(row) else ""
        if not ref:
            continue
        d = {}
        for f, i in zuordnung.items():
            wert = row[i] if i < len(row) else None
            d[f] = _zahl(wert) if f.startswith(("uvp_", "ek_")) else text(wert)
        artikel.append(d)
    return artikel, list(zuordnung)


def lies_stammdaten_datei(inhalt: bytes) -> GeleseneStammdaten:
    """Erkennt Master-Format (.xlsm mit festen Blättern) oder einfache Tabellen."""
    try:
        wb = load_workbook(io.BytesIO(inhalt), read_only=True, data_only=True)
    except Exception as e:
        raise ValueError(f"Datei kann nicht als Excel gelesen werden: {e}") from e
    ergebnis = GeleseneStammdaten()
    try:
        namen = wb.sheetnames
        if BLATT_FILIALEN in namen:
            ergebnis.filialen = _lies_filialen_master(wb[BLATT_FILIALEN])
            ergebnis.filial_felder = list(FILIAL_POSITIONEN)
        if BLATT_PREISE in namen:
            gelesen = _lies_artikel(wb[BLATT_PREISE])
            if gelesen:
                ergebnis.artikel, ergebnis.artikel_felder = gelesen
        if ergebnis.filialen is None or ergebnis.artikel is None:
            for n in namen:
                if n in (BLATT_FILIALEN, BLATT_PREISE):
                    continue
                ws = wb[n]
                if ergebnis.filialen is None:
                    g = _lies_filialen_tabelle(ws)
                    if g:
                        ergebnis.filialen, ergebnis.filial_felder = g
                        continue
                if ergebnis.artikel is None:
                    g = _lies_artikel(ws)
                    if g:
                        ergebnis.artikel, ergebnis.artikel_felder = g
    finally:
        wb.close()
    if ergebnis.filialen is None and ergebnis.artikel is None:
        raise ValueError(
            "Keine Stammdaten gefunden. Erwartet wird das Blatt „Filialen mit Gebieten (neu)“ "
            "bzw. „ATU Preise“ oder eine Tabelle mit der Spalte „Filial-ID“ bzw. „ATU-Ref“."
        )
    # Produktgruppe ergänzen, wenn die Datei keine hat (Regel aus dem Excel)
    if ergebnis.artikel is not None and "produktgruppe" not in ergebnis.artikel_felder:
        for a in ergebnis.artikel:
            a["_produktgruppe_vorschlag"] = produktgruppe_aus_ref(a.get("wack_ref"))
    return ergebnis


# ---------------------------------------------------------------- Bestand


def lade_filialen(conn: sqlite3.Connection) -> dict[str, dict]:
    return {r["filial_id"]: {k: (r[k] or "") for k in FILIAL_FELDER}
            for r in conn.execute("SELECT * FROM stores ORDER BY filial_id")}


def lade_artikel(conn: sqlite3.Connection) -> dict[str, dict]:
    """Artikel flach mit Preisfeldern uvp_JJJJ / ek_JJJJ."""
    artikel = {r["atu_ref"]: {k: (r[k] or "") for k in ARTIKEL_FELDER}
               for r in conn.execute("SELECT * FROM articles ORDER BY atu_ref")}
    for r in conn.execute("SELECT * FROM prices"):
        if r["atu_ref"] in artikel:
            artikel[r["atu_ref"]][f"uvp_{r['jahr']}"] = r["uvp"]
            artikel[r["atu_ref"]][f"ek_{r['jahr']}"] = r["ek"]
    return artikel


def preisjahre(conn: sqlite3.Connection) -> list[int]:
    return [r[0] for r in conn.execute("SELECT DISTINCT jahr FROM prices ORDER BY jahr")]


# ---------------------------------------------------------------- Abgleich


def _gleich(a, b) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        try:
            return round(float(a), 4) == round(float(b), 4)
        except (TypeError, ValueError):
            return False
    return str(a).strip() == str(b).strip()


@dataclass
class Vorschau:
    tabelle: str                       # filialen | artikel
    neu: list[dict]
    geaendert: list[dict]              # {schluessel, feld, alt, neu}
    fehlend: list[str]
    felder: list[str]                  # in der Datei vorhandene Felder
    doppelt: list[str] = field(default_factory=list)  # Schlüssel mehrfach in der Datei (1. zählt)

    @property
    def leer(self) -> bool:
        return not (self.neu or self.geaendert)


def vergleiche(bestand: dict[str, dict], neu_liste: list[dict], felder: list[str],
               schluessel: str, tabelle: str) -> Vorschau:
    """Vergleicht nur die Felder, die in der Datei vorkommen."""
    neu, geaendert, doppelt = [], [], []
    gesehen = set()
    for d in neu_liste:
        k = d[schluessel]
        if k in gesehen:
            doppelt.append(k)
            continue
        gesehen.add(k)
        alt = bestand.get(k)
        if alt is None:
            neu.append(d)
            continue
        for f in felder:
            if f == schluessel:
                continue
            if not _gleich(alt.get(f), d.get(f)):
                geaendert.append({"schluessel": k, "feld": f, "alt": alt.get(f), "neu": d.get(f)})
    fehlend = sorted(set(bestand) - gesehen)
    return Vorschau(tabelle, neu, geaendert, fehlend, felder, sorted(set(doppelt)))


def vorschau_filialen(conn, gelesen: GeleseneStammdaten) -> Vorschau | None:
    if gelesen.filialen is None:
        return None
    return vergleiche(lade_filialen(conn), gelesen.filialen, gelesen.filial_felder,
                      "filial_id", "filialen")


def vorschau_artikel(conn, gelesen: GeleseneStammdaten) -> Vorschau | None:
    if gelesen.artikel is None:
        return None
    return vergleiche(lade_artikel(conn), gelesen.artikel, gelesen.artikel_felder,
                      "atu_ref", "artikel")


# ---------------------------------------------------------------- Schreiben


def _protokoll(conn, tabelle, schluessel, feld, alt, neu, quelle, zeit):
    conn.execute(
        "INSERT INTO masterdata_changes (zeitpunkt, tabelle, schluessel, feld, alt, neu, quelle) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (zeit, tabelle, schluessel, feld,
         None if alt in (None, "") else str(alt), None if neu in (None, "") else str(neu), quelle),
    )


def _setze_feld(conn, tabelle: str, schluessel: str, feld: str, wert) -> None:
    if tabelle == "filialen":
        if feld not in FILIAL_FELDER or feld == "filial_id":
            raise ValueError(f"Unbekanntes Feld: {feld}")
        conn.execute(f"UPDATE stores SET {feld} = ? WHERE filial_id = ?", (wert or "", schluessel))
        return
    if feld.startswith(("uvp_", "ek_")):
        art, jahr = feld.split("_")
        jahr = int(jahr)
        conn.execute("INSERT OR IGNORE INTO prices (atu_ref, jahr) VALUES (?, ?)", (schluessel, jahr))
        conn.execute(f"UPDATE prices SET {art} = ? WHERE atu_ref = ? AND jahr = ?",
                     (_zahl(wert), schluessel, jahr))
        return
    if feld not in ARTIKEL_FELDER or feld == "atu_ref":
        raise ValueError(f"Unbekanntes Feld: {feld}")
    conn.execute(f"UPDATE articles SET {feld} = ? WHERE atu_ref = ?", (wert or "", schluessel))


def _neu_anlegen(conn, tabelle: str, d: dict) -> None:
    if tabelle == "filialen":
        werte = {f: d.get(f, "") or "" for f in FILIAL_FELDER}
        if not werte["status"]:
            werte["status"] = "aktiv"
        conn.execute(
            f"INSERT INTO stores ({', '.join(werte)}) VALUES ({', '.join('?' * len(werte))})",
            list(werte.values()),
        )
        return
    werte = {f: d.get(f, "") or "" for f in ARTIKEL_FELDER}
    if not werte["produktgruppe"]:
        werte["produktgruppe"] = d.get("_produktgruppe_vorschlag") or produktgruppe_aus_ref(werte["wack_ref"])
    conn.execute(
        f"INSERT INTO articles ({', '.join(werte)}) VALUES ({', '.join('?' * len(werte))})",
        list(werte.values()),
    )
    for f, v in d.items():
        if f.startswith(("uvp_", "ek_")) and v not in (None, ""):
            _setze_feld(conn, "artikel", werte["atu_ref"], f, v)


def uebernehmen(conn: sqlite3.Connection, vorschau: Vorschau, quelle: str,
                fehlende_inaktiv: bool = False) -> dict:
    """Schreibt neue und geänderte Datensätze. Fehlende Filialen optional auf inaktiv."""
    zeit = jetzt()
    anzahl = {"neu": 0, "geaendert": 0, "inaktiv": 0}
    with conn:
        for d in vorschau.neu:
            _neu_anlegen(conn, vorschau.tabelle, d)
            key = d["filial_id"] if vorschau.tabelle == "filialen" else d["atu_ref"]
            _protokoll(conn, vorschau.tabelle, key, "(neu angelegt)", None, None, quelle, zeit)
            anzahl["neu"] += 1
        for g in vorschau.geaendert:
            _setze_feld(conn, vorschau.tabelle, g["schluessel"], g["feld"], g["neu"])
            _protokoll(conn, vorschau.tabelle, g["schluessel"], g["feld"], g["alt"], g["neu"], quelle, zeit)
            anzahl["geaendert"] += 1
        if fehlende_inaktiv and vorschau.tabelle == "filialen":
            bestand = lade_filialen(conn)
            for k in vorschau.fehlend:
                alt = bestand.get(k, {}).get("status", "")
                if alt != "inaktiv":
                    _setze_feld(conn, "filialen", k, "status", "inaktiv")
                    _protokoll(conn, "filialen", k, "status", alt, "inaktiv", quelle, zeit)
                    anzahl["inaktiv"] += 1
    return anzahl


def aendern(conn: sqlite3.Connection, tabelle: str, aenderungen: list[dict], quelle: str = "manuell") -> int:
    """Manuelle Änderungen: Liste von {schluessel, feld, neu}. Nur echte Änderungen zählen."""
    bestand = lade_filialen(conn) if tabelle == "filialen" else lade_artikel(conn)
    zeit = jetzt()
    n = 0
    with conn:
        for a in aenderungen:
            alt = bestand.get(a["schluessel"], {}).get(a["feld"])
            if a["schluessel"] not in bestand or _gleich(alt, a["neu"]):
                continue
            _setze_feld(conn, tabelle, a["schluessel"], a["feld"], a["neu"])
            _protokoll(conn, tabelle, a["schluessel"], a["feld"], alt, a["neu"], quelle, zeit)
            n += 1
    return n


def neu_anlegen(conn: sqlite3.Connection, tabelle: str, d: dict, quelle: str = "manuell") -> None:
    key_feld = "filial_id" if tabelle == "filialen" else "atu_ref"
    key = (d.get(key_feld) or "").strip()
    if not key:
        raise ValueError(f"{FILIAL_FELDER.get(key_feld) or ARTIKEL_FELDER[key_feld]} fehlt.")
    bestand = lade_filialen(conn) if tabelle == "filialen" else lade_artikel(conn)
    if key in bestand:
        raise ValueError(f"„{key}“ gibt es schon.")
    d = {**d, key_feld: key}
    with conn:
        _neu_anlegen(conn, tabelle, d)
        _protokoll(conn, tabelle, key, "(neu angelegt)", None, None, quelle, jetzt())


def mehrfach_aendern(conn: sqlite3.Connection, filial_ids: list[str], feld: str, wert: str) -> int:
    return aendern(conn, "filialen",
                   [{"schluessel": fid, "feld": feld, "neu": wert} for fid in filial_ids])


def feldname(tabelle: str, feld: str) -> str:
    """Anzeigename eines Felds (auch für Preisfelder)."""
    if feld.startswith("uvp_"):
        return f"UVP {feld[4:]}"
    if feld.startswith("ek_"):
        return f"EK {feld[3:]}"
    if tabelle == "filialen":
        return FILIAL_FELDER.get(feld, feld)
    return ARTIKEL_FELDER.get(feld, feld)
