"""Liest die Einstellungen aus config.toml."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

PROJEKT_ORDNER = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Konfiguration:
    import_ordner: Path
    db_pfad: Path
    pruef_wochentag: int  # 0 = Montag
    pruef_stunde: int
    pruef_minute: int


def _pfad(wert: str) -> Path:
    p = Path(wert)
    return p if p.is_absolute() else PROJEKT_ORDNER / p


def lade_konfiguration(datei: Path | None = None) -> Konfiguration:
    datei = datei or PROJEKT_ORDNER / "config.toml"
    with open(datei, "rb") as f:
        roh = tomllib.load(f)
    stunde, minute = (int(x) for x in str(roh.get("pruef_uhrzeit", "10:00")).split(":"))
    # Umgebungsvariablen haben Vorrang (z. B. für Tests oder einen zweiten Server)
    return Konfiguration(
        import_ordner=_pfad(os.environ.get("ATU_IMPORT_ORDNER") or roh.get("import_ordner", "daten/eingang")),
        db_pfad=_pfad(os.environ.get("ATU_DB_PFAD") or roh.get("db_pfad", "daten/atu.sqlite")),
        pruef_wochentag=int(roh.get("pruef_wochentag", 0)),
        pruef_stunde=stunde,
        pruef_minute=minute,
    )
