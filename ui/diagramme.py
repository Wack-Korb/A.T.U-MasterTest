"""Plotly-Diagramme im Corporate Design (dunkel, Gold = aktuelles Jahr, Grau = Vorjahr).

Regeln: eine Werte-Achse je Diagramm, dünne Linien (2 px), Marker ≥ 8 px, Legende bei
≥ 2 Reihen plus Beschriftung am Linienende, zurückhaltendes Gitter, Hover-Infos an jedem Punkt.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from core import analysen, format

GOLD = "#C9A45C"
GRAU_VJ = "#8C8C8C"
TEXT = "#F2F2F2"
TEXT_LEISE = "#A8A8A8"
GITTER = "#2E2E2E"
FLAECHE = "#000000"
# Statusfarben (nur für besser/schlechter, immer mit ▲/▼ und Wert beschriftet)
STATUS_GUT = "#0aac23"
STATUS_KRITISCH = "#dc3c3d"
# Einfarbige Gold-Abstufung (dunkel -> hell) für Mengen auf dunklem Grund
GOLD_SKALA = [[0.0, "#5A4A2A"], [0.5, "#A88A4E"], [1.0, "#F0D9A6"]]

SCHRIFT = dict(family="Source Sans Pro, Segoe UI, Arial, sans-serif", color=TEXT, size=13)


def _grundlayout(fig: go.Figure, hoehe: int = 380, legende: bool = True) -> go.Figure:
    fig.update_layout(
        height=hoehe, margin=dict(l=8, r=8, t=36, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=SCHRIFT,
        hoverlabel=dict(bgcolor="#1A1A1A", bordercolor=GOLD, font=dict(color=TEXT, size=13)),
        showlegend=legende,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
                    font=dict(color=TEXT_LEISE)),
        separators=",.",   # deutsche Dezimal- und Tausendertrennzeichen
    )
    fig.update_xaxes(showgrid=False, linecolor="#444", tickfont=dict(color=TEXT_LEISE), zeroline=False)
    fig.update_yaxes(gridcolor=GITTER, linecolor="#444", tickfont=dict(color=TEXT_LEISE), zeroline=False,
                     rangemode="tozero")
    return fig


# ================================================================= Jahresvergleichs-Kurve


def jahresvergleich(verlauf: pd.DataFrame, jahr: int, mass: str) -> go.Figure:
    """Linien je KW: aktuelles Jahr (Gold) gegen Vorjahr (Grau gestrichelt)."""
    ist_eur = mass == "umsatz"
    einheit = " €" if ist_eur else " Stk."
    fig = go.Figure()
    for spalte, name, farbe, strich in ((f"{mass}_vj", str(jahr - 1), GRAU_VJ, "dash"),
                                        (mass, str(jahr), GOLD, "solid")):
        werte = verlauf[spalte]
        text = [format.euro(v, 0) if ist_eur else format.zahl(v) for v in werte]
        fig.add_trace(go.Scatter(
            x=verlauf["kw"], y=werte, name=name, mode="lines+markers",
            line=dict(color=farbe, width=2, dash=strich), marker=dict(size=8, color=farbe),
            customdata=text, hovertemplate=f"{name}: %{{customdata}}<extra></extra>",
        ))
        # Beschriftung am Linienende (Identität nicht nur über Farbe)
        if len(verlauf):
            fig.add_annotation(x=verlauf["kw"].iloc[-1], y=werte.iloc[-1], text=f"<b>{name}</b>",
                               showarrow=False, xanchor="left", xshift=8, font=dict(color=TEXT, size=12))
    _grundlayout(fig, 380)
    fig.update_layout(hovermode="x unified", margin=dict(r=48))
    fig.update_xaxes(title=None, tickprefix="KW ", dtick=1 if len(verlauf) <= 26 else 2,
                     showspikes=True, spikecolor="#555", spikethickness=1, spikedash="solid")
    fig.update_yaxes(title=None, ticksuffix=einheit, tickformat=",.0f")
    return fig


# ================================================================= Karte


def karte(daten: analysen.KartenDaten, mass: str) -> go.Figure:
    """Deutschland-Umriss mit Stadtpunkten (Größe und Farbe = Umsatz bzw. Stück)."""
    fig = go.Figure()
    for ring in analysen.deutschland_umriss():
        lons, lats = zip(*ring)
        fig.add_trace(go.Scatter(x=lons, y=lats, mode="lines", fill="toself", fillcolor="#151515",
                                 line=dict(color="#4A4A4A", width=1), hoverinfo="skip", showlegend=False))
    s = daten.staedte
    if not s.empty:
        werte = s[mass].clip(lower=0)
        groesse = 8 + 30 * (werte / werte.max()) ** 0.5 if werte.max() > 0 else pd.Series(8, index=s.index)
        ist_eur = mass == "umsatz"
        info = [
            f"<b>{row.stadt}</b><br>{int(row.filialen)} Filiale(n)<br>"
            f"Umsatz: {format.euro(row.umsatz, 0)}<br>Stück: {format.zahl(row.stueck)}<br>"
            f"Umsatz ggü. VJ: {format.prozent(row.diff_pct)}"
            for row in s.itertuples()
        ]
        # kleine Punkte oben zeichnen (große zuerst)
        reihenfolge = werte.sort_values(ascending=False).index
        fig.add_trace(go.Scatter(
            x=s.loc[reihenfolge, "lon"], y=s.loc[reihenfolge, "lat"], mode="markers",
            marker=dict(size=groesse.loc[reihenfolge], color=werte.loc[reihenfolge], colorscale=GOLD_SKALA,
                        line=dict(color=FLAECHE, width=1.5), opacity=0.95,
                        colorbar=dict(title=dict(text="€" if ist_eur else "Stk.", font=dict(color=TEXT_LEISE)),
                                      tickfont=dict(color=TEXT_LEISE), thickness=10, len=0.6,
                                      tickformat=",.0f")),
            customdata=s.loc[reihenfolge, "stadt"],
            text=[info[i] for i in reihenfolge], hovertemplate="%{text}<extra></extra>",
            showlegend=False, name="Städte",
        ))
    _grundlayout(fig, 560, legende=False)
    # Längen-/Breitengrad grob flächentreu darstellen (Faktor ~cos(51°))
    fig.update_xaxes(visible=False, range=[5.6, 15.3])
    fig.update_yaxes(visible=False, range=[47.1, 55.2], scaleanchor="x", scaleratio=1.59, rangemode="normal")
    fig.update_layout(dragmode="pan", clickmode="event+select", margin=dict(l=0, r=0, t=10, b=0))
    return fig


# ================================================================= Gewinner / Verlierer


def gewinner_verlierer(gewinner: pd.DataFrame, verlierer: pd.DataFrame, ist_eur: bool) -> go.Figure:
    """Horizontale Balken: Veränderung ggü. Vorjahr (eine Achse, Null in der Mitte)."""
    teil = pd.concat([gewinner, verlierer.iloc[::-1]]).iloc[::-1]
    fmt = (lambda v: format.euro(v, 0)) if ist_eur else (lambda v: format.zahl(v, 1))
    farben = [STATUS_GUT if d > 0 else STATUS_KRITISCH for d in teil["diff"]]
    texte = [("▲ " if d > 0 else "▼ ") + fmt(abs(d)) for d in teil["diff"]]
    fig = go.Figure(go.Bar(
        x=teil["diff"], y=teil["name"], orientation="h", marker=dict(color=farben, cornerradius=4),
        text=texte, textposition="outside", textfont=dict(color=TEXT, size=12), cliponaxis=False,
        customdata=[[fmt(w), fmt(v), format.prozent(p)] for w, v, p in
                    zip(teil["wert"], teil["wert_vj"], teil["diff_pct"])],
        hovertemplate="<b>%{y}</b><br>aktuell: %{customdata[0]}<br>Vorjahr: %{customdata[1]}"
                      "<br>Veränderung: %{customdata[2]}<extra></extra>",
    ))
    _grundlayout(fig, max(220, 34 * len(teil) + 60), legende=False)
    grenze = max(abs(teil["diff"]).max(), 1) * 1.35
    fig.update_xaxes(range=[-grenze, grenze], showticklabels=False, zeroline=True, zerolinecolor="#666")
    fig.update_yaxes(gridcolor="rgba(0,0,0,0)", automargin=True, rangemode="normal")
    fig.update_layout(bargap=0.35, margin=dict(t=10))
    return fig


# ================================================================= Jahresüberblick


def monatsvergleich(tabelle: pd.DataFrame, jahr: int, mass: str, spalte_name: str = "name") -> go.Figure:
    """Gruppierte Säulen je Monat/Quartal: aktuelles Jahr Gold, Vorjahr Grau."""
    ist_eur = mass == "umsatz"
    fmt = (lambda v: format.euro(v, 0)) if ist_eur else format.zahl
    fig = go.Figure()
    for spalte, name, farbe in ((f"{mass}_vj", str(jahr - 1), GRAU_VJ), (mass, str(jahr), GOLD)):
        fig.add_trace(go.Bar(
            x=tabelle[spalte_name], y=tabelle[spalte], name=name, marker=dict(color=farbe, cornerradius=4),
            customdata=[fmt(v) for v in tabelle[spalte]], hovertemplate=f"{name}: %{{customdata}}<extra></extra>",
        ))
    _grundlayout(fig, 340)
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08, hovermode="x unified")
    fig.update_yaxes(ticksuffix=" €" if ist_eur else "", tickformat=",.0f")
    return fig


def anteile(gruppen: pd.DataFrame) -> go.Figure:
    """Anteil der Produktgruppen am Umsatz als sortierte Balken (eine Farbe, Werte direkt beschriftet)."""
    t = gruppen.sort_values("umsatz")
    fig = go.Figure(go.Bar(
        x=t["anteil"], y=t["produktgruppe"], orientation="h", marker=dict(color=GOLD, cornerradius=4),
        text=[f"{format.prozent(a, vorzeichen=False)} · {format.euro(u, 0)}" for a, u in zip(t["anteil"], t["umsatz"])],
        textposition="outside", textfont=dict(color=TEXT), cliponaxis=False,
        hovertemplate="<b>%{y}</b><br>Anteil: %{x:.1f} %<extra></extra>",
    ))
    _grundlayout(fig, max(220, 44 * len(t) + 40), legende=False)
    fig.update_xaxes(showticklabels=False, range=[0, max(t["anteil"].max(), 1) * 1.6])
    fig.update_yaxes(gridcolor="rgba(0,0,0,0)", rangemode="normal")
    fig.update_layout(margin=dict(t=10))
    return fig


def mehrjahr(tabelle: pd.DataFrame, jahr: int, mass: str) -> go.Figure:
    """Säulen je Jahr (gleicher Zeitraum); das gewählte Jahr in Gold, frühere in Grau."""
    ist_eur = mass == "umsatz"
    fmt = (lambda v: format.euro(v, 0)) if ist_eur else format.zahl
    fig = go.Figure(go.Bar(
        x=tabelle["jahr"].astype(str), y=tabelle[mass],
        marker=dict(color=[GOLD if j == jahr else GRAU_VJ for j in tabelle["jahr"]], cornerradius=4),
        text=[fmt(v) for v in tabelle[mass]], textposition="outside", textfont=dict(color=TEXT),
        cliponaxis=False, hovertemplate="%{x}: %{text}<extra></extra>",
    ))
    _grundlayout(fig, 300, legende=False)
    fig.update_yaxes(ticksuffix=" €" if ist_eur else "", tickformat=",.0f")
    fig.update_layout(bargap=0.45)
    return fig
