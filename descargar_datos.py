"""Descarga OPCIONAL; main.py funciona sin conexión.

python descargar_datos.py --fred-api
python descargar_datos.py --fuentes-publicas
python descargar_datos.py --fred-publico

La primera opción usa fredapi.Fred. Las otras no simulan una llamada a esa API.
Las carteras históricas se descargan desde el formulario oficial en el navegador;
se incluyen ya los tres CSV anuales originales necesarios, dentro de un ZIP.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests
from bs4 import BeautifulSoup

from config import BDE_TABLES, END, MATURITIES, RAW, ROOT, START


def read_local_key() -> str:
    """Lee únicamente el archivo local exigido; no imprime ni guarda la clave."""
    path = ROOT / "FRED_API_KEY.env"
    if not path.exists():
        raise SystemExit("Falta FRED_API_KEY.env. Copie FRED_API_KEY.env.example con ese nombre y agregue su clave personal. No la envíe por chat.")
    pairs = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            pairs[key.strip()] = value.strip().strip("\"'")
    value = pairs.get("FRED_API_KEY", "")
    if not re.fullmatch(r"[a-z0-9]{32}", value):
        raise SystemExit("FRED_API_KEY.env debe contener FRED_API_KEY= seguido de su clave FRED válida de 32 caracteres.")
    return value


def download_fred_api() -> None:
    key = read_local_key()
    from fredapi import Fred  # Librería indicada en el enunciado.

    fred = Fred(api_key=key)
    require_months = pd.period_range(START, END, freq="M")
    target = RAW / "fred_api"
    RAW.mkdir(parents=True, exist_ok=True)
    provenance = {"fuente": "FRED API", "libreria": "fredapi.Fred",
                  "endpoint": "https://api.stlouisfed.org/fred/series/observations",
                  "observation_start": START, "observation_end": END,
                  "descarga_utc": datetime.now(timezone.utc).isoformat(), "series": []}
    # Se descargan y verifican TODAS antes de reemplazar una fotografía anterior.
    with tempfile.TemporaryDirectory(prefix="fred_descarga_", dir=RAW) as stage_dir:
        stage = Path(stage_dir)
        for sid in MATURITIES:
            try:
                series = fred.get_series(sid, observation_start=START, observation_end=END)
            except Exception as exc:
                # La excepción original podría contener una URL con la API key.
                raise SystemExit(f"FRED no completó {sid} ({type(exc).__name__}). Revise clave y conexión. Se conservaron los datos anteriores.") from None
            series = pd.to_numeric(series, errors="coerce")
            series.index = pd.to_datetime(series.index)
            series = series.loc[START:END].sort_index()
            actual = series.dropna().index.to_period("M").unique()
            if list(actual) != list(require_months) or series.index.duplicated().any():
                raise SystemExit(f"FRED devolvió cobertura incompleta o fechas repetidas para {sid}; no se reemplaza la fotografía anterior.")
            frame = series.rename(sid).rename_axis("observation_date").reset_index()
            dest = stage / f"{sid}.csv"
            frame.to_csv(dest, index=False, date_format="%Y-%m-%d")
            provenance["series"].append({"serie": sid, "filas_diarias": len(frame),
                                         "sha256": hashlib.sha256(dest.read_bytes()).hexdigest()})
            print(f"API FRED: {sid}, {len(frame)} filas diarias.")
        (stage / "procedencia.json").write_text(json.dumps(provenance, indent=2, ensure_ascii=False), encoding="utf-8")
        if target.exists():
            # Preservar la fotografía anterior para permitir auditoría de revisiones.
            old = RAW / ("fred_api_anterior_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
            target.rename(old)
        shutil.copytree(stage, target)
    print("Descarga por API completa. Ejecute python main.py para regenerar las bases.")


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://www.spensiones.cl/portal/institucional/594/w3-propertyname-621.html"})
    return s


def store_response(response: requests.Response, path: Path, source: str, params: dict | None = None) -> None:
    response.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Preservar cada respuesta anterior si realmente cambió.
    if path.exists() and path.read_bytes() != response.content:
        old = RAW / "versiones_anteriores" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f") / path.relative_to(RAW)
        old.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, old)
    path.write_bytes(response.content)
    log = ROOT / "data" / "registro_actualizaciones.jsonl"
    entry = {"archivo": str(path.relative_to(ROOT)), "fuente": source,
             "parametros": params or {}, "descarga_utc": datetime.now(timezone.utc).isoformat(),
             "sha256": hashlib.sha256(response.content).hexdigest(), "bytes": len(response.content)}
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"Descargado: {path.relative_to(ROOT)}")


def download_public_fred() -> None:
    """Ruta explícita de CSV público: útil para contraste, sin autenticación API."""
    with session() as s:
        for sid in MATURITIES:
            url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
            params = {"id": sid, "cosd": START, "coed": END}
            r = s.get(url, params=params, timeout=60)
            r.raise_for_status()
            if not r.content.startswith(b"observation_date,"):
                raise RuntimeError(f"La respuesta de FRED {sid} no es un CSV de observaciones.")
            store_response(r, RAW / "fred_publico" / f"{sid}.csv", url, params)


def download_bde(s: requests.Session, code: str) -> None:
    """Reproduce la exportación pública oficial, con precisión del XLSX."""
    url = f"https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_DERYSPOT/MN_DERYSPOT/{code}?id5=SI"
    r = s.get(url, timeout=60)
    r.raise_for_status()
    soup = BeautifulSoup(r.content, "html.parser")
    form = soup.find("form", id="frmExportExcel")
    if form is None:
        raise RuntimeError(f"Cambió la página del cuadro BDE {code}; revisar descarga manual.")
    payload = {x["name"]: x.get("value", "") for x in form.find_all("input", attrs={"name": True})}
    payload.update({"IsVertical": "true", "IsFullSeries": "true", "SoloSeries": "N", "Series": "[]",
                    "fechaInicio": "2022", "fechaTermino": "2026", "fechaDiaria": "2026"})
    export = s.post(urljoin(url, form["action"]), data=payload, timeout=60)
    export.raise_for_status()
    if not export.content.startswith(b"PK"):
        raise RuntimeError(f"BDE {code} no devolvió un archivo XLSX.")
    # No se registra el token temporal de la sesión.
    store_response(r, RAW / "bde" / f"{code}.html", url)
    store_response(export, RAW / "bde" / f"{code}.xlsx", urljoin(url, form["action"]), {"cuadro": code, "formato": "XLSX", "IsVertical": True, "IsFullSeries": True})


def download_other_public_sources() -> None:
    with session() as s:
        url = "https://federalreserve.gov/data/yield-curve-tables/feds200628.csv"
        r = s.get(url, timeout=90)
        r.raise_for_status()
        if b"SVENPY01" not in r.content[:6000]:
            raise RuntimeError("La Reserva Federal no devolvió el CSV esperado.")
        store_response(r, RAW / "fed" / "feds200628.csv", url)
        url = "https://www.spensiones.cl/apps/valoresCuotaFondo/vcfAFPxls.php"
        params = {"aaaaini": "2025", "aaaafin": "2026", "tf": "E", "fecconf": "20261031"}
        r = s.get(url, params=params, timeout=60)
        r.raise_for_status()
        if b"UNO" not in r.content[:1000]:
            raise RuntimeError("SP no devolvió los valores de las siete AFP esperadas.")
        store_response(r, RAW / "sp_valor_cuota" / "fondo_E_2025_2026.csv", url, params)
        url = "https://www.spensiones.cl/apps/vMonetarios.php"
        for date in pd.date_range("2025-12-31", END, freq="ME"):
            params = {"aaaaVM": str(date.year), "mmVM": f"{date.month:02d}", "btn": "Buscar"}
            r = s.post(url, data=params, timeout=60)
            store_response(r, RAW / "sp_monetarios" / f"valores_monetarios_{date:%Y%m}.html", url, params)
        for code in BDE_TABLES:
            download_bde(s, code)
    print("Fuentes públicas actualizadas. Las carteras se actualizan mediante el formulario oficial; consulte README.md.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--fred-api", action="store_true", help="Descargar las 11 CMT usando fredapi.Fred y FRED_API_KEY.env.")
    group.add_argument("--fuentes-publicas", action="store_true", help="Actualizar Fed, valor cuota, UF/dólar y cuadros BDE por sus exportaciones oficiales.")
    group.add_argument("--fred-publico", action="store_true", help="Descarga explícita del CSV público; NO equivale a una descarga API autenticada.")
    args = parser.parse_args()
    if args.fred_api:
        download_fred_api()
    elif args.fuentes_publicas:
        download_other_public_sources()
    else:
        download_public_fred()


if __name__ == "__main__":
    main()
