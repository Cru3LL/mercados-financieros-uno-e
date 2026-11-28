"""Análisis de los incisos 1-21. Todas las entradas son archivos locales."""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
from scipy.optimize import minimize_scalar
from .curvas import ajustar, CurvasMensuales, diseno, MADURECES
from .valoracion import valor, pv01, descomponer_mes

COLORS = ["#247ba0", "#70c1b3", "#b2dbbf", "#f3cf73", "#ef8354", "#bd4f6c", "#5d4e8c", "#16324f"]
TENORS = ["3m", "6m", "9m", "12m", "18m", "2y", "5y", "10y"]
T = np.array([.25, .5, .75, 1, 1.5, 2, 5, 10])
CMT_REFERENCIAS = (
    ("3m", COLORS[0], "Corto plazo · 3 meses"),
    ("2y", COLORS[4], "Mediano plazo · 2 años"),
    ("10y", COLORS[7], "Largo plazo · 10 años"),
)


def formato(x, n=2):
    if pd.isna(x): return "--"
    return f"{x:,.{n}f}".replace(",", "@").replace(".", ",").replace("@", ".")


def tex_escape(s):
    s = str(s)
    for a,b in [("&", r"\&"),("%",r"\%"),("_",r"\_"),("#",r"\#")]: s=s.replace(a,b)
    return s


def etiquetas_cierre(ax, fechas):
    """Etiqueta cada dato con su propio mes de cierre, también el 31 de diciembre."""
    ax.set_xticks(fechas, fechas.strftime("%m/%y"))
    ax.set_xlabel("Mes de cierre")


class Salidas:
    def __init__(self, root):
        self.root = Path(root)
        self.tab = self.root/"resultados/tablas"
        self.fig = self.root/"resultados/figuras"
        self.diag = self.root/"resultados/diagnosticos"
        for d in (self.tab,self.fig,self.diag): d.mkdir(parents=True,exist_ok=True)
        self.checks=[]
        plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9,"axes.spines.top":False,
                             "axes.spines.right":False,"axes.grid":True,"grid.alpha":.18,
                             "axes.titleweight":"bold","savefig.facecolor":"white"})

    def check(self, ok, description):
        self.checks.append({"control":description,"aprobado":bool(ok)})
        if not ok: raise ValueError(description)

    def csv(self, df, name):
        df.to_csv(self.tab/f"{name}.csv",index=False,encoding="utf-8-sig",date_format="%Y-%m-%d")

    def tabla(self, df, name, decimals=2, long=False, caption="", label="", encabezados_tex=None, pie_total=False):
        self.csv(df,name)
        spec="l"+"r"*(len(df.columns)-1)
        lines=[]
        env="longtable" if long else "tabular"
        lines.append(r"\begin{"+env+"}{"+spec+"}")
        if long: lines.append(r"\caption{"+caption+r"}\label{"+label+r"}\\")
        encabezados = encabezados_tex or {}
        header=" & ".join(encabezados.get(c, tex_escape(c)) for c in df.columns)+r" \\"
        lines.extend([r"\toprule",header,r"\midrule"])
        if long: lines.extend([r"\endfirsthead",r"\toprule",header,r"\midrule",r"\endhead",r"\midrule\multicolumn{"+str(len(df.columns))+r"}{r}{Continúa en la página siguiente}\\\endfoot",r"\bottomrule\endlastfoot"])
        for _,row in df.iterrows():
            vals=[]
            for value in row:
                if isinstance(value,(int,float,np.integer,np.floating)): vals.append(formato(value,decimals))
                else: vals.append(tex_escape(value))
            lines.append(" & ".join(vals)+" \\\\")
        if pie_total:
            totales = [formato(df[c].sum(), decimals) for c in df.columns[1:]]
            lines.extend([r"\midrule", "Total & " + " & ".join(totales) + r" \\"])
        if not long: lines.append(r"\bottomrule")
        lines.append(r"\end{"+env+"}")
        (self.tab/f"{name}.tex").write_text("\n".join(lines)+"\n",encoding="utf-8")

    def figure(self, fig, name):
        fig.tight_layout()
        for ax in fig.axes:
            if not hasattr(ax,"_sin_formato"):
                digits=getattr(ax,"_decimales_eje",1)
                ax.yaxis.set_major_formatter(FuncFormatter(lambda x,pos,n=digits: formato(x,n)))
        fig.savefig(self.fig/f"{name}.png",dpi=300,bbox_inches="tight")
        fig.savefig(self.fig/f"{name}.pdf",bbox_inches="tight")
        plt.close(fig)


def preparar_posiciones(obs, curvas, out):
    obs=obs.copy()
    base_date=obs.fecha_fin_mes.max()
    base=obs.loc[obs.fecha_fin_mes.eq(base_date)].copy()
    # Duración equivalente calculada sobre el nocional; no divide por el valor del swap.
    base["pv01_base_usd"]=base.apply(lambda r:pv01(r,base_date,curvas),axis=1)
    base["duracion_equiv_base_anios"]=base.pv01_base_usd.abs()/(base.nocional_usd*1e-4)
    siid=pd.read_csv(out.root/"data/processed/siid_swaps_extranjeros.csv",parse_dates=["fecha_fin_mes"]).set_index("fecha_fin_mes")
    obs["fecha_inicio_base"]=obs.fecha_inicio_nemotecnico
    obs["fecha_vencimiento_base"]=obs.fecha_vencimiento
    obs["fecha_vencimiento_modelada"]=obs.fecha_vencimiento
    obs["desplazamiento_dias"]=0
    obs["factor_nocional_SIID"]=1.
    obs["origen"]="Observado"
    base=base.assign(fecha_inicio_base=base.fecha_inicio_nemotecnico,fecha_vencimiento_base=base.fecha_vencimiento)
    frames=[obs]
    factors=[]
    for month in pd.date_range(base_date+pd.offsets.MonthEnd(1),"2026-09-30",freq="ME"):
        x=base.copy()
        x["nocional_usd"]=x.nocional_usd.astype(float)
        delta=(month-base_date).days
        x["fecha_fin_mes"]=month
        x["desplazamiento_dias"]=delta
        # Cartera sintética de plazo constante: desplaza TODO el calendario el mismo
        # número de días. Conserva por separado las fechas realmente publicadas.
        x["fecha_vencimiento_modelada"]=x.fecha_vencimiento_base+pd.Timedelta(days=delta)
        x["origen"]="Estimado SIID"
        for side,aggregate in [("compra_fija","compra_fija_usd"),("venta_fija","venta_fija_usd")]:
            ratio=float(siid.loc[month,aggregate]/siid.loc[base_date,aggregate])
            mask=x.sentido_fija.eq(side)
            x.loc[mask,"nocional_usd"]*=ratio
            x.loc[mask,"factor_nocional_SIID"]=ratio
            factors.append({"Mes":month.strftime("%Y-%m"),"Sentido":side.replace("_"," ").capitalize(),"Factor SIID":ratio})
        x["plazo_residual_anios_act365"]=(x.fecha_vencimiento_modelada-month).dt.days/365
        frames.append(x)
    full=pd.concat(frames,ignore_index=True)
    full["anio_madurez"]=full.fecha_vencimiento_modelada.dt.year
    # Recalcular el tramo usando las madureces exactas modeladas; los empates van arriba.
    dist=np.abs(full.plazo_residual_anios_act365.to_numpy()[:,None]-T[::-1][None,:])
    full["tramo_residual"]=np.array(TENORS[::-1])[dist.argmin(axis=1)]
    full["compra_fija_usd"]=full.nocional_usd.where(full.sentido_fija.eq("compra_fija"),0.)
    full["venta_fija_usd"]=full.nocional_usd.where(full.sentido_fija.eq("venta_fija"),0.)
    full["neto_compra_fija_usd"]=full.compra_fija_usd-full.venta_fija_usd
    out.csv(full,"p12_posiciones_completas_detalle")
    out.csv(base,"p12_cartera_base_con_duraciones")
    out.tabla(pd.DataFrame(factors),"p12_factores_extrapolacion",decimals=6)
    for month in full.fecha_fin_mes.unique():
        if pd.Timestamp(month)<=base_date: continue
        x=full.loc[full.fecha_fin_mes.eq(month)]
        for side in ("compra_fija","venta_fija"):
            a=base.loc[base.sentido_fija.eq(side)].groupby("tramo_residual").nocional_usd.sum()
            b=x.loc[x.sentido_fija.eq(side)].groupby("tramo_residual").nocional_usd.sum()
            out.check(np.allclose(a/a.sum(),b/b.sum(),rtol=1e-12,atol=1e-12),f"Q12: ponderaciones por plazo constantes, {month}, {side}")
            aa=base.loc[base.sentido_fija.eq(side)]
            bb=x.loc[x.sentido_fija.eq(side)]
            for field in ["tasa_fija_decimal","duracion_equiv_base_anios"]:
                out.check(np.isclose(np.average(aa[field],weights=aa.nocional_usd),np.average(bb[field],weights=bb.nocional_usd),rtol=1e-12),f"Q12: perfil base de {field} preservado")
    return full,base,base_date,siid


def analizar(root):
    out=Salidas(root)
    data=out.root/"data/processed"
    cmt=pd.read_csv(data/"cmt_mensuales.csv",parse_dates=["fecha_fin_mes","fecha_observacion"])
    fit=ajustar(cmt.iloc[:,2:])
    curvas=CurvasMensuales(cmt.fecha_fin_mes,cmt.fecha_observacion,fit["beta"],fit["tau"])
    out.csv(fit["grilla"],"p05_grilla_tau")
    betas=pd.DataFrame(fit["beta"],columns=["beta0","beta1","beta2"])
    betas.insert(0,"fecha_observacion",cmt.fecha_observacion);betas.insert(0,"fecha_fin_mes",cmt.fecha_fin_mes)
    out.csv(betas,"p06_parametros_Nelson_Siegel")
    # Contraste a los mismos plazos observados, evitando comparar las CMT con límites teóricos.
    ajuste_3m_10a = fit["beta"] @ diseno([.25, 10], fit["tau"]).T
    diferencial_obs = cmt["10y"] - cmt["3m"]
    diferencial_ns = ajuste_3m_10a[:, 1] - ajuste_3m_10a[:, 0]
    validacion = betas.assign(
        diferencial_CMT_pp=diferencial_obs, diferencial_NS_pp=diferencial_ns
    )
    out.csv(validacion, "p06_validacion_pendiente_mensual")
    episodios = validacion.set_index("fecha_fin_mes").loc[
        ["2016-10-31", "2018-12-31", "2020-12-31", "2023-06-30", "2025-12-31", "2026-09-30"]
    ].copy()
    episodios.insert(0, "Cierre", episodios.index.strftime("%m/%Y"))
    episodios = episodios.drop(columns="fecha_observacion").rename(columns={
        "beta0": "Nivel", "beta1": "Pendiente", "beta2": "Curvatura",
        "diferencial_CMT_pp": "CMT (pp)", "diferencial_NS_pp": "Ajuste (pp)",
    })
    out.tabla(episodios, "p06_factores_y_pendiente", encabezados_tex={
        "Nivel": r"$\beta_0$", "Pendiente": r"$\beta_1$", "Curvatura": r"$\beta_2$",
        "CMT (pp)": r"\shortstack{10 años menos 3 meses\\CMT (pp)}",
        "Ajuste (pp)": r"\shortstack{10 años menos 3 meses\\Ajuste (pp)}",
    })
    pico = minimize_scalar(lambda m: -diseno([m], fit["tau"])[0, 2],
                           bounds=(1/12, 30), method="bounded").x
    carga_pico = diseno([pico], fit["tau"])[0, 2]
    cifras = {
        "AcuerdosSigno": (int((np.sign(diferencial_obs) == np.sign(diferencial_ns)).sum()), 0),
        "CorrelacionPendiente": (diferencial_obs.corr(pd.Series(diferencial_ns)), 3),
        "PicoCurvatura": (pico, 2),
        "CurvaDic": (episodios.loc["2025-12-31", "Curvatura"] * carga_pico, 2),
        "CurvaSep": (episodios.loc["2026-09-30", "Curvatura"] * carga_pico, 2),
    }
    observed=pd.read_csv(data/"cmt_mensuales_largo.csv")
    out.csv(observed,"p02_CMT_mensuales")
    out.csv(cmt, "p02_CMT_mensuales_tabla")
    comparison=pd.DataFrame({"Especificación":["Tau = 1 año","Tau óptimo"],"Tau (años)":[1.,fit['tau']],"SCR (pp al cuadrado)":[fit['scr_tau1'],fit['scr_opt']],"Observaciones":[str(fit['n'])]*2})
    out.tabla(comparison,"p04_p05_ajuste_NS",decimals=6)
    cmt_referencias = cmt[["fecha_fin_mes", "fecha_observacion", *(item[0] for item in CMT_REFERENCIAS)]]
    out.csv(cmt_referencias, "p03_series_grafico_CMT")
    fig, ax = plt.subplots(figsize=(7.2, 3.5))
    for column, color, label in CMT_REFERENCIAS:
        ax.plot(cmt_referencias.fecha_fin_mes, cmt_referencias[column], label=label, color=color, lw=1.5)
    ax.set(ylabel="Tasa par anual (%)", xlabel="Último dato de cada mes")
    ax.set_xlim(cmt.fecha_fin_mes.iloc[0], cmt.fecha_fin_mes.iloc[-1])
    ax.legend(ncol=3, fontsize=8, loc="upper left")
    out.figure(fig, "p03_tasas_CMT")
    fig,ax=plt.subplots(figsize=(7.2,3.2));g=fit['grilla'];ax.semilogx(g.tau_anios,g.scr_pp_cuadrados,color=COLORS[0]);ax.scatter([1,fit['tau']],[fit['scr_tau1'],fit['scr_opt']],color=[COLORS[4],COLORS[7]],zorder=3)
    ax.set(xlabel=r"Tau (años; escala logarítmica)",ylabel="SCR total (pp²)",title="Perfil global del ajuste Nelson-Siegel")
    ax.axvline(fit['tau'],color=COLORS[7],ls="--",lw=.8);out.figure(fig,"p05_perfil_tau")
    fig,axs=plt.subplots(3,1,figsize=(7.2,4.4),sharex=True)
    for j,ax in enumerate(axs):ax.plot(cmt.fecha_fin_mes,fit['beta'][:,j],color=COLORS[[7,0,4][j]]);ax.set_ylabel(f"β{j} (pp)");ax.axhline(0,color="gray",lw=.5)
    axs[0].set_title("Parámetros mensuales con tau único");out.figure(fig,"p06_betas")
    sven=pd.read_csv(data/"svenpy_cuatro_fechas.csv",parse_dates=["fecha_fin_mes","fecha_observacion"])
    fig,axs=plt.subplots(2,2,figsize=(8,6.2));sven_metrics=[]
    fine=np.linspace(1/12,30,400)
    for (_,row),ax in zip(sven.iterrows(),axs.flat):
        month=row.fecha_fin_mes;curve=curvas.mes(month);actual=row[[f"SVENPY{i:02d}" for i in range(1,31)]].to_numpy(dtype=float)
        ax.plot(fine,curve.par(fine)*100,label="NS del grupo",color=COLORS[0]);ax.plot(np.arange(1,31),actual,label="Fed SVENPY",color=COLORS[4],ls="--")
        orig=cmt.loc[cmt.fecha_fin_mes.eq(month)].iloc[0,2:].to_numpy(dtype=float);ax.scatter(MADURECES,orig,s=9,color=COLORS[7],label="CMT")
        ax.set(title=row.fecha_observacion.strftime("%d/%m/%Y"), xlabel="Madurez (años)", ylabel="Tasa par (%)")
        ax.legend(fontsize=7)
        differences = (curve.par(np.arange(1, 31)) * 100 - actual) * 100
        max_index = int(np.abs(differences).argmax())
        sven_metrics.append({
            "Fecha": row.fecha_observacion.strftime("%d/%m/%Y"),
            "RMSE (pb)": np.sqrt(np.mean(differences**2)),
            "Mayor brecha NS menos Fed (pb)": differences[max_index],
            "Plazo de la brecha": f"{max_index + 1} años",
        })
    out.figure(fig,"p07_comparacion_SVENPY");out.tabla(pd.DataFrame(sven_metrics),"p07_diferencias_SVENPY")
    fund=pd.read_csv(data/"uno_E_uf_dolar_mensual.csv",parse_dates=["fecha_fin_mes"]).set_index("fecha_fin_mes")
    fund["r_nominal"]=fund.valor_cuota_clp.pct_change();fund["variacion_uf"]=fund.uf_clp.pct_change();fund["r_real"]=(1+fund.r_nominal)/(1+fund.variacion_uf)-1
    fund["acum_nominal"]=fund.valor_cuota_clp/fund.valor_cuota_clp.iloc[0]-1
    fund["acum_real"]=(1+fund.acum_nominal)/(fund.uf_clp/fund.uf_clp.iloc[0])-1
    fund["cuotas_implicitas"] = fund.patrimonio_clp / fund.valor_cuota_clp
    out.csv(fund.reset_index(),"p08_fondo_rentabilidades")
    table = pd.DataFrame({
        "Mes": fund.index.strftime("%Y-%m"), "Cuota (CLP)": fund.valor_cuota_clp,
        "Patrimonio (MM CLP)": fund.patrimonio_clp / 1e6, "UF (CLP)": fund.uf_clp,
        "Nominal (%)": fund.r_nominal * 100, "Real (%)": fund.r_real * 100,
        "Nominal acumulada (%)": fund.acum_nominal * 100, "Real acumulada (%)": fund.acum_real * 100,
    })
    out.tabla(table, "p08_rentabilidades_mensuales", encabezados_tex={
        "Cuota (CLP)": r"\shortstack{Cuota\\(CLP)}",
        "Patrimonio (MM CLP)": r"\shortstack{Patrimonio\\(MM CLP)}",
        "UF (CLP)": r"\shortstack{UF\\(CLP)}",
        "Nominal (%)": r"\shortstack{Nominal\\mes (\%)}", "Real (%)": r"\shortstack{Real\\mes (\%)}",
        "Nominal acumulada (%)": r"\shortstack{Nominal\\acum. (\%)}",
        "Real acumulada (%)": r"\shortstack{Real\\acum. (\%)}",
    })
    niveles_fondo = fund[["uf_clp", "patrimonio_clp", "cuotas_implicitas"]]
    variacion_periodo = niveles_fondo.iloc[-1] / niveles_fondo.iloc[0] - 1
    cifras.update({
        "AlzaUF": (100 * variacion_periodo.uf_clp, 2),
        "CambioPatrimonio": (100 * variacion_periodo.patrimonio_clp, 2),
        "CambioCuotas": (100 * variacion_periodo.cuotas_implicitas, 2),
        "SaldoCienUF": (100 * (1 + fund.acum_real.iloc[-1]), 2),
        "BrechaSistema": (100 * fund.acum_real.iloc[-1] + 10.39, 2),
    })
    fig, ax = plt.subplots(figsize=(7.2, 3.05))
    ax.plot(fund.index, fund.patrimonio_clp / 1e9, marker="o", color=COLORS[7])
    ax.set_ylabel("Patrimonio (miles de millones de CLP)")
    etiquetas_cierre(ax, fund.index)
    out.figure(fig, "p08_patrimonio")
    fig, ax = plt.subplots(figsize=(7.2, 3.05))
    ax.plot(fund.index, fund.acum_nominal * 100, label="Nominal", color=COLORS[0], marker="o")
    ax.plot(fund.index, fund.acum_real * 100, label="Real (en UF)", color=COLORS[4], marker="o")
    ax.axhline(0, color="gray", lw=.6)
    ax.legend()
    ax.set_ylabel("Rentabilidad acumulada (%)")
    etiquetas_cierre(ax, fund.index)
    out.figure(fig, "p08_rentabilidad_acumulada")
    siidtot=pd.read_csv(data/"siid_totales_subyacente.csv",parse_dates=["fecha_fin_mes"])
    sistema = siidtot.set_index("fecha_fin_mes")
    fig, ax = plt.subplots(figsize=(7.2, 3.35))
    subyacentes = ["tipo_cambio_mm_usd", "inflacion_uf_clp_mm_usd", "tasa_interes_mm_usd"]
    ax.stackplot(sistema.index, *(sistema[c] / 1000 for c in subyacentes),
                 labels=["Tipo de cambio", "Inflación UF-CLP", "Tasa de interés"],
                 colors=["#c0d0db", "#e8ab71", "#39799a"])
    ax.plot(sistema.index, sistema.total_mm_usd / 1000, color="#172f49", lw=1.6, label="Total")
    ax.set(xlabel="Cierre mensual", ylabel="Miles de millones de USD", xlim=(sistema.index[0], sistema.index[-1]))
    ax.legend(ncol=2, fontsize=8, loc="upper left")
    out.figure(fig, "p09_derivados_subyacente")
    obs=pd.read_csv(data/"uno_E_swaps_SOFR_observados.csv",parse_dates=["fecha_fin_mes","fecha_cartera","fecha_inicio_nemotecnico","fecha_vencimiento"])
    full,base,base_date,siid=preparar_posiciones(obs,curvas,out)
    desglose_tasa = ["swap_camara_mm_usd", "swap_extranjera_mm_usd"]
    montos = sistema[["total_mm_usd", *subyacentes, *desglose_tasa]].div(1000).join(
        siid[["compra_fija_usd", "venta_fija_usd", "neto_compra_fija_usd"]].div(1e9)
    )
    montos.columns = ["Total", "Cambio", "UF-CLP", "Tasa de interés", "Cámara", "Tasa extranjera",
                      "Compra fija", "Venta fija", "Neto fijo"]
    montos["Diferencia de desglose"] = montos["Tasa de interés"] - montos[["Cámara", "Tasa extranjera"]].sum(axis=1)
    out.csv(montos.reset_index(), "p09_sistema_mensual_miles_de_millones_usd")
    cortes = montos.loc[["2023-10-31", "2024-12-31", "2025-09-30", "2025-12-31", "2026-03-31",
                         "2026-04-30", "2026-09-30"]].drop(columns=["Tasa de interés", "Diferencia de desglose"])
    cortes.insert(0, "Cierre", cortes.index.strftime("%m/%Y"))
    out.tabla(cortes, "p09_composicion_y_sentido", decimals=1, encabezados_tex={
        "Tasa extranjera": r"\shortstack{Tasa ext.\\bruto}", "Compra fija": r"\shortstack{Compra\\fija}",
        "Venta fija": r"\shortstack{Venta\\fija}", "Neto fijo": r"\shortstack{Neto\\fijo}",
    })
    inicio, abril, fin = montos.iloc[0], montos.loc["2026-04-30"], montos.iloc[-1]
    cifras.update({
        "DiferenciaSIID": (1000 * montos.loc["2025-09-30", "Diferencia de desglose"], 0),
        "PartExtInicio": (100 * inicio["Tasa extranjera"] / inicio.Total, 1),
        "PartExtAbril": (100 * abril["Tasa extranjera"] / abril.Total, 1),
        "PesoAumentoExt": (100 * (abril["Tasa extranjera"] - inicio["Tasa extranjera"]) / (abril.Total - inicio.Total), 1),
        "PesoCaidaExt": (100 * (fin["Tasa extranjera"] - abril["Tasa extranjera"]) / (fin.Total - abril.Total), 1),
        "NetoSobreBrutoAbril": (100 * abril["Neto fijo"] / abril["Tasa extranjera"], 1),
        "NetoSobreBrutoSept": (100 * fin["Neto fijo"] / fin["Tasa extranjera"], 1),
    })
    fig,ax=plt.subplots(figsize=(7.2,3.5))
    ax.plot(siid.index, (siid.compra_fija_usd + siid.venta_fija_usd)/1e9, label="Total bruto", color="#161f2c", lw=1.7)
    ax.plot(siid.index, siid.compra_fija_usd/1e9, label="Compra fija", color=COLORS[0])
    ax.plot(siid.index, siid.venta_fija_usd/1e9, label="Venta fija", color=COLORS[4])
    ax.plot(siid.index, siid.neto_compra_fija_usd/1e9, label="Neto comprador", color="#5d4e8c", ls="--")
    ax.axvline(pd.Timestamp("2026-04-09"), color="gray", ls=":", lw=.9)
    ax.axhline(0, color="gray", lw=.5)
    ax.legend(ncol=2)
    ax.set(ylabel="Miles de millones de USD", title="Sistema: swaps de tasas extranjeras vigentes")
    out.figure(fig, "p09_swaps_SIID")
    # P11 usa exclusivamente las posiciones y la cobertura de las carteras publicadas por la SP.
    claves = ["fecha_fin_mes", "anio_madurez"]
    nocionales = ["compra_fija_usd", "venta_fija_usd", "neto_compra_fija_usd"]
    cobertura = pd.read_csv(data / "cobertura_carteras_y_totales_observados.csv", parse_dates=["fecha_fin_mes"])
    publicados = cobertura.loc[cobertura.estado.eq("observado")].set_index("fecha_fin_mes").sort_index()
    posiciones_sp = obs.assign(anio_madurez=obs.fecha_vencimiento.dt.year)
    por_anio = posiciones_sp.pivot_table(index=claves, columns="sentido_fija", values="nocional_usd",
                                         aggfunc="sum", fill_value=0)
    por_anio = por_anio.rename(columns={"compra_fija": nocionales[0], "venta_fija": nocionales[1]}).reset_index()
    por_anio[nocionales[2]] = por_anio[nocionales[0]] - por_anio[nocionales[1]]
    sin_swaps = publicados.loc[publicados.filas_SOFR.eq(0), nocionales].reset_index().assign(anio_madurez=0)
    observadas = pd.concat([por_anio, sin_swaps], ignore_index=True).assign(origen="Observado")
    observadas = observadas[[*claves, "origen", *nocionales]].sort_values(claves)
    totales_sp = observadas.groupby("fecha_fin_mes")[nocionales].sum()
    out.check(totales_sp.index.equals(publicados.index) and np.array_equal(totales_sp.values, publicados[nocionales].values),
              "P11: cada cierre y cada nocional por sentido concilian con las carteras publicadas")
    out.csv(observadas, "p11_posiciones_observadas_por_anio")
    estimadas = full.loc[full.origen.eq("Estimado SIID")].groupby([*claves, "origen"], as_index=False)[nocionales].sum()
    byyear = pd.concat([observadas, estimadas], ignore_index=True).sort_values(claves)
    out.csv(byyear,"p12_posiciones_completas_por_anio")
    tab=byyear.copy();tab["Mes"]=tab.fecha_fin_mes.dt.strftime("%Y-%m");tab["Año"]=tab.anio_madurez.astype(str).replace("0","--");tab["Origen"]=tab.origen.map({"Observado":"O","Estimado SIID":"E"})
    tab=tab.rename(columns={"compra_fija_usd":"Compra fija (USD)","venta_fija_usd":"Venta fija (USD)","neto_compra_fija_usd":"Neto (USD)"})
    columns = ["Mes", "Año", "Compra fija (USD)", "Venta fija (USD)", "Neto (USD)", "Origen"]
    out.tabla(tab[columns], "p11_p12_tabla_completa", 0, True, "Posiciones mensuales por año de madurez", "tab:posiciones_completas")
    encabezados_posiciones = {
        "Año": r"\shortstack{Año de\\madurez}",
        "Compra fija (USD)": r"\shortstack{Nocional compra fija\\(USD)}",
        "Venta fija (USD)": r"\shortstack{Nocional venta fija\\(USD)}",
        "Neto (USD)": r"\shortstack{Neto compra fija\\(USD)}",
    }
    out.tabla(tab.loc[tab.origen.eq("Observado"), columns[:-1]], "p11_tabla_observada",
              0, True, "Posiciones observadas por mes y año de madurez, enero de 2024 a junio de 2026",
              "tab:observadas", encabezados_posiciones)
    extension = tab.loc[tab.origen.eq("Estimado SIID"), columns].assign(Origen="Estimado")
    out.tabla(extension, "p12_extension_estimada",
              0, True, "Extensión de la tabla mensual por año de madurez, julio a septiembre de 2026",
              "tab:extension", encabezados_posiciones)
    base_table = tab.loc[tab.fecha_fin_mes.eq(base_date), columns[1:-1]]
    out.tabla(base_table, "p11_cartera_base_por_anio", decimals=0,
              encabezados_tex=encabezados_posiciones, pie_total=True)
    hitos = totales_sp.loc[["2024-03-31", "2024-04-30", "2024-12-31", "2025-04-30",
                            "2025-12-31", "2026-04-30", "2026-05-31", base_date.strftime("%Y-%m-%d")]].div(1e6).copy()
    hitos["Bruto"] = hitos.compra_fija_usd + hitos.venta_fija_usd
    hitos.insert(0, "Cierre", hitos.index.strftime("%m/%Y"))
    hitos = hitos.rename(columns=dict(zip(nocionales, ["Compra fija", "Venta fija", "Neto compra fija"])))
    out.tabla(hitos, "p11_evolucion_observada")
    base_anios = observadas.loc[observadas.fecha_fin_mes.eq(base_date)].set_index("anio_madurez")
    total_base = base_anios[nocionales].sum()
    cifras.update({
        "FilasObservadas": (len(observadas), 0),
        "CierresObservados": (len(publicados), 0),
        "VentasAnioBase": (100 * base_anios.loc[base_date.year, "venta_fija_usd"] / total_base.venta_fija_usd, 2),
        "ComprasDosAnios": (100 * base_anios.loc[[2030, 2035], "compra_fija_usd"].sum() / total_base.compra_fija_usd, 2),
        "NetoBrutoBase": (100 * total_base.neto_compra_fija_usd / (total_base.compra_fija_usd + total_base.venta_fija_usd), 2),
    })
    monthly=full.groupby("fecha_fin_mes")[["compra_fija_usd","venta_fija_usd","neto_compra_fija_usd"]].sum().reindex(pd.date_range("2024-01-31","2026-09-30",freq="ME"),fill_value=0)
    out.csv(monthly.rename_axis("fecha_fin_mes").reset_index(),"p12_totales_mensuales")
    cambio = monthly.loc["2026-03-01":].copy() / 1e6
    cambio.insert(0, "Mes", cambio.index.strftime("%Y-%m"))
    cambio["Origen"] = np.where(cambio.index <= base_date, "Observado", "Estimado con SIID")
    cambio = cambio.rename(columns={
        "compra_fija_usd": "Compra fija",
        "venta_fija_usd": "Venta fija",
        "neto_compra_fija_usd": "Neto comprador",
    })
    out.tabla(cambio, "p16_posiciones_abril")
    hist=monthly.loc[:base_date].join(siid[["compra_fija_usd","venta_fija_usd"]],rsuffix="_SIID")
    hist["participacion_compra_pct"]=hist.compra_fija_usd/hist.compra_fija_usd_SIID*100;hist["participacion_venta_pct"]=hist.venta_fija_usd/hist.venta_fija_usd_SIID*100
    out.csv(hist.reset_index(names="fecha_fin_mes"),"p12_participaciones_historicas")
    fig,ax=plt.subplots(figsize=(7.2,3.2));ax.plot(hist.index,hist.participacion_compra_pct,label="Cuota en compra fija",color=COLORS[0]);ax.plot(hist.index,hist.participacion_venta_pct,label="Cuota en venta fija",color=COLORS[4]);ax.legend();ax.set(ylabel="Participación de Uno E (%)",title="Participaciones históricas en los agregados del SIID");ax._decimales_eje=2;out.figure(fig,"p12_participaciones")
    # Perfil por sentido, incluyendo promedios de tasa fija y duración base.
    profile=[]
    for (side,tramo),x in base.groupby(["sentido_fija","tramo_residual"]):
        profile.append({"Sentido":side.replace("_"," "),"Tramo":tramo,"Nocional (MM USD)":x.nocional_usd.sum()/1e6,"Peso (%)":x.nocional_usd.sum()/base.loc[base.sentido_fija.eq(side)].nocional_usd.sum()*100,"Tasa fija (%)":np.average(x.tasa_fija_pct,weights=x.nocional_usd),"Duración eq. (años)":np.average(x.duracion_equiv_base_anios,weights=x.nocional_usd)})
    out.tabla(pd.DataFrame(profile),"p12_perfil_cartera_base",3)
    comp=obs.groupby(["fecha_fin_mes","sentido_fija"]).apply(lambda x:np.average(x.plazo_residual_anios_act365,weights=x.nocional_usd),include_groups=False).unstack()
    historico_tramos = (
        obs.groupby(["fecha_fin_mes", "sentido_fija", "tramo_residual"], as_index=False)
        .nocional_usd.sum()
    )
    lado_mensual = historico_tramos.groupby(["fecha_fin_mes", "sentido_fija"]).nocional_usd.transform("sum")
    historico_tramos["peso_nocional_pct"] = 100 * historico_tramos.nocional_usd / lado_mensual
    out.csv(historico_tramos, "p12_composicion_historica_por_tramo")
    fig,ax=plt.subplots(figsize=(7.2,3.2))
    for side,color,label in [("compra_fija",COLORS[0],"Compra fija"),("venta_fija",COLORS[4],"Venta fija")]:ax.plot(comp.index,comp[side],label=label,color=color)
    ax.legend();ax.set(ylabel="Plazo residual medio (años)",title="Composición por plazo de las posiciones observadas");out.figure(fig,"p12_plazos_historicos")
    fig,ax=plt.subplots(figsize=(9,4.7));positive=np.zeros(len(monthly));negative=np.zeros(len(monthly))
    for tramo,color in zip(TENORS,COLORS):
        b=full.loc[full.tramo_residual.eq(tramo)].groupby("fecha_fin_mes")[["compra_fija_usd","venta_fija_usd"]].sum().reindex(monthly.index,fill_value=0)/1e9
        ax.bar(monthly.index,b.compra_fija_usd,bottom=positive,width=21,color=color);ax.bar(monthly.index,-b.venta_fija_usd,bottom=negative,width=21,color=color)
        positive+=b.compra_fija_usd.to_numpy();negative-=b.venta_fija_usd.to_numpy()
    out.check(np.allclose(positive,monthly.compra_fija_usd/1e9),"Q13: compra apilada coincide con tabla")
    out.check(np.allclose(-negative,monthly.venta_fija_usd/1e9),"Q13: venta apilada coincide con tabla")
    ax.plot(monthly.index,monthly.neto_compra_fija_usd/1e9,color="black",lw=1.7);ax.axhline(0,color="black",lw=.6)
    ax.axvspan(base_date+pd.Timedelta(days=15),pd.Timestamp("2026-10-15"),color="gray",alpha=.16)
    ax.axvline(pd.Timestamp("2026-04-09"),color="#9e273c",ls="--",lw=.9)
    ax.set(ylabel="Miles de millones de USD",title="Uno E: compra fija (+), venta fija (-) y neto por plazo residual")
    handles=[Patch(facecolor=c,label=t) for t,c in zip(TENORS,COLORS)]+[Line2D([0],[0],color="black",label="Neto"),Patch(facecolor="gray",alpha=.2,label="Estimado SIID")]
    ax.legend(handles=handles,ncol=5,loc="upper center",bbox_to_anchor=(.5,-.13),fontsize=8);out.figure(fig,"p13_posiciones_por_plazo")
    cp=base.pivot_table(index="contraparte_reportada",columns="sentido_fija",values="nocional_usd",aggfunc="sum",fill_value=0)
    cp["bruto"]=cp.sum(axis=1);cp=cp.sort_values("bruto",ascending=False);cp["participacion"]=cp.bruto/cp.bruto.sum()
    hhi=float((cp.participacion**2).sum());top5=float(cp.participacion.iloc[:5].sum())
    cp_show=pd.concat([cp.iloc[:5],pd.DataFrame([cp.iloc[5:].sum()],index=["Otras"])])
    cp_table=pd.DataFrame({"Contraparte":cp_show.index,"Compra (MM USD)":cp_show.compra_fija.to_numpy()/1e6,"Venta (MM USD)":cp_show.venta_fija.to_numpy()/1e6,"Bruto (MM USD)":cp_show.bruto.to_numpy()/1e6,"Participación (%)":cp_show.participacion.to_numpy()*100})
    out.tabla(cp_table,"p14_contrapartes");out.csv(cp.reset_index(),"p14_contrapartes_detalle")
    # Q17: diferencias centrales sobre un desplazamiento de la curva PAR de 1 pb.
    pv=base.copy();pv["PV01_usd_pb"]=pv.pv01_base_usd
    pv["valor_limpio_usd"]=pv.apply(lambda r:valor(r,base_date,curvas.mes(base_date),curvas),axis=1)
    pv["error_paso_medio"]=pv.apply(lambda r:pv01(r,base_date,curvas,paso_pb=.5),axis=1)-pv.PV01_usd_pb
    out.csv(pv,"p17_PV01_por_contrato")
    pvy=pv.groupby("anio_vencimiento").apply(lambda x:pd.Series({"Compra (USD/pb)":x.loc[x.sentido_fija.eq("compra_fija"),"PV01_usd_pb"].sum(),"Venta (USD/pb)":x.loc[x.sentido_fija.eq("venta_fija"),"PV01_usd_pb"].sum(),"Neto (USD/pb)":x.PV01_usd_pb.sum()}),include_groups=False).reset_index()
    pvy["Año"] = pvy.anio_vencimiento.astype(str)
    pv_columns = ["Compra (USD/pb)", "Venta (USD/pb)", "Neto (USD/pb)"]
    pvy_tabla = pvy[["Año", *pv_columns]]
    totals = {"Año": "Total", **pvy[pv_columns].sum().to_dict()}
    out.tabla(pd.concat([pvy_tabla, pd.DataFrame([totals])], ignore_index=True), "p17_PV01_por_anio", 2)
    fig,ax=plt.subplots(figsize=(7.2,3.5));xx=np.arange(len(pvy));ax.bar(xx-.18,pvy['Compra (USD/pb)']/1000,width=.36,label="Compra fija",color=COLORS[0]);ax.bar(xx+.18,pvy['Venta (USD/pb)']/1000,width=.36,label="Venta fija",color=COLORS[4]);ax.plot(xx,pvy['Neto (USD/pb)']/1000,color=COLORS[7],marker="o",label="Neto");ax.set_xticks(xx,pvy['Año']);ax.set(ylabel="Miles de USD por punto base",title="PV01 de la última cartera observada: junio de 2026");ax.legend();out.figure(fig,"p17_PV01")
    # Q19: se valoriza la cartera del mes anterior, sin operaciones intrames.
    mtm=[];detail=[];scenarios=[]
    for freq in (6,3,12):
        for end in pd.date_range("2024-02-29","2026-09-30",freq="ME"):
            begin=end-pd.offsets.MonthEnd(1);portfolio=full.loc[full.fecha_fin_mes.eq(begin)]
            vals=[descomponer_mes(row,begin,end,curvas,freq) for _,row in portfolio.iterrows()]
            array=np.array(vals) if vals else np.zeros((0,5));tot=array.sum(axis=0) if len(array) else np.zeros(5)
            row={"fecha_fin_mes":end,"fecha_posicion_inicial":begin,"origen_posicion_inicial":"Estimado SIID" if begin>base_date else "Observado","valor_inicial_usd":tot[0],"valor_final_usd":tot[1],"mtm_usd":tot[2],"componente_curva_usd":tot[3],"componente_envejecimiento_usd":tot[4],"frecuencia_meses":freq}
            scenarios.append(row)
            if freq==6:
                mtm.append(row)
                for (idx,r),v in zip(portfolio.iterrows(),vals):detail.append({"fecha_fin_mes":end,"fecha_posicion_inicial":begin,"origen":r.origen,"nemotecnico_origen":r.nemotecnico_del_instrumento,"sentido_fija":r.sentido_fija,"nocional_usd":r.nocional_usd,"valor_inicial_usd":v[0],"valor_final_usd":v[1],"mtm_usd":v[2]})
    mtm=pd.DataFrame(mtm).set_index("fecha_fin_mes");mtm["acumulado_usd"]=mtm.mtm_usd.cumsum()
    out.check(np.allclose(mtm.valor_final_usd-mtm.valor_inicial_usd,mtm.mtm_usd),"Q19: MTM = valor final - inicial")
    out.csv(mtm.reset_index(),"p19_MTM_mensual");out.csv(pd.DataFrame(detail),"p19_MTM_detalle_contratos");out.csv(pd.DataFrame(scenarios),"robustez_frecuencia_MTM")
    for name,col,title in [("p19_MTM_mensual","mtm_usd","Cambio mensual de valor de los swaps"),("p19_MTM_acumulado","acumulado_usd","Suma acumulada de cambios mensuales de valor")]:
        fig,ax=plt.subplots(figsize=(7.4,3.5))
        if col=='mtm_usd':ax.bar(mtm.index,mtm[col]/1e6,width=20,color=np.where(mtm[col]>=0,COLORS[0],COLORS[4]))
        else:ax.plot(mtm.index,mtm[col]/1e6,color=COLORS[7],lw=1.6)
        ax.axvspan(pd.Timestamp("2026-08-15"),pd.Timestamp("2026-10-15"),color="gray",alpha=.18)
        # Agosto y septiembre usan posiciones iniciales estimadas (julio y agosto).
        ax.axhline(0,color="black",lw=.6);ax.set(ylabel="Millones de USD",title=title);out.figure(fig,name)
    contribution=fund.iloc[1:].join(mtm[["mtm_usd","origen_posicion_inicial"]])
    contribution["patrimonio_inicial_clp"]=fund.patrimonio_clp.shift(1).reindex(contribution.index)
    contribution["mtm_clp"]=contribution.mtm_usd*contribution.usd_clp_sp
    contribution["r_swaps_nominal"]=contribution.mtm_clp/contribution.patrimonio_inicial_clp
    contribution["acum_swaps_nominal"]=(1+contribution.r_swaps_nominal).cumprod()-1
    out.csv(contribution.reset_index(),"p20_contribuciones_mensuales")
    ct=pd.DataFrame({"Mes":contribution.index.strftime("%Y-%m"),"MTM (MM USD)":contribution.mtm_usd.to_numpy()/1e6,"Dólar (CLP/USD)":contribution.usd_clp_sp.to_numpy(),"Pat. inicial (MM CLP)":contribution.patrimonio_inicial_clp.to_numpy()/1e6,"Aporte mensual (%)":contribution.r_swaps_nominal.to_numpy()*100,"Acumulado (%)":contribution.acum_swaps_nominal.to_numpy()*100})
    out.tabla(ct,"p20_contribuciones",3)
    fig, ax = plt.subplots(figsize=(7.2, 3.2))
    ax.plot(fund.index, fund.acum_nominal * 100, color=COLORS[0], marker="o", label="Fondo E (nominal)")
    ax.plot(fund.index, np.r_[0, contribution.acum_swaps_nominal * 100], color=COLORS[4],
            marker="o", label="Contribución nominal de los swaps")
    ax.axhline(0, color="gray", lw=.5)
    ax.legend()
    ax.set_ylabel("Acumulado desde diciembre de 2025 (%)")
    etiquetas_cierre(ax, fund.index)
    out.figure(fig, "p20_comparacion_contribucion")
    robust=[]
    for freq in (3,6,12):
        m=pd.DataFrame(scenarios);m=m.loc[m.frecuencia_meses.eq(freq)].set_index("fecha_fin_mes").loc[contribution.index]
        rr=m.mtm_usd*contribution.usd_clp_sp/contribution.patrimonio_inicial_clp
        robust.append({"Pagos supuestos":"Trimestrales" if freq==3 else ("Semestrales" if freq==6 else "Anuales"),"MTM 2026 (MM USD)":m.mtm_usd.sum()/1e6,"Aporte acumulado (%)":((1+rr).prod()-1)*100})
    out.tabla(pd.DataFrame(robust),"robustez_frecuencia",3)
    # Q21: ejemplo contable, no estimador causal de una cartera alternativa.
    B0=1000*fund.uf_clp.iloc[0]
    actual=B0*(1+contribution.r_nominal).cumprod()
    counter=B0*(1+contribution.r_nominal-contribution.r_swaps_nominal).cumprod()
    pension=pd.DataFrame({"fecha_fin_mes":contribution.index,"saldo_observado_CLP":actual,"saldo_escenario_contable_CLP":counter,"saldo_observado_UF":actual/contribution.uf_clp,"saldo_escenario_contable_UF":counter/contribution.uf_clp})
    pension["pension_mensual_observada_UF"]=pension.saldo_observado_UF/(12*15)
    pension["pension_mensual_escenario_UF"]=pension.saldo_escenario_contable_UF/(12*15)
    out.csv(pension,"p21_ejemplo_retiro_programado")
    # Auditoría económica: paso de PV01, repricing par y muestras completas.
    repricing=max(curvas.mes(m).error_reprecio_pb for m in cmt.fecha_fin_mes)
    out.check(repricing<1e-7,"Bootstrap: repricing de bonos par en la grilla semestral")
    out.check(len(mtm)==32,"Q19: 32 meses, febrero 2024-septiembre 2026")
    out.check(len(contribution)==9,"Q20: nueve contribuciones de 2026")
    out.check(pv.loc[pv.sentido_fija.eq("compra_fija"),"PV01_usd_pb"].gt(0).all(),"PV01: compra fija tiene exposición de duración positiva")
    out.check(pv.loc[pv.sentido_fija.eq("venta_fija"),"PV01_usd_pb"].lt(0).all(),"PV01: venta fija tiene exposición de duración negativa")
    out.csv(pd.DataFrame(out.checks),"controles_analisis")
    totalpv=float(pv.PV01_usd_pb.sum());basefund=fund.loc[base_date]
    pv_compra = float(pv.loc[pv.sentido_fija.eq("compra_fija"), "PV01_usd_pb"].sum())
    pv_venta = float(pv.loc[pv.sentido_fija.eq("venta_fija"), "PV01_usd_pb"].sum())
    share=hist.loc[hist.compra_fija_usd.gt(0)]
    summary={"tau":fit['tau'],"scr_tau1":fit['scr_tau1'],"scr_opt":fit['scr_opt'],"n":fit['n'],"rmse_pb":fit['rmse_pb'],"condicion_diseno":fit['condicion_diseno'],"repricing_max_pb":repricing,
      "fecha_base":str(base_date.date()),"base_compra_usd":float(base.nocional_usd.where(base.sentido_fija.eq('compra_fija'),0).sum()),"base_venta_usd":float(base.nocional_usd.where(base.sentido_fija.eq('venta_fija'),0).sum()),
      "ret_nominal":float(fund.acum_nominal.iloc[-1]),"ret_real":float(fund.acum_real.iloc[-1]),"aporte_swaps":float(contribution.acum_swaps_nominal.iloc[-1]),
      "mtm_2026_usd":float(contribution.mtm_usd.sum()),"mtm_total_usd":float(mtm.mtm_usd.sum()),"pv01_total_usd":totalpv,
      "pv01_compra_usd":pv_compra,"pv01_venta_usd":pv_venta,
      "duracion_incremental_fondo_anios":totalpv*basefund.usd_clp_sp/(basefund.patrimonio_clp*1e-4),"hhi":hhi,"top5":top5,"primera_contraparte_pct":float(cp.participacion.iloc[0]*100),
      "pv01_paso_medio_diferencia_usd":float(pv.error_paso_medio.abs().max()),
      "participacion_compra_min_pct":float(share.participacion_compra_pct.min()),"participacion_compra_max_pct":float(share.participacion_compra_pct.max()),
      "participacion_venta_min_pct":float(share.participacion_venta_pct.min()),"participacion_venta_max_pct":float(share.participacion_venta_pct.max()),
      "saldo_actual_UF_ejemplo":float(pension.saldo_observado_UF.iloc[-1]),"saldo_escenario_UF_ejemplo":float(pension.saldo_escenario_contable_UF.iloc[-1]),
      "diferencia_saldo_UF_ejemplo":float(pension.saldo_observado_UF.iloc[-1]-pension.saldo_escenario_contable_UF.iloc[-1]),
      "diferencia_pension_UF_ejemplo":float(pension.pension_mensual_observada_UF.iloc[-1]-pension.pension_mensual_escenario_UF.iloc[-1]),
      "sept_compra_usd":float(monthly.compra_fija_usd.iloc[-1]),"sept_venta_usd":float(monthly.venta_fija_usd.iloc[-1]),"sept_neto_usd":float(monthly.neto_compra_fija_usd.iloc[-1]),
      "peor_mes":str(contribution.mtm_usd.idxmin().date()),"peor_mtm_usd":float(contribution.mtm_usd.min()),
      "marzo_compra_usd":float(monthly.loc['2026-03-31','compra_fija_usd']),"abril_compra_usd":float(monthly.loc['2026-04-30','compra_fija_usd']),
      "promedio_plazo_compra_base":float(np.average(base.loc[base.sentido_fija.eq('compra_fija'),'plazo_residual_anios_act365'],weights=base.loc[base.sentido_fija.eq('compra_fija'),'nocional_usd'])),
      "promedio_plazo_venta_base":float(np.average(base.loc[base.sentido_fija.eq('venta_fija'),'plazo_residual_anios_act365'],weights=base.loc[base.sentido_fija.eq('venta_fija'),'nocional_usd'])),
      "referencias_grafico_CMT":[item[0] for item in CMT_REFERENCIAS],
      "svenpy_metricas":sven_metrics,"robustez_frecuencia":robust,"controles_aprobados":len(out.checks),
      "cifras_interpretacion":cifras}
    (out.diag/"resumen_resultados.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    return summary
