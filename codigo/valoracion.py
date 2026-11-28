"""Valorización aproximada con fechas exactas y precios limpios de devengo.

El calendario contractual completo y los resets SOFR no están en las carteras.
Se supone calendario semestral desde el inicio, último cupón irregular si procede,
ACT/360 y pata SOFR capitalizada overnight bajo una única curva de proyección y
descuento. Por telescopio, su valor limpio es N*(1-D(T)).
No es una valorización de mercado con curva SOFR/OIS y convenciones completas.
"""
from functools import lru_cache
import numpy as np
import pandas as pd


@lru_cache(maxsize=30000)
def calendario(inicio, fin, meses=6):
    inicio, fin = pd.Timestamp(inicio), pd.Timestamp(fin)
    fechas = [inicio]
    k = 1
    while inicio + pd.DateOffset(months=meses*k) < fin:
        fechas.append(inicio + pd.DateOffset(months=meses*k))
        k += 1
    fechas.append(fin)
    return tuple(fechas)


def flujos(row, fecha, meses=6):
    shift = pd.Timedelta(days=int(row.get("desplazamiento_dias", 0)))
    start = row.get("fecha_inicio_base", row["fecha_inicio_nemotecnico"])
    end = row.get("fecha_vencimiento_base", row["fecha_vencimiento"])
    dates = pd.DatetimeIndex(calendario(str(pd.Timestamp(start).date()), str(pd.Timestamp(end).date()), meses)) + shift
    future = np.flatnonzero(dates > pd.Timestamp(fecha))
    if not len(future):
        return None
    j = int(future[0])
    if j == 0:
        raise ValueError("La posición aún no se ha iniciado en la fecha de valoración.")
    payments = dates[j:]
    prev = dates[j-1:-1]
    alpha = (payments-prev).days.to_numpy()/360
    times = (payments-pd.Timestamp(fecha)).days.to_numpy()/365
    elapsed = (pd.Timestamp(fecha)-dates[j-1]).days/360
    return dates[j-1], alpha, times, elapsed


def valor(row, fecha, curva, curvas, meses=6, limpio=True):
    data = flujos(row, fecha, meses)
    if data is None:
        return 0.
    reset, alpha, times, elapsed = data
    dfs = curva.df(times)
    K = float(row["tasa_fija_decimal"])
    fixed = K*np.dot(alpha, dfs)
    # Una pata overnight compuesta y descontada con la misma curva satisface
    # PV_flotante_limpio = N*(1-D(T)). El devengo acumulado de SOFR se cancela al
    # pasar del precio sucio al limpio; no se presume fijado un SOFR a 6 meses.
    floating = 1 - dfs[-1]
    net = fixed-floating
    if limpio:
        net -= K*elapsed
    else:
        raise ValueError("Solo se implementa precio limpio: faltan los devengos SOFR observados.")
    sign = 1. if row["sentido_fija"] == "compra_fija" else -1.
    return float(sign*row["nocional_usd"]*net)


def pv01(row, fecha, curvas, meses=6, paso_pb=1.):
    """PV01 positivo = ganancia ante caída de 1 pb; VPB regulatorio tiene signo opuesto."""
    up = valor(row, fecha, curvas.mes(fecha, paso_pb), curvas, meses)
    down = valor(row, fecha, curvas.mes(fecha, -paso_pb), curvas, meses)
    return (down-up)/(2*paso_pb)


def descomponer_mes(row, inicio, fin, curvas, meses=6):
    c0, c1 = curvas.mes(inicio), curvas.mes(fin)
    v0 = valor(row, inicio, c0, curvas, meses)
    v1 = valor(row, fin, c1, curvas, meses)
    constante = valor(row, fin, c0, curvas, meses)
    return v0, v1, v1-v0, v1-constante, constante-v0
