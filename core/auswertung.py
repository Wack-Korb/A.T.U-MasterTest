"""Auswertung: Rohzeilen mit Stammdaten anreichern, filtern, Kennzahlen und Tabellen."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from core.stammdaten import produktgruppe_aus_ref

NICHT_ZUGEORDNET = "nicht zugeordnet"

SQL_DATEN = """
SELECT s.id, s.import_id, s.jahr, s.kw, s.vorgangsdatum,
       s.verkaufsfiliale, s.artikelnummer, s.lieferantenartikelnummer, s.bezeichnung,
       s.verkaufsmenge AS stueck,
       st.filial_id AS st_id, st.name_nr AS st_name, st.vertriebsleiter, st.bp1, st.gebiet,
       st.ort, st.bezirk, st.status AS filial_status,
       a.atu_ref AS a_id, a.wack_ref, a.name AS a_name, a.produktgruppe AS a_gruppe,
       p.uvp
FROM sales_rows s
LEFT JOIN stores   st ON st.filial_id = s.verkaufsfiliale
LEFT JOIN articles a  ON a.atu_ref    = s.artikelnummer
LEFT JOIN prices   p  ON p.atu_ref    = s.artikelnummer AND p.jahr = s.jahr
"""

# Spalten, nach denen gefiltert werden kann (Filter-Name -> Spalte)
FILTER_SPALTEN = {
    "gebiete": "gebiet",
    "bps": "business_partner",
    "vls": "vertriebsleiter",
    "staedte": "stadt",
    "filialen": "filiale",
    "artikel": "artikel",
    "produktgruppen": "produktgruppe",
}


def lade_daten(conn: sqlite3.Connection) -> pd.DataFrame:
    """Alle Verkaufszeilen, angereichert mit Filiale, Artikel und Umsatz."""
    df = pd.read_sql_query(SQL_DATEN, conn)
    if df.empty:
        return pd.DataFrame(columns=[
            "id", "import_id", "jahr", "kw", "vorgangsdatum", "filiale", "filial_id",
            "vertriebsleiter", "business_partner", "gebiet", "stadt", "artikel", "artikelnummer",
            "produktgruppe", "stueck", "uvp", "umsatz", "filiale_bekannt", "artikel_bekannt",
            "preis_bekannt"])

    df["filiale_bekannt"] = df["st_id"].notna()
    df["artikel_bekannt"] = df["a_id"].notna()
    df["preis_bekannt"] = df["uvp"].notna()

    df["filial_id"] = df["verkaufsfiliale"]
    df["filiale"] = np.where(
        df["filiale_bekannt"],
        df["st_name"].fillna("").replace("", np.nan).fillna(df["verkaufsfiliale"]),
        df["verkaufsfiliale"] + " (" + NICHT_ZUGEORDNET + ")",
    )
    for spalte, quelle in (("vertriebsleiter", "vertriebsleiter"), ("business_partner", "bp1"),
                           ("gebiet", "gebiet"), ("stadt", "ort")):
        df[spalte] = df[quelle].replace("", np.nan).fillna(NICHT_ZUGEORDNET)

    # Artikel-Bezeichnung wie im Excel: "Dr. Wack-Ref + Name"
    bekannt_name = (df["wack_ref"].fillna("") + " " + df["a_name"].fillna("")).str.strip()
    roh_name = (df["lieferantenartikelnummer"].fillna("") + " " + df["bezeichnung"].fillna("")).str.strip()
    df["artikel"] = np.where(df["artikel_bekannt"] & (bekannt_name != ""), bekannt_name,
                             roh_name.replace("", np.nan).fillna(df["artikelnummer"]))
    df["artikel"] = df["artikel"].str.replace(r"\s+", " ", regex=True)
    gruppe_regel = df["lieferantenartikelnummer"].map(produktgruppe_aus_ref)
    df["produktgruppe"] = df["a_gruppe"].replace("", np.nan).fillna(gruppe_regel)

    df["stueck"] = df["stueck"].astype(float)
    df["umsatz"] = (df["stueck"] * df["uvp"]).fillna(0.0)
    df["jahr"] = df["jahr"].astype(int)
    df["kw"] = df["kw"].astype(int)
    return df[["id", "import_id", "jahr", "kw", "vorgangsdatum", "filiale", "filial_id",
               "vertriebsleiter", "business_partner", "gebiet", "stadt", "artikel",
               "artikelnummer", "produktgruppe", "stueck", "uvp", "umsatz",
               "filiale_bekannt", "artikel_bekannt", "preis_bekannt"]]


def lade_filialen_df(conn: sqlite3.Connection) -> pd.DataFrame:
    """Filialen mit denselben Spaltennamen wie in lade_daten (für 'aktive Filialen')."""
    df = pd.read_sql_query("SELECT * FROM stores", conn)
    if df.empty:
        return pd.DataFrame(columns=["filial_id", "filiale", "vertriebsleiter", "business_partner",
                                     "gebiet", "stadt", "status"])
    df = df.rename(columns={"name_nr": "filiale", "bp1": "business_partner", "ort": "stadt"})
    df["filiale"] = df["filiale"].replace("", np.nan).fillna(df["filial_id"])
    for s in ("vertriebsleiter", "business_partner", "gebiet", "stadt"):
        df[s] = df[s].replace("", np.nan).fillna(NICHT_ZUGEORDNET)
    return df


# ---------------------------------------------------------------- Filter


@dataclass
class Filter:
    jahr: int | None = None
    kw_von: int = 1
    kw_bis: int = 53
    gebiete: list[str] = field(default_factory=list)
    bps: list[str] = field(default_factory=list)
    vls: list[str] = field(default_factory=list)
    staedte: list[str] = field(default_factory=list)
    filialen: list[str] = field(default_factory=list)
    artikel: list[str] = field(default_factory=list)
    produktgruppen: list[str] = field(default_factory=list)

    def beschreibung(self) -> str:
        teile = [f"Jahr {self.jahr}", f"KW {self.kw_von}–{self.kw_bis}"]
        namen = {"gebiete": "Gebiet", "bps": "Business Partner", "vls": "Vertriebsleiter",
                 "staedte": "Stadt", "filialen": "Filiale", "artikel": "Artikel",
                 "produktgruppen": "Produktgruppe"}
        for f, n in namen.items():
            werte = getattr(self, f)
            if werte:
                teile.append(f"{n}: {', '.join(werte)}")
        return " · ".join(teile)


def _dimensionen_filtern(df: pd.DataFrame, f: Filter, ohne_artikel: bool = False) -> pd.DataFrame:
    maske = pd.Series(True, index=df.index)
    for name, spalte in FILTER_SPALTEN.items():
        if ohne_artikel and name in ("artikel", "produktgruppen"):
            continue
        werte = getattr(f, name)
        if werte and spalte in df.columns:
            maske &= df[spalte].isin(werte)
    return df[maske]


def filtern(df: pd.DataFrame, f: Filter, jahr: int | None = None) -> pd.DataFrame:
    """Wendet alle Filter an. jahr überschreibt f.jahr (für den Vorjahresvergleich)."""
    j = f.jahr if jahr is None else jahr
    teil = df[(df["jahr"] == j) & (df["kw"] >= f.kw_von) & (df["kw"] <= f.kw_bis)]
    return _dimensionen_filtern(teil, f)


def aktive_filialen(filialen_df: pd.DataFrame, f: Filter) -> pd.DataFrame:
    """Aktive Filialen im Filterbereich (Artikelfilter spielen keine Rolle)."""
    aktiv = filialen_df[filialen_df["status"].fillna("").str.lower() == "aktiv"]
    return _dimensionen_filtern(aktiv, f, ohne_artikel=True)


# ---------------------------------------------------------------- Kennzahlen


def veraenderung(neu: float, alt: float) -> float | None:
    """Veränderung in Prozent. None, wenn es im Vorjahr nichts gab."""
    if alt is None or alt == 0 or pd.isna(alt):
        return None
    return (neu - alt) / abs(alt) * 100


@dataclass
class Kennzahlen:
    stueck: float
    umsatz: float
    stueck_vj: float
    umsatz_vj: float
    aktive_filialen: int
    stueck_pro_filiale: float | None
    stueck_pro_filiale_vj: float | None
    zeilen_nicht_zugeordnet: int

    @property
    def stueck_veraenderung(self):
        return veraenderung(self.stueck, self.stueck_vj)

    @property
    def umsatz_veraenderung(self):
        return veraenderung(self.umsatz, self.umsatz_vj)

    @property
    def pro_filiale_veraenderung(self):
        if self.stueck_pro_filiale is None or self.stueck_pro_filiale_vj is None:
            return None
        return veraenderung(self.stueck_pro_filiale, self.stueck_pro_filiale_vj)


def kennzahlen(df: pd.DataFrame, filialen_df: pd.DataFrame, f: Filter) -> Kennzahlen:
    akt = filtern(df, f)
    vj = filtern(df, f, jahr=f.jahr - 1) if f.jahr else akt.iloc[0:0]
    n = len(aktive_filialen(filialen_df, f))
    stueck, stueck_vj = float(akt["stueck"].sum()), float(vj["stueck"].sum())
    nicht_zug = int((~akt["filiale_bekannt"] | ~akt["artikel_bekannt"] | ~akt["preis_bekannt"]).sum())
    return Kennzahlen(
        stueck=stueck, umsatz=float(akt["umsatz"].sum()),
        stueck_vj=stueck_vj, umsatz_vj=float(vj["umsatz"].sum()),
        aktive_filialen=n,
        stueck_pro_filiale=stueck / n if n else None,
        stueck_pro_filiale_vj=stueck_vj / n if n else None,
        zeilen_nicht_zugeordnet=nicht_zug,
    )


# ---------------------------------------------------------------- Tabellen

TABELLEN = {
    "Gebiet": ["gebiet"],
    "Vertriebsleiter": ["vertriebsleiter"],
    "Produkt": ["artikel"],
    "Filiale": ["filiale"],
    "Filiale × Produkt": ["filiale", "artikel"],
}
SPALTEN_TITEL = {
    "gebiet": "Gebiet", "vertriebsleiter": "Vertriebsleiter", "artikel": "Produkt",
    "filiale": "Filiale",
}


def vergleichstabelle(df: pd.DataFrame, filialen_df: pd.DataFrame, f: Filter,
                      gruppen: list[str]) -> pd.DataFrame:
    """Tabelle je Gruppe: Stück/Umsatz aktuelles Jahr und Vorjahr (gleiche KWs) mit Differenzen."""
    j = f.jahr
    akt = filtern(df, f).groupby(gruppen, dropna=False)[["stueck", "umsatz"]].sum()
    vj = filtern(df, f, jahr=j - 1).groupby(gruppen, dropna=False)[["stueck", "umsatz"]].sum()
    t = akt.merge(vj, how="outer", left_index=True, right_index=True,
                  suffixes=("_akt", "_vj")).fillna(0.0).reset_index()

    t["diff_stk"] = t["stueck_akt"] - t["stueck_vj"]
    t["diff_stk_pct"] = [veraenderung(a, b) for a, b in zip(t["stueck_akt"], t["stueck_vj"])]
    t["diff_eur"] = t["umsatz_akt"] - t["umsatz_vj"]
    t["diff_eur_pct"] = [veraenderung(a, b) for a, b in zip(t["umsatz_akt"], t["umsatz_vj"])]

    spalten = list(gruppen)
    # Für Gebiet und Vertriebsleiter: Anzahl aktiver Filialen und Stück pro Filiale (wie Blatt "ADM")
    if gruppen in (["gebiet"], ["vertriebsleiter"]):
        aktiv = aktive_filialen(filialen_df, f)
        anzahl = aktiv.groupby(gruppen[0]).size().rename("filialen")
        t = t.merge(anzahl, left_on=gruppen[0], right_index=True, how="left")
        t["filialen"] = t["filialen"].fillna(0).astype(int)
        t["stk_pro_filiale"] = np.where(t["filialen"] > 0, t["stueck_akt"] / t["filialen"].replace(0, 1), np.nan)
        t["stk_pro_filiale_vj"] = np.where(t["filialen"] > 0, t["stueck_vj"] / t["filialen"].replace(0, 1), np.nan)
        spalten += ["filialen", "stk_pro_filiale", "stk_pro_filiale_vj"]

    spalten += ["stueck_akt", "stueck_vj", "diff_stk", "diff_stk_pct",
                "umsatz_akt", "umsatz_vj", "diff_eur", "diff_eur_pct"]
    t = t[spalten].sort_values("umsatz_akt" if len(gruppen) == 1 else gruppen, ascending=len(gruppen) > 1)
    if len(gruppen) == 1:
        t = t.sort_values(["umsatz_akt", "stueck_akt"], ascending=False)

    titel = {**SPALTEN_TITEL,
             "filialen": "Aktive Filialen",
             "stk_pro_filiale": f"Stk./Filiale {j}", "stk_pro_filiale_vj": f"Stk./Filiale {j - 1}",
             "stueck_akt": f"Stück {j}", "stueck_vj": f"Stück {j - 1}",
             "diff_stk": "Diff. Stk.", "diff_stk_pct": "Diff. % Stk.",
             "umsatz_akt": f"Umsatz {j}", "umsatz_vj": f"Umsatz {j - 1}",
             "diff_eur": "Diff. €", "diff_eur_pct": "Diff. % Umsatz"}
    return t.rename(columns=titel).reset_index(drop=True)


def nicht_zugeordnet(df: pd.DataFrame, f: Filter) -> pd.DataFrame:
    """Zeilen im Filterbereich, denen Filiale, Artikel oder Preis fehlt."""
    akt = filtern(df, f)
    teil = akt[~akt["filiale_bekannt"] | ~akt["artikel_bekannt"] | ~akt["preis_bekannt"]]
    if teil.empty:
        return pd.DataFrame(columns=["Problem", "Wert", "Zeilen", "Stück"])
    zeilen = []
    for maske, name, spalte in ((~teil["filiale_bekannt"], "Filiale unbekannt", "filial_id"),
                                (~teil["artikel_bekannt"], "Artikel unbekannt", "artikelnummer"),
                                (teil["artikel_bekannt"] & ~teil["preis_bekannt"],
                                 "Kein UVP für das Jahr", "artikelnummer")):
        for wert, g in teil[maske].groupby(spalte):
            zeilen.append({"Problem": name, "Wert": wert, "Zeilen": len(g), "Stück": g["stueck"].sum()})
    return pd.DataFrame(zeilen)
