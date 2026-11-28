"""Ajuste Nelson-Siegel sobre tasas PAR y conversión a factores de descuento."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

MADURECES = np.array([1/12, .25, .5, 1, 2, 3, 5, 7, 10, 20, 30])


def diseno(m, tau):
    m = np.asarray(m, dtype=float)
    x = m / tau
    a = np.divide(-np.expm1(-x), x, out=np.ones_like(x), where=x != 0)
    return np.column_stack((np.ones_like(m), a, a - np.exp(-x)))


def ajustar(tasas):
    """120 regresiones de 11 observaciones; tau único, sin reparametrizarlo."""
    y = tasas.to_numpy(dtype=float).T
    def perfil(tau, detalle=False):
        X = diseno(MADURECES, tau)
        beta = np.linalg.lstsq(X, y, rcond=None)[0].T
        fitted = beta @ X.T
        resid = y.T - fitted
        scr = float(np.sum(resid**2))
        return (scr, beta, fitted, resid) if detalle else scr
    grid = np.unique(np.r_[np.geomspace(.01, 100, 2001), np.linspace(.05, 10, 1001), 1.])
    values = np.array([perfil(t) for t in grid])
    k = int(values.argmin())
    if k in (0, len(grid)-1):
        raise ValueError("El mínimo de tau está en una frontera: ampliar la grilla.")
    opt = minimize_scalar(perfil, bounds=(grid[k-1], grid[k+1]), method="bounded",
                          options={"xatol": 1e-11})
    scr, beta, fitted, resid = perfil(opt.x, True)
    return {"tau": float(opt.x), "scr_tau1": perfil(1.), "scr_opt": scr,
            "n": y.size, "beta": beta, "fitted": fitted, "resid": resid,
            "grilla": pd.DataFrame({"tau_anios": grid, "scr_pp_cuadrados": values}),
            "condicion_diseno": float(np.linalg.cond(diseno(MADURECES, opt.x))),
            "rmse_pb": float(np.sqrt(scr/y.size)*100)}


@dataclass
class Curva:
    """PAR en %; bootstrap semestral; interpolación lineal de log-descuentos.

    La convención del bootstrap es una aproximación de semestres de 0,5 años.
    El devengo de los swaps se calcula separadamente en ACT/360 con fechas reales.
    """
    beta: np.ndarray
    tau: float
    bump_pb: float = 0.

    def __post_init__(self):
        self.tgrid = np.arange(.5, 30.00001, .5)
        par = self.par(self.tgrid)
        ds = []
        for rate in par:
            d = (1 - rate*.5*sum(ds)) / (1+rate*.5)
            if d <= 0:
                raise ValueError("Bootstrap produjo un factor de descuento no positivo.")
            ds.append(d)
        self.dgrid = np.array(ds)
        self.logd = np.log(np.r_[1., self.dgrid])
        repriced = (1-self.dgrid) / (.5*np.cumsum(self.dgrid))
        self.error_reprecio_pb = float(np.max(np.abs(repriced-par))*1e4)

    def par(self, m):
        m = np.atleast_1d(m).astype(float)
        return (diseno(m, self.tau) @ self.beta)/100 + self.bump_pb/1e4

    def df(self, m):
        x = np.asarray(m, dtype=float)
        if (x < -1e-12).any() or (x > 30+1e-10).any():
            raise ValueError("Se solicitó descuento fuera de la ventana 0-30 años.")
        flat = np.atleast_1d(x)
        d = np.exp(np.interp(flat, np.r_[0., self.tgrid], self.logd))
        # Para la fracción inicial se aproxima un instrumento de un solo pago.
        short = flat <= .5
        d[short] = 1/(1+self.par(flat[short])*flat[short])
        return d if x.ndim else float(d[0])


class CurvasMensuales:
    def __init__(self, fechas_mes, fechas_efectivas, beta, tau):
        self.fechas = pd.DatetimeIndex(fechas_mes)
        self.efectivas = pd.DatetimeIndex(fechas_efectivas)
        self.beta = beta
        self.tau = tau
        self.cache = {}

    def mes(self, fecha, bump_pb=0.):
        period = pd.Timestamp(fecha).to_period("M")
        idx = self.fechas.to_period("M").get_loc(period)
        key = (int(idx), float(bump_pb))
        if key not in self.cache:
            self.cache[key] = Curva(self.beta[idx], self.tau, bump_pb)
        return self.cache[key]

    def previa(self, fecha):
        """Curva disponible más reciente: evita usar un cierre posterior al reset."""
        i = self.efectivas.searchsorted(pd.Timestamp(fecha), side="right")-1
        if i < 0:
            raise ValueError("No hay curva anterior al reset supuesto.")
        return self.mes(self.fechas[i])
