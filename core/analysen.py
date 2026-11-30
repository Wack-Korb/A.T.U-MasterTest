"""Auswertungen für die Highlights und den Jahresüberblick (Soll-Funktionen).

Alle Funktionen arbeiten auf den angereicherten Daten aus auswertung.lade_daten()
und berücksichtigen die gesetzten Filter.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from core.auswertung import NICHT_ZUGEORDNET, Filter, aktive_filialen, filtern, veraenderung

GEO_ORDNER = Path(__file__).resolve().parent.parent / "assets" / "geo"

MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]

RANKING_DIMENSIONEN = {
    "Vertriebsleiter": "vertriebsleiter",
    "Gebiet": "gebiet",
    "Business Partner": "business_partner",
    "Filiale": "filiale",
}
# Name -> (Spalte, pro Filiale?)
RANKING_KENNZAHLEN = {
    "Umsatz pro Filiale": ("umsatz", True),
    "Stück pro Filiale": ("stueck", True),
    "Umsatz": ("umsatz", False),
    "Stück": ("stueck", False),
}


def _ist_zugeordnet(werte: pd.Index | pd.Series) -> np.ndarray:
    s = pd.Series(werte).astype(str)
    return ~(s.eq(NICHT_ZUGEORDNET) | s.str.contains(f"({NICHT_ZUGEORDNET})", regex=False)).to_numpy()


# ================================================================= Jahresvergleichs-Kurve


def wochenverlauf(df: pd.DataFrame, f: Filter) -> pd.DataFrame:
    """Stück und Umsatz je KW im gewählten Bereich, aktuelles Jahr und Vorjahr."""
    kws = range(f.kw_von, f.kw_bis + 1)
    akt = filtern(df, f).groupby("kw")[["stueck", "umsatz"]].sum().reindex(kws, fill_value=0.0)
    vj = filtern(df, f, jahr=f.jahr - 1).groupby("kw")[["stueck", "umsatz"]].sum().reindex(kws, fill_value=0.0)
    return pd.DataFrame({
        "kw": list(kws),
        "stueck": akt["stueck"].to_numpy(), "stueck_vj": vj["stueck"].to_numpy(),
        "umsatz": akt["umsatz"].to_numpy(), "umsatz_vj": vj["umsatz"].to_numpy(),
    })


# ================================================================= Wochenreport


def kw_und_kumuliert(df: pd.DataFrame, f: Filter, spalte: str) -> pd.DataFrame:
    """Je Gruppe: Werte der Berichts-KW (f.kw_bis) und kumuliert seit KW 1, jeweils mit Diff. % zum Vorjahr."""
    kw = f.kw_bis
    teile = {
        "kw": (replace(f, kw_von=kw, kw_bis=kw)),
        "kum": (replace(f, kw_von=1, kw_bis=kw)),
    }
    ergebnis = None
    for name, ff in teile.items():
        a = filtern(df, ff).groupby(spalte)[["stueck", "umsatz"]].sum()
        v = filtern(df, ff, jahr=f.jahr - 1).groupby(spalte)[["stueck", "umsatz"]].sum()
        t = a.merge(v, how="outer", left_index=True, right_index=True, suffixes=("", "_vj")).fillna(0.0)
        t = pd.DataFrame({
            f"stueck_{name}": t["stueck"],
            f"stueck_{name}_pct": [veraenderung(x, y) for x, y in zip(t["stueck"], t["stueck_vj"])],
            f"umsatz_{name}": t["umsatz"],
            f"umsatz_{name}_pct": [veraenderung(x, y) for x, y in zip(t["umsatz"], t["umsatz_vj"])],
        }, index=t.index)
        ergebnis = t if ergebnis is None else ergebnis.merge(t, how="outer", left_index=True, right_index=True)
    ergebnis = ergebnis.fillna({c: 0.0 for c in ergebnis.columns if not c.endswith("_pct")})
    ergebnis = ergebnis.sort_values("umsatz_kum", ascending=False).reset_index()
    return ergebnis.rename(columns={
        spalte: {"gebiet": "Gebiet", "vertriebsleiter": "Vertriebsleiter", "filiale": "Filiale",
                 "artikel": "Produkt"}.get(spalte, spalte),
        "stueck_kw": f"Stück KW {kw}", "stueck_kw_pct": "Diff. % Stk. KW",
        "umsatz_kw": f"Umsatz KW {kw}", "umsatz_kw_pct": "Diff. % Umsatz KW",
        "stueck_kum": f"Stück KW 1–{kw}", "stueck_kum_pct": "Diff. % Stk. kum.",
        "umsatz_kum": f"Umsatz KW 1–{kw}", "umsatz_kum_pct": "Diff. % Umsatz kum.",
    })


# ================================================================= Ranking


def _werte_je(df, fdf, f: Filter, spalte: str, mass: str, pro_filiale: bool,
              jahr: int | None = None) -> pd.Series:
    teil = filtern(df, f, jahr=jahr)
    werte = teil.groupby(spalte)[mass].sum()
    if pro_filiale:
        anzahl = aktive_filialen(fdf, f).groupby(spalte).size()
        werte = (werte / anzahl.reindex(werte.index)).replace([np.inf, -np.inf], np.nan).dropna()
    return werte[_ist_zugeordnet(werte.index)]


def ranking(df: pd.DataFrame, fdf: pd.DataFrame, f: Filter, dimension: str, kennzahl: str) -> pd.DataFrame:
    """Rangliste mit Rang, Rang der Vorwoche (Bereich bis KW-1) und Vorjahresvergleich.

    Spalten: rang, name, wert, rang_vorwoche, rang_aenderung (+ = aufgestiegen),
             wert_vj, diff, diff_pct
    """
    spalte = RANKING_DIMENSIONEN[dimension]
    mass, pro_filiale = RANKING_KENNZAHLEN[kennzahl]

    akt = _werte_je(df, fdf, f, spalte, mass, pro_filiale)
    if akt.empty:
        return pd.DataFrame(columns=["rang", "name", "wert", "rang_vorwoche", "rang_aenderung",
                                     "wert_vj", "diff", "diff_pct"])
    rang = akt.rank(method="min", ascending=False).astype(int)

    rang_vor = pd.Series(dtype=float)
    if f.kw_bis > f.kw_von:
        vor = _werte_je(df, fdf, replace(f, kw_bis=f.kw_bis - 1), spalte, mass, pro_filiale)
        rang_vor = vor.rank(method="min", ascending=False)

    vj = _werte_je(df, fdf, f, spalte, mass, pro_filiale, jahr=f.jahr - 1)

    t = pd.DataFrame({"name": akt.index, "wert": akt.to_numpy(), "rang": rang.to_numpy()})
    t["rang_vorwoche"] = t["name"].map(rang_vor)
    t["rang_aenderung"] = t["rang_vorwoche"] - t["rang"]
    t["wert_vj"] = t["name"].map(vj).fillna(0.0)
    t["diff"] = t["wert"] - t["wert_vj"]
    t["diff_pct"] = [veraenderung(a, b) for a, b in zip(t["wert"], t["wert_vj"])]
    return t.sort_values(["rang", "name"]).reset_index(drop=True)[
        ["rang", "name", "wert", "rang_vorwoche", "rang_aenderung", "wert_vj", "diff", "diff_pct"]]


def gewinner_verlierer(rang_tabelle: pd.DataFrame, n: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Die n größten Zuwächse und Rückgänge gegenüber dem Vorjahr (absolut)."""
    t = rang_tabelle
    gewinner = t[t["diff"] > 0].sort_values("diff", ascending=False).head(n)
    verlierer = t[t["diff"] < 0].sort_values("diff").head(n)
    return gewinner.reset_index(drop=True), verlierer.reset_index(drop=True)


# ================================================================= Karte


@lru_cache(maxsize=1)
def plz_koordinaten() -> dict[str, tuple[float, float]]:
    """PLZ (5-stellig) -> (Breite, Länge). Lokale Datei, kein Internet."""
    ergebnis: dict[str, tuple[float, float]] = {}
    with open(GEO_ORDNER / "plz_koordinaten.csv", encoding="utf-8") as f:
        for zeile in csv.DictReader(f, delimiter=";"):
            ergebnis[zeile["plz"]] = (float(zeile["lat"]), float(zeile["lon"]))
    return ergebnis


def ort_normalisieren(ort) -> str:
    s = str(ort or "").strip().lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(alt, neu)
    return "".join(ch for ch in s if ch.isalnum())


@lru_cache(maxsize=1)
def _orte() -> dict[str, tuple[float, float, int]]:
    """Ortsname (normalisiert) -> (Breite, Länge, Anzahl PLZ) – Mittelwert aller PLZ des Orts."""
    summen: dict[str, list[float]] = {}
    with open(GEO_ORDNER / "plz_koordinaten.csv", encoding="utf-8") as f:
        for zeile in csv.DictReader(f, delimiter=";"):
            s = summen.setdefault(ort_normalisieren(zeile["ort"]), [0.0, 0.0, 0])
            s[0] += float(zeile["lat"])
            s[1] += float(zeile["lon"])
            s[2] += 1
    return {k: (v[0] / v[2], v[1] / v[2], int(v[2])) for k, v in summen.items() if k}


@lru_cache(maxsize=2048)
def ort_position(ort: str) -> tuple[float, float] | None:
    """Position eines Orts über den Namen (Ersatz, wenn die PLZ fehlt oder ungültig ist).

    Reihenfolge: genauer Name -> Hauptteil (vor „(“, „/“, „-“) -> Orte, die mit dem Hauptteil
    beginnen (z. B. „Ludwigshafen“ -> „Ludwigshafen am Rhein“); bei mehreren gewinnt der größte.
    """
    orte = _orte()
    roh = str(ort or "")
    kandidaten = [roh, re.split(r"[(/,]", roh)[0], re.split(r"[(/,\-\s]", roh.strip())[0]]
    for k in kandidaten:
        n = ort_normalisieren(k)
        if n in orte:
            return orte[n][:2]
    haupt = ort_normalisieren(kandidaten[-1])
    if len(haupt) >= 4:
        treffer = [(v[2], v) for name, v in orte.items() if name.startswith(haupt)]
        if treffer:
            return max(treffer)[1][:2]
    return None


@lru_cache(maxsize=1)
def deutschland_umriss() -> list[list[list[float]]]:
    """Ringe der Landesgrenze als [[lon, lat], ...]."""
    return json.loads((GEO_ORDNER / "deutschland_umriss.json").read_text(encoding="utf-8"))["ringe"]


def plz_normalisieren(plz) -> str:
    """Deutsche PLZ, 5-stellig. Ausländische (z. B. „A4400“) und Fehlerwerte („#REF!“) -> ''."""
    roh = str(plz or "").strip().upper()
    if isinstance(plz, float) and plz.is_integer():
        roh = str(int(plz))
    if roh.startswith("D-"):
        roh = roh[2:]
    if any(ch.isalpha() for ch in roh):
        return ""
    s = "".join(ch for ch in roh if ch.isdigit())
    return s.zfill(5) if 4 <= len(s) <= 5 else ""


@dataclass
class KartenDaten:
    staedte: pd.DataFrame        # stadt, lat, lon, filialen, stueck, umsatz, stueck_vj, umsatz_vj, diff_pct
    ohne_position: pd.DataFrame  # filial_id, filiale, stadt, plz
    anteil_verortet: float       # Anteil aktiver Filialen im Filter mit Position (0..1)
    ueber_ort: pd.DataFrame = None  # Filialen mit ungültiger PLZ, die über den Ortsnamen verortet wurden


def karte(df: pd.DataFrame, fdf: pd.DataFrame, f: Filter) -> KartenDaten:
    """Umsatz/Stück je Stadt mit Koordinaten (Mittelwert der Filial-PLZ; Ersatz: Ortsname)."""
    koord = plz_koordinaten()
    filialen = aktive_filialen(fdf, f).copy()
    filialen["plz5"] = filialen["plz"].map(plz_normalisieren)
    pos_plz = filialen["plz5"].map(lambda p: koord.get(p))
    pos_ort = filialen["stadt"].map(lambda o: ort_position(str(o)))
    filialen["ueber_ort"] = pos_plz.isna() & pos_ort.notna()
    position = pos_plz.where(pos_plz.notna(), pos_ort)
    filialen["lat"] = position.map(lambda p: p[0] if p else np.nan)
    filialen["lon"] = position.map(lambda p: p[1] if p else np.nan)
    # Region für gleichnamige Orte: PLZ-Leitregion, sonst grob aus der Position
    filialen["region"] = np.where(filialen["plz5"].str.len() == 5, filialen["plz5"].str[:2],
                                  filialen["lat"].round(0).astype(str) + filialen["lon"].round(0).astype(str))

    akt = filtern(df, f)
    vj = filtern(df, f, jahr=f.jahr - 1)
    je_filiale = (akt.groupby("filial_id")[["stueck", "umsatz"]].sum()
                  .merge(vj.groupby("filial_id")[["stueck", "umsatz"]].sum(), how="outer",
                         left_index=True, right_index=True, suffixes=("", "_vj"))
                  .fillna(0.0))
    filialen = filialen.merge(je_filiale, left_on="filial_id", right_index=True, how="left")
    for s in ("stueck", "umsatz", "stueck_vj", "umsatz_vj"):
        filialen[s] = filialen[s].fillna(0.0)

    mit_pos = filialen.dropna(subset=["lat", "lon"])
    ohne = filialen[filialen["lat"].isna()][["filial_id", "filiale", "stadt", "plz"]]
    ueber_ort = filialen[filialen["ueber_ort"]][["filial_id", "filiale", "stadt", "plz"]]

    if mit_pos.empty:
        staedte = pd.DataFrame(columns=["stadt", "lat", "lon", "filialen", "stueck", "umsatz",
                                        "stueck_vj", "umsatz_vj", "diff_pct"])
    else:
        # gleichnamige Orte in verschiedenen Regionen getrennt halten
        staedte = (mit_pos.groupby(["stadt", "region"])
                   .agg(lat=("lat", "mean"), lon=("lon", "mean"), filialen=("filial_id", "count"),
                        stueck=("stueck", "sum"), umsatz=("umsatz", "sum"),
                        stueck_vj=("stueck_vj", "sum"), umsatz_vj=("umsatz_vj", "sum"))
                   .reset_index().drop(columns="region"))
        staedte["diff_pct"] = [veraenderung(a, b) for a, b in zip(staedte["umsatz"], staedte["umsatz_vj"])]
        staedte = staedte.sort_values("umsatz", ascending=False).reset_index(drop=True)

    anteil = len(mit_pos) / len(filialen) if len(filialen) else 1.0
    return KartenDaten(staedte, ohne.reset_index(drop=True), anteil, ueber_ort.reset_index(drop=True))


# ================================================================= Jahresüberblick


def _monat_im_jahr(df: pd.DataFrame) -> pd.Series:
    """Kalendermonat; Tage am Jahreswechsel, die zur KW des Nachbarjahres zählen, werden angepasst."""
    d = pd.to_datetime(df["vorgangsdatum"], errors="coerce")
    monat = d.dt.month.astype("Int64")
    monat = monat.where(d.dt.year >= df["jahr"], 1)
    monat = monat.where(d.dt.year <= df["jahr"], 12)
    return monat.fillna(1).astype(int)


def _vergleich(akt: pd.DataFrame, vj: pd.DataFrame, spalte: str) -> pd.DataFrame:
    a = akt.groupby(spalte)[["stueck", "umsatz"]].sum()
    v = vj.groupby(spalte)[["stueck", "umsatz"]].sum()
    t = a.merge(v, how="outer", left_index=True, right_index=True, suffixes=("", "_vj")).fillna(0.0)
    t["diff_eur"] = t["umsatz"] - t["umsatz_vj"]
    t["diff_pct"] = [veraenderung(x, y) for x, y in zip(t["umsatz"], t["umsatz_vj"])]
    return t.reset_index()


@dataclass
class Jahresueberblick:
    jahr: int
    bis_kw: int
    umsatz: float
    umsatz_vj: float
    stueck: float
    stueck_vj: float
    aktive_filialen: int
    monate: pd.DataFrame          # monat (1..12), name, umsatz, umsatz_vj, stueck, stueck_vj
    quartale: pd.DataFrame        # quartal, name, umsatz, umsatz_vj, stueck, stueck_vj
    produktgruppen: pd.DataFrame  # produktgruppe, umsatz, umsatz_vj, diff_eur, diff_pct, anteil
    produkte: pd.DataFrame        # artikel, ... (alle, sortiert nach diff_eur)
    gebiete: pd.DataFrame         # gebiet, ...
    mehrjahr: pd.DataFrame        # jahr, umsatz, stueck (jeweils KW 1..bis_kw)

    @property
    def umsatz_veraenderung(self):
        return veraenderung(self.umsatz, self.umsatz_vj)

    @property
    def stueck_veraenderung(self):
        return veraenderung(self.stueck, self.stueck_vj)

    @property
    def umsatz_pro_filiale(self):
        return self.umsatz / self.aktive_filialen if self.aktive_filialen else None

    @property
    def umsatz_pro_filiale_vj(self):
        return self.umsatz_vj / self.aktive_filialen if self.aktive_filialen else None

    @property
    def stueck_pro_filiale(self):
        return self.stueck / self.aktive_filialen if self.aktive_filialen else None

    @property
    def stueck_pro_filiale_vj(self):
        return self.stueck_vj / self.aktive_filialen if self.aktive_filialen else None


def top_flop(tabelle: pd.DataFrame, n: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Top n (größter Zuwachs in €) und Flop n (größter Rückgang in €)."""
    spalte = tabelle.columns[0]
    t = tabelle[_ist_zugeordnet(tabelle[spalte])]
    top = t[t["diff_eur"] > 0].sort_values("diff_eur", ascending=False).head(n)
    flop = t[t["diff_eur"] < 0].sort_values("diff_eur").head(n)
    return top.reset_index(drop=True), flop.reset_index(drop=True)


def jahresueberblick(df: pd.DataFrame, fdf: pd.DataFrame, f: Filter) -> Jahresueberblick:
    """Kennzahlen seit Jahresbeginn bis zur gewählten KW, verglichen mit dem gleichen Zeitraum im Vorjahr."""
    ytd = replace(f, kw_von=1)
    akt = filtern(df, ytd)
    vj = filtern(df, ytd, jahr=f.jahr - 1)

    def nach_monat(teil):
        if teil.empty:
            return pd.DataFrame(columns=["stueck", "umsatz"])
        return teil.assign(monat=_monat_im_jahr(teil)).groupby("monat")[["stueck", "umsatz"]].sum()

    m_akt, m_vj = nach_monat(akt), nach_monat(vj)
    monate_idx = sorted(set(m_akt.index) | set(m_vj.index)) or [1]
    monate = pd.DataFrame({"monat": monate_idx})
    monate["name"] = [MONATE[m - 1] for m in monate["monat"]]
    for s in ("umsatz", "stueck"):
        monate[s] = monate["monat"].map(m_akt[s] if s in m_akt else {}).fillna(0.0)
        monate[f"{s}_vj"] = monate["monat"].map(m_vj[s] if s in m_vj else {}).fillna(0.0)

    quartale = (monate.assign(quartal=(monate["monat"] - 1) // 3 + 1)
                .groupby("quartal")[["umsatz", "umsatz_vj", "stueck", "stueck_vj"]].sum().reset_index())
    quartale["name"] = "Q" + quartale["quartal"].astype(str)

    gruppen = _vergleich(akt, vj, "produktgruppe")
    gesamt = gruppen["umsatz"].sum()
    gruppen["anteil"] = gruppen["umsatz"] / gesamt * 100 if gesamt else 0.0
    gruppen = gruppen.sort_values("umsatz", ascending=False).reset_index(drop=True)

    produkte = _vergleich(akt, vj, "artikel").sort_values("diff_eur", ascending=False).reset_index(drop=True)
    gebiete = _vergleich(akt, vj, "gebiet").sort_values("diff_eur", ascending=False).reset_index(drop=True)

    jahre = sorted(int(j) for j in df["jahr"].unique())
    mehrjahr = pd.DataFrame([{
        "jahr": j,
        "umsatz": filtern(df, ytd, jahr=j)["umsatz"].sum(),
        "stueck": filtern(df, ytd, jahr=j)["stueck"].sum(),
    } for j in jahre if j <= f.jahr])

    return Jahresueberblick(
        jahr=f.jahr, bis_kw=f.kw_bis,
        umsatz=float(akt["umsatz"].sum()), umsatz_vj=float(vj["umsatz"].sum()),
        stueck=float(akt["stueck"].sum()), stueck_vj=float(vj["stueck"].sum()),
        aktive_filialen=len(aktive_filialen(fdf, ytd)),
        monate=monate, quartale=quartale, produktgruppen=gruppen,
        produkte=produkte, gebiete=gebiete, mehrjahr=mehrjahr,
    )


def jahresueberblick_tabellen(j: Jahresueberblick) -> dict[str, pd.DataFrame]:
    """Alle Tabellen des Jahresüberblicks mit deutschen Spaltennamen (für Excel und PDF)."""
    a, v = j.jahr, j.jahr - 1

    def vergleich_titel(t: pd.DataFrame, erste: str) -> pd.DataFrame:
        spalten = {t.columns[0]: erste, "stueck": f"Stück {a}", "stueck_vj": f"Stück {v}",
                   "umsatz": f"Umsatz {a}", "umsatz_vj": f"Umsatz {v}",
                   "diff_eur": "Diff. €", "diff_pct": "Diff. % Umsatz", "anteil": f"Anteil % {a}"}
        reihenfolge = [c for c in [t.columns[0], "umsatz", "umsatz_vj", "diff_eur", "diff_pct", "anteil",
                                   "stueck", "stueck_vj"] if c in t.columns]
        return t[reihenfolge].rename(columns=spalten)

    kennzahlen = pd.DataFrame([
        {"Kennzahl": f"Umsatz KW 1–{j.bis_kw}", f"Wert {a}": j.umsatz, f"Wert {v}": j.umsatz_vj,
         "Diff. %": j.umsatz_veraenderung},
        {"Kennzahl": f"Stück KW 1–{j.bis_kw}", f"Wert {a}": j.stueck, f"Wert {v}": j.stueck_vj,
         "Diff. %": j.stueck_veraenderung},
        {"Kennzahl": "Ø Umsatz pro aktiver Filiale", f"Wert {a}": j.umsatz_pro_filiale,
         f"Wert {v}": j.umsatz_pro_filiale_vj,
         "Diff. %": veraenderung(j.umsatz_pro_filiale or 0, j.umsatz_pro_filiale_vj or 0)},
        {"Kennzahl": "Ø Stück pro aktiver Filiale", f"Wert {a}": j.stueck_pro_filiale,
         f"Wert {v}": j.stueck_pro_filiale_vj,
         "Diff. %": veraenderung(j.stueck_pro_filiale or 0, j.stueck_pro_filiale_vj or 0)},
        {"Kennzahl": "Aktive Filialen", f"Wert {a}": j.aktive_filialen, f"Wert {v}": None, "Diff. %": None},
    ])
    monate = j.monate.rename(columns={"name": "Monat", "umsatz": f"Umsatz {a}", "umsatz_vj": f"Umsatz {v}",
                                      "stueck": f"Stück {a}", "stueck_vj": f"Stück {v}"}).drop(columns="monat")
    quartale = j.quartale.rename(columns={"name": "Quartal", "umsatz": f"Umsatz {a}", "umsatz_vj": f"Umsatz {v}",
                                          "stueck": f"Stück {a}", "stueck_vj": f"Stück {v}"})[
        ["Quartal", f"Umsatz {a}", f"Umsatz {v}", f"Stück {a}", f"Stück {v}"]]
    top_p, flop_p = top_flop(j.produkte)
    top_g, flop_g = top_flop(j.gebiete)
    tabellen = {
        "Kennzahlen": kennzahlen,
        "Monate": monate,
        "Quartale": quartale,
        "Produktgruppen": vergleich_titel(j.produktgruppen, "Produktgruppe"),
        "Top 5 Produkte": vergleich_titel(top_p, "Produkt"),
        "Flop 5 Produkte": vergleich_titel(flop_p, "Produkt"),
        "Top 5 Gebiete": vergleich_titel(top_g, "Gebiet"),
        "Flop 5 Gebiete": vergleich_titel(flop_g, "Gebiet"),
    }
    if len(j.mehrjahr) > 2:
        tabellen["Mehrjahresvergleich"] = j.mehrjahr.rename(
            columns={"jahr": "Jahr", "umsatz": f"Umsatz KW 1–{j.bis_kw}", "stueck": f"Stück KW 1–{j.bis_kw}"})
    return tabellen
