"""Regenera las bases de esta etapa SIN internet y SIN claves.

Ejecutar por separado: python preparar_datos.py
El análisis completo se ejecuta con python main.py.
"""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from bs4 import BeautifulSoup
from openpyxl import load_workbook

from config import (AFP, DV, END, FED_DATES, FUND, MATURITIES, PROCESSED,
                    RAW, ROOT, START, TENORS_YEARS)

CHECKS: list[dict] = []


def require(condition: bool, description: str) -> None:
    """Validación de integridad: un fallo detiene el procesamiento."""
    CHECKS.append({"control": description, "resultado": bool(condition)})
    if not condition:
        raise ValueError(description)


def save(df: pd.DataFrame, name: str) -> None:
    df.to_csv(PROCESSED / name, index=False, encoding="utf-8-sig",
              date_format="%Y-%m-%d")


def cl_number(value) -> float:
    """Números chilenos del HTML/CSV: 39.727,96 -> 39727.96."""
    s = str(value).replace("$", "").replace("\xa0", "").strip()
    return np.nan if s in {"", "--", "None", "nan"} else float(s.replace(".", "").replace(",", "."))


def prepare_cmt() -> dict:
    api_paths = [RAW / "fred_api" / f"{sid}.csv" for sid in MATURITIES]
    # Solo se usa la API si están las once series Y su registro de procedencia.
    api_ready = all(p.exists() for p in api_paths) and (RAW / "fred_api" / "procedencia.json").exists()
    folder = RAW / ("fred_api" if api_ready else "fred_publico")
    frames, monthly = [], []
    expected = pd.period_range(START, END, freq="M")
    for sid, (label, years) in MATURITIES.items():
        d = pd.read_csv(folder / f"{sid}.csv", parse_dates=["observation_date"])
        d[sid] = pd.to_numeric(d[sid], errors="coerce")
        d = d.loc[d.observation_date.between(START, END)].sort_values("observation_date")
        require(not d.observation_date.duplicated().any(), f"{sid}: fechas diarias únicas")
        valid = d.dropna(subset=[sid]).copy()
        valid["mes"] = valid.observation_date.dt.to_period("M")
        # tail(1) conserva la FECHA del último dato, sin promediar ni arrastrar meses.
        eom = valid.groupby("mes", sort=True).tail(1)
        require(list(eom.mes) == list(expected), f"{sid}: 120 cierres mensuales completos")
        require((eom.observation_date.dt.day_of_week < 5).all(), f"{sid}: cierres en días de semana")
        monthly.append(pd.DataFrame({
            "fecha_fin_mes": eom.mes.dt.to_timestamp(how="end").dt.normalize(),
            "fecha_observacion": eom.observation_date,
            "serie": sid, "madurez": label, "madurez_anios": years,
            "tasa_pct": eom[sid],
        }))
        frames.append(d.set_index("observation_date")[[sid]])
    daily = pd.concat(frames, axis=1).sort_index().reset_index()
    save(daily.rename(columns={"observation_date": "fecha"}), "cmt_diarias.csv")
    long = pd.concat(monthly, ignore_index=True)
    require(len(long) == 1320, "CMT: 120 meses x 11 madureces = 1.320 datos")
    require(long.groupby("fecha_fin_mes").fecha_observacion.nunique().eq(1).all(),
            "CMT: las once tasas de cada curva corresponden a la misma fecha")
    save(long, "cmt_mensuales_largo.csv")
    wide = long.pivot(index="fecha_fin_mes", columns="madurez", values="tasa_pct")
    wide = wide[[x[0] for x in MATURITIES.values()]].reset_index()
    dates = long.groupby("fecha_fin_mes", as_index=False).fecha_observacion.first()
    save(dates.merge(wide, on="fecha_fin_mes"), "cmt_mensuales.csv")
    save(pd.DataFrame([{"serie": sid, "madurez": label, "madurez_anios": years,
                        "unidad": "porcentaje anual", "fuente": f"https://fred.stlouisfed.org/series/{sid}"}
                       for sid, (label, years) in MATURITIES.items()]), "catalogo_cmt.csv")
    return {"meses": 120, "madureces": 11, "observaciones": len(long),
            "ruta_usada": "API FRED mediante fredapi" if api_ready else "CSV público oficial de FRED",
            "descarga_API_ejecutada": api_ready}


def prepare_fed() -> dict:
    path = RAW / "fed" / "feds200628.csv"
    with path.open(encoding="utf-8-sig") as f:
        lines = f.readlines()
    skip = next(i for i, line in enumerate(lines) if line.startswith("Date,"))
    cols = [f"SVENPY{i:02d}" for i in range(1, 31)]
    d = pd.read_csv(path, skiprows=skip, usecols=["Date", *cols], parse_dates=["Date"])
    rows = []
    for target in FED_DATES:
        period = pd.Timestamp(target).to_period("M")
        valid = d.loc[d.Date.dt.to_period("M").eq(period)].dropna(subset=cols).sort_values("Date")
        require(not valid.empty, f"SVENPY: curva disponible para {period}")
        row = valid.tail(1).copy()
        row.insert(0, "fecha_fin_mes", pd.Timestamp(target))
        rows.append(row)
    result = pd.concat(rows, ignore_index=True).rename(columns={"Date": "fecha_observacion"})
    require(result[cols].notna().all().all(), "SVENPY: 4 curvas completas de 30 madureces")
    save(result, "svenpy_cuatro_fechas.csv")
    long = result.melt(id_vars=["fecha_fin_mes", "fecha_observacion"], value_vars=cols,
                       var_name="serie", value_name="tasa_par_pct")
    long["madurez_anios"] = long.serie.str[-2:].astype(int)
    save(long.sort_values(["fecha_fin_mes", "madurez_anios"]), "svenpy_largo.csv")
    return {"curvas": 4, "madureces": 30,
            "fechas_observadas": result.fecha_observacion.dt.strftime("%Y-%m-%d").tolist()}


def prepare_fund() -> dict:
    # Se conservan los datos confirmados, identificados por su fecha ISO.
    path = RAW / "sp_valor_cuota" / "fondo_E_2025_2026.csv"
    records = []
    import csv
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.reader(f, delimiter=";"):
            if row and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[0].strip()):
                require(len(row) == 15, "SP cuota: siete AFP con dos columnas cada una")
                records.append({"fecha": pd.Timestamp(row[0]), "valor_cuota_clp": cl_number(row[13]),
                                "patrimonio_clp": int(row[14])})
    d = pd.DataFrame(records).sort_values("fecha")
    require(not d.fecha.duplicated().any(), "SP cuota: fechas únicas")
    require(d[["valor_cuota_clp", "patrimonio_clp"]].gt(0).all().all(), "SP cuota: valores positivos")
    save(d.loc[d.fecha.between("2025-12-01", END)], "uno_E_valor_cuota_diario.csv")
    targets = pd.date_range("2025-12-31", END, freq="ME")
    closing = d.set_index("fecha").reindex(targets).rename_axis("fecha_fin_mes").reset_index()
    require(closing.notna().all().all(), "Uno E: diez cierres exactos, diciembre 2025 a septiembre 2026")
    save(closing, "uno_E_patrimonio_valor_cuota.csv")

    monetary = []
    for path in sorted((RAW / "sp_monetarios").glob("valores_monetarios_*.html")):
        month = path.stem.rsplit("_", 1)[1]
        s = BeautifulSoup(path.read_bytes(), "html.parser")
        for tr in s.select("tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all("td", recursive=False)]
            if len(cells) == 4 and re.fullmatch(r"\d{2}", cells[0]):
                monetary.append({"fecha": pd.Timestamp(f"{month[:4]}-{month[4:]}-{cells[0]}"),
                                 "usd_clp_sp": cl_number(cells[1]), "uf_clp": cl_number(cells[2]),
                                 "ivp_clp": cl_number(cells[3])})
    m = pd.DataFrame(monetary).sort_values("fecha")
    require(not m.fecha.duplicated().any(), "SP monetarios: fechas únicas")
    require(m[["usd_clp_sp", "uf_clp"]].gt(0).all().all(), "SP monetarios: UF y dólar completos y positivos")
    save(m, "uf_dolar_diarios_SP.csv")
    result = closing.merge(m, left_on="fecha_fin_mes", right_on="fecha", how="left").drop(columns="fecha")
    require(result[["uf_clp", "usd_clp_sp"]].notna().all().all(), "UF y dólar: diez cierres exactos disponibles")
    result["afp"] = "Uno"
    result["fondo"] = FUND
    save(result, "uno_E_uf_dolar_mensual.csv")
    return {"cierres": len(result), "primero": "2025-12-31", "ultimo": END,
            "fuente_uf_dolar": "Valores monetarios, Superintendencia de Pensiones"}


def read_bde(code: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    w = load_workbook(RAW / "bde" / f"{code}.xlsx", read_only=True, data_only=True)
    rows = list(w["Cuadro"].values)
    start = next(i for i, row in enumerate(rows) if row and row[0] == "Periodo")
    labels = list(rows[start])
    data = pd.DataFrame(rows[start + 1:], columns=labels)
    data = data.loc[data.iloc[:, 0].map(lambda x: isinstance(x, datetime))].copy()
    data["Periodo"] = pd.to_datetime(data["Periodo"]) + pd.offsets.MonthEnd(0)
    series_rows = list(w["Series"].values)
    catalog = pd.DataFrame(series_rows[1:], columns=["serie", "descripcion"])
    catalog["cuadro"] = code
    w.close()
    require(data.Periodo.max() >= pd.Timestamp(END), f"BDE {code}: llega a septiembre de 2026")
    return data, catalog


def prepare_siid() -> dict:
    totals, meta1 = read_bde("DER_RES_POS_02")
    swaps, meta2 = read_bde("DER_TAS_FP_STO_01")
    # Nombres por posición verificada en el cuadro original: no se suman subtotales.
    totals.columns = ["fecha_fin_mes", "total_mm_usd", "tipo_cambio_mm_usd", "fx_me_me_mm_usd",
                      "fx_me_ml_mm_usd", "inflacion_uf_clp_mm_usd", "tasa_interes_mm_usd",
                      "swap_camara_mm_usd", "swap_extranjera_mm_usd"]
    swaps.columns = ["fecha_fin_mes", "total_mm_usd", "compra_variable_mm_usd", "venta_variable_mm_usd",
                     "neto_variable_mm_usd", "separador_sectores", "bancos_total_mm_usd",
                     "bancos_compra_variable_mm_usd", "bancos_venta_variable_mm_usd",
                     "bancos_neto_variable_mm_usd", "no_residentes_total_mm_usd",
                     "no_residentes_compra_variable_mm_usd", "no_residentes_venta_variable_mm_usd",
                     "no_residentes_neto_variable_mm_usd"]
    swaps = swaps.drop(columns="separador_sectores")
    for frame in (totals, swaps):
        for col in frame.columns[1:]:
            frame[col] = pd.to_numeric(frame[col], errors="raise")
        require(not frame.fecha_fin_mes.duplicated().any(), "BDE: meses únicos")
    # Tolerancia absoluta de 0,0001 millones USD = 100 USD: preserva los
    # pequeños redondeos entre cifras de la propia publicación, sin ajustarlas.
    def same(a, b):
        return np.allclose(a, b, rtol=0, atol=0.0001)

    require(same(totals.total_mm_usd, totals.tipo_cambio_mm_usd + totals.inflacion_uf_clp_mm_usd + totals.tasa_interes_mm_usd),
            "SIID: total = tipo de cambio + inflación + tasas de interés")
    require(same(swaps.total_mm_usd, swaps.compra_variable_mm_usd + swaps.venta_variable_mm_usd),
            "SIID: swaps brutos = compras variables + ventas variables")
    require(same(swaps.neto_variable_mm_usd, swaps.compra_variable_mm_usd - swaps.venta_variable_mm_usd),
            "SIID: neto variable = compra variable - venta variable")
    require(same(swaps.total_mm_usd, swaps.bancos_total_mm_usd + swaps.no_residentes_total_mm_usd),
            "SIID: bancos + no residentes = total swaps")
    require(same(swaps.total_mm_usd, totals.swap_extranjera_mm_usd), "SIID: totales coinciden entre cuadros")
    reconciliations = [
        ("Total derivados menos suma subyacentes", totals.total_mm_usd - totals.tipo_cambio_mm_usd - totals.inflacion_uf_clp_mm_usd - totals.tasa_interes_mm_usd),
        ("Total swaps menos compras y ventas variables", swaps.total_mm_usd - swaps.compra_variable_mm_usd - swaps.venta_variable_mm_usd),
        ("Neto publicado menos compra variable menos venta variable", swaps.neto_variable_mm_usd - (swaps.compra_variable_mm_usd - swaps.venta_variable_mm_usd)),
        ("Total swaps menos sectores", swaps.total_mm_usd - swaps.bancos_total_mm_usd - swaps.no_residentes_total_mm_usd),
    ]
    save(pd.DataFrame([{"conciliacion": name, "max_diferencia_absoluta_usd": float(diff.abs().max() * 1_000_000),
                        "tolerancia_usd": 100} for name, diff in reconciliations]), "conciliaciones_siid.csv")
    # En SIID COM/VTA se refieren a la PATA VARIABLE. Se invierten para tasa fija.
    swaps["compra_fija_usd"] = swaps.venta_variable_mm_usd * 1_000_000
    swaps["venta_fija_usd"] = swaps.compra_variable_mm_usd * 1_000_000
    swaps["neto_compra_fija_usd"] = swaps.compra_fija_usd - swaps.venta_fija_usd
    for frame, name in [(totals, "siid_totales_subyacente.csv"), (swaps, "siid_swaps_extranjeros.csv")]:
        save(frame.loc[frame.fecha_fin_mes.between("2023-10-01", END)], name)
        require(len(frame.loc[frame.fecha_fin_mes.between("2023-10-01", END)]) == 36,
                f"{name}: 36 meses, octubre 2023 a septiembre 2026")
    save(pd.concat([meta1, meta2], ignore_index=True), "catalogo_series_BDE.csv")
    return {"meses": 36, "unidad_original": "millones de USD", "precision": "valores del Excel, sin redondear el HTML",
            "convencion": "Compra variable SIID = venta fija; venta variable SIID = compra fija"}


def prepare_portfolios() -> dict:
    archive = RAW / "sp_carteras" / "carteras_2024_2026_originales.zip"
    holdings, sofr, calendars = [], [], []
    with zipfile.ZipFile(archive) as z:
        for year in (2024, 2025, 2026):
            with z.open(f"cartera_mensual_{year}.csv") as f:
                d = pd.read_csv(f, sep=";", dtype=str, keep_default_na=False, encoding="utf-8")
            d = d.loc[d.fecha.between("20240101", "20260930")]
            u = d.loc[d.afp.str.strip().eq(AFP) & d.tipo_de_fondo.str.strip().eq(FUND)].copy()
            require(not u.empty, f"Carteras {year}: hay registros de Uno E")
            for date in sorted(d.fecha.unique()):
                require(u.fecha.eq(date).any(), f"{date}: Uno E está presente en la cartera original")
                calendars.append({"fecha_cartera": pd.to_datetime(date, format="%Y%m%d")})
            holdings.append(u)
            match = u.tasa_pactada_del_fondo_swap.str.contains("SFRUS$360", regex=False) | u.tasa_pactada_de_la_contraparte_swap.str.contains("SFRUS$360", regex=False)
            x = u.loc[match].copy()
            x["archivo_origen"] = f"cartera_mensual_{year}.csv"
            x["fila_archivo"] = x.index + 2  # Encabezado = línea 1; preserva el índice de la fuente.
            sofr.append(x)
    u = pd.concat(holdings, ignore_index=True)
    save(u, "uno_E_cartera_completa_observada.csv")
    x = pd.concat(sofr, ignore_index=True)
    save(x, "uno_E_swaps_SOFR_campos_originales.csv")
    # No se eliminan duplicados: una fila reportada es una posición y puede compartir nemo.
    x["fecha_cartera"] = pd.to_datetime(x.fecha, format="%Y%m%d")
    x["fecha_fin_mes"] = x.fecha_cartera + pd.offsets.MonthEnd(0)
    payer_fixed = x.tasa_pactada_del_fondo_swap.str.startswith("FIJAUS$")
    receiver_fixed = x.tasa_pactada_de_la_contraparte_swap.str.startswith("FIJAUS$")
    require((payer_fixed ^ receiver_fixed).all(), "Swaps: exactamente una pata fija en cada registro")
    require((x.loc[payer_fixed, "tasa_pactada_de_la_contraparte_swap"].str.startswith("SFRUS$360")).all(),
            "Swaps: el fondo que paga fija recibe SOFR")
    require((x.loc[receiver_fixed, "tasa_pactada_del_fondo_swap"].str.startswith("SFRUS$360")).all(),
            "Swaps: el fondo que recibe fija paga SOFR")
    x["sentido_fija"] = np.where(receiver_fixed, "compra_fija", "venta_fija")
    fixed_text = x.tasa_pactada_de_la_contraparte_swap.where(receiver_fixed, x.tasa_pactada_del_fondo_swap)
    fixed_match = fixed_text.str.extract(r"^FIJAUS\$([+-]?\d+,\d+)ACT/360$", expand=False)
    require(fixed_match.notna().all(), "Swaps: tasas fijas ACT/360 interpretables")
    x["tasa_fija_pct"] = fixed_match.str.replace(",", ".", regex=False).astype(float)
    x["tasa_fija_decimal"] = x.tasa_fija_pct / 100
    date_text = x.nemotecnico_del_instrumento.str.extract(r"US\$(\d{6})\d{6}$", expand=False)
    require(date_text.notna().all(), "Swaps: nemotécnicos con fecha de vencimiento YYMMDD")
    x["fecha_vencimiento"] = pd.to_datetime("20" + date_text, format="%Y%m%d", errors="raise")
    x["nocional_usd"] = pd.to_numeric(x.unidades, errors="raise")
    require(x.nocional_usd.ge(0).all(), "Swaps: nocionales no negativos en la fuente")
    # La fuente conserva 15 contratos que vencen el día de la cartera, con
    # unidades, precio e inversión en cero. Se preservan en la extracción original
    # y en un archivo de auditoría; no son posiciones vigentes para valorizar.
    inactive = x.nocional_usd.eq(0)
    require((x.loc[inactive, "fecha_vencimiento"] == x.loc[inactive, "fecha_cartera"]).all(),
            "Swaps sin nocional: vencen exactamente en la fecha de la cartera")
    excluded = x.loc[inactive].copy()
    excluded["motivo"] = "nocional_cero_y_vencimiento_en_fecha_de_cartera"
    save(excluded, "uno_E_swaps_registros_sin_nocional.csv")
    x = x.loc[~inactive].copy()
    require((x.fecha_vencimiento > x.fecha_cartera).all(), "Swaps vigentes: vencimientos posteriores a la cartera")
    require(x.nocional_usd.gt(0).all(), "Swaps: nocionales positivos")
    start_text = x.nemotecnico_del_instrumento.str.extract(r"US\$\d{6}(\d{6})$", expand=False)
    x["fecha_inicio_nemotecnico"] = pd.to_datetime("20" + start_text, format="%Y%m%d", errors="raise")
    require((x.fecha_inicio_nemotecnico <= x.fecha_cartera).all(), "Swaps: inicio del contrato anterior o igual a la cartera")
    x["base_tasa_fija"] = "ACT/360"
    x["anio_vencimiento"] = x.fecha_vencimiento.dt.year
    x["plazo_residual_anios_act365"] = (x.fecha_vencimiento - x.fecha_cartera).dt.days / 365
    # Invertir el orden garantiza que un empate se resuelva hacia el tramo mayor.
    tenor_list = list(reversed(TENORS_YEARS))
    distances = np.abs(x.plazo_residual_anios_act365.to_numpy()[:, None] - np.array([TENORS_YEARS[t] for t in tenor_list])[None, :])
    x["tramo_residual"] = np.array(tenor_list)[distances.argmin(axis=1)]
    x["origen"] = "observado"
    x["contraparte_reportada"] = x.nombre_del_emisor.str.strip()
    # Aún no se consolidan nombres de una misma institución a través del tiempo.
    x["compra_fija_usd"] = x.nocional_usd.where(receiver_fixed, 0.)
    x["venta_fija_usd"] = x.nocional_usd.where(payer_fixed, 0.)
    x["neto_compra_fija_usd"] = x.compra_fija_usd - x.venta_fija_usd
    fields = ["fecha_fin_mes", "fecha_cartera", "afp", "tipo_de_fondo", "tipo_de_instrumento",
              "nemotecnico_del_instrumento", "contraparte_reportada", "sentido_fija", "nocional_usd",
              "tasa_fija_pct", "tasa_fija_decimal", "base_tasa_fija", "fecha_inicio_nemotecnico", "fecha_vencimiento", "anio_vencimiento",
              "plazo_residual_anios_act365", "tramo_residual", "compra_fija_usd", "venta_fija_usd",
              "neto_compra_fija_usd", "tasa_pactada_del_fondo_swap", "tasa_pactada_de_la_contraparte_swap",
              "plazo_economico", "precio", "inversion", "archivo_origen", "fila_archivo", "origen"]
    save(x[fields], "uno_E_swaps_SOFR_observados.csv")
    calendar = pd.DataFrame(calendars).sort_values("fecha_cartera")
    calendar["fecha_fin_mes"] = calendar.fecha_cartera + pd.offsets.MonthEnd(0)
    require(not calendar.fecha_fin_mes.duplicated().any(), "Carteras: un cierre publicado por mes")
    count = x.groupby("fecha_fin_mes").size().rename("filas_SOFR")
    monthly = x.groupby("fecha_fin_mes")[["compra_fija_usd", "venta_fija_usd", "neto_compra_fija_usd"]].sum()
    coverage = pd.DataFrame({"fecha_fin_mes": pd.date_range("2024-01-31", END, freq="ME")})
    coverage = coverage.merge(calendar, on="fecha_fin_mes", how="left").merge(count, on="fecha_fin_mes", how="left").merge(monthly, on="fecha_fin_mes", how="left")
    observed = coverage.fecha_cartera.notna()
    for col in ["filas_SOFR", *monthly.columns]:
        coverage.loc[observed, col] = coverage.loc[observed, col].fillna(0)
    coverage["estado"] = np.where(observed, "observado", "cartera_no_publicada_pendiente_estimar_Q12")
    save(coverage, "cobertura_carteras_y_totales_observados.csv")
    by_maturity = x.groupby(["fecha_fin_mes", "fecha_cartera", "anio_vencimiento"], as_index=False)[["compra_fija_usd", "venta_fija_usd", "neto_compra_fija_usd"]].sum()
    by_maturity["origen"] = "observado"
    save(by_maturity, "uno_E_swaps_por_anio_vencimiento_observados.csv")
    return {"filas_SOFR_originales": len(x) + len(excluded), "registros_nocional_cero": len(excluded),
            "filas_swaps_observados_vigentes": len(x), "meses_cartera": len(calendar),
            "primera_cartera": str(calendar.fecha_cartera.min().date()),
            "ultima_cartera_base": str(calendar.fecha_cartera.max().date()),
            "meses_sin_posiciones_SOFR": coverage.loc[observed & coverage.filas_SOFR.eq(0), "fecha_fin_mes"].dt.strftime("%Y-%m").tolist(),
            "meses_pendientes_extrapolacion": coverage.loc[~observed, "fecha_fin_mes"].dt.strftime("%Y-%m").tolist()}


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    numeric = [0 if d.upper() == "K" else int(d) for d in DV]
    require(sum(numeric) % 7 == 6, "Dígitos K, K, 6: ID 6, AFP Uno")
    results = {"etapa": "1: obtención y preparación de datos", "afp": "Uno", "fondo": FUND,
               "digitos_verificadores": DV, "id": sum(numeric) % 7,
               "cmt": prepare_cmt(), "svenpy": prepare_fed(), "fondo_uf_dolar": prepare_fund(),
               "siid": prepare_siid(), "carteras": prepare_portfolios()}
    save(pd.DataFrame(CHECKS), "controles_integridad.csv")
    (PROCESSED / "resumen_disponibilidad.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"Controles de integridad aprobados: {len(CHECKS)}. Bases en data/processed/.")


if __name__ == "__main__":
    main()
