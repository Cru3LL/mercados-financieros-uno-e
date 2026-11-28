"""Parámetros del primer paso del proyecto de Mercados Financieros."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
START = "2016-10-01"
END = "2026-09-30"
DV = ["6", "K", "K"]
AFP = "uno"
FUND = "E"
# El orden de este diccionario también es el orden de las columnas de las curvas.
MATURITIES = {
    "DGS1MO": ("1m", 1 / 12),
    "DGS3MO": ("3m", 3 / 12),
    "DGS6MO": ("6m", 6 / 12),
    "DGS1": ("1y", 1.0),
    "DGS2": ("2y", 2.0),
    "DGS3": ("3y", 3.0),
    "DGS5": ("5y", 5.0),
    "DGS7": ("7y", 7.0),
    "DGS10": ("10y", 10.0),
    "DGS20": ("20y", 20.0),
    "DGS30": ("30y", 30.0),
}
FED_DATES = ["2023-12-31", "2024-12-31", "2025-12-31", END]
TENORS_YEARS = {"3m": .25, "6m": .5, "9m": .75, "12m": 1.,
                "18m": 1.5, "2y": 2., "5y": 5., "10y": 10.}
BDE_TABLES = {
    "DER_RES_POS_02": "Resumen de derivados vigentes de fondos de pensiones",
    "DER_TAS_FP_STO_01": "Swaps de tasas extranjeras vigentes de fondos de pensiones",
}
