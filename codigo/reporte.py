"""Generación de LaTeX, compilación opcional y paquete portátil de Overleaf."""
from __future__ import annotations
import json
import shutil
import subprocess
import textwrap
import zipfile
from pathlib import Path
from .analisis import formato, tex_escape


def generar_autocontenido(root, fuente, destino):
    """Empaqueta las mismas figuras vectoriales en un .tex para LuaLaTeX."""
    recursos = [(root / "informe/recursos/logo_uc.png", "uno_e_logo_uc.png")]
    recursos += [
        (p, f"uno_e_fig_{p.name}")
        for p in sorted((root / "resultados/figuras").glob("*.pdf"))
    ]

    lineas = [
        "% Compilar con LuaLaTeX. Este archivo contiene el informe, las tablas y las figuras.",
        "% Los campos Autores, FechaInforme y EnlaceCodigo están antes de la portada.",
        "% Los recursos adjuntos se restauran automáticamente al compilar.",
    ]
    preambulo, resto = fuente.split("\n", 1)
    lineas.extend([preambulo, r"\usepackage{iftex}", r"\RequireLuaTeX"])
    lineas.append(r"""
\directlua{
  function guardaRecursoUnoE(nombre, hexa)
    local datos = hexa:gsub(string.char(37) .. "s+", "")
    local salida = assert(io.open(nombre, "wb"))
    assert(salida:write((datos:gsub("..", function(par)
      return string.char(tonumber(par, 16))
    end))))
    salida:close()
  end
}
""".strip())
    for archivo, nombre in recursos:
        datos = "\n".join(textwrap.wrap(archivo.read_bytes().hex(), width=128))
        lineas.append(r'\directlua{guardaRecursoUnoE("' + nombre + '", [[\n' + datos + '\n]])}')

    resto = resto.replace("informe/recursos/logo_uc.png", "uno_e_logo_uc.png")
    resto = resto.replace("resultados/figuras/#2.pdf", "uno_e_fig_#2.pdf")
    tablas = root / "resultados/tablas"
    for nombre in ("resultados_macros", "p11_tabla_observada", "p12_extension_estimada"):
        resto = resto.replace(
            r"\input{resultados/tablas/" + nombre + ".tex}",
            (tablas / f"{nombre}.tex").read_text(encoding="utf-8").rstrip(),
        )
    # Las tablas cortas se incorporan como comandos y conservan su identificador.
    definiciones = []
    for archivo in sorted(tablas.glob("*.tex")):
        nombre = archivo.stem
        if r"\tablares{" + nombre + "}" in resto:
            tabla = archivo.read_text(encoding="utf-8").strip()
            definiciones.append(
                r"\expandafter\def\csname tablaUnoE@" + nombre + r"\endcsname{%" + "\n" + tabla + "\n}"
            )
    resto = resto.replace(r"\newsavebox{\cajatabla}", "\n".join(definiciones) + "\n" + r"\newsavebox{\cajatabla}")
    resto = resto.replace(r"\input{resultados/tablas/#1.tex}", r"\csname tablaUnoE@#1\endcsname")
    destino.write_text("\n".join([*lineas, resto]), encoding="utf-8")


def generar(root, s, compilar=True):
    root=Path(root)
    config=json.loads((root/"informe/configuracion.json").read_text(encoding="utf-8"))
    macros={
      "TauOpt":(s['tau'],6),"SCRUno":(s['scr_tau1'],6),"SCROpt":(s['scr_opt'],6),"RMSE":(s['rmse_pb'],3),
      "MejoraSCR":((1-s['scr_opt']/s['scr_tau1'])*100,2),
      "RetNom":(s['ret_nominal']*100,2),"RetReal":(s['ret_real']*100,2),"AporteSwaps":(s['aporte_swaps']*100,2),
      "CompraBase":(s['base_compra_usd']/1e6,2),"VentaBase":(s['base_venta_usd']/1e6,2),"NetoBase":((s['base_compra_usd']-s['base_venta_usd'])/1e6,2),
      "BrutoBase":((s['base_compra_usd']+s['base_venta_usd'])/1e6,2),
      "PVTotal":(s['pv01_total_usd'],2),"DurFondo":(s['duracion_incremental_fondo_anios'],2),"PerdidaCienPb":(-s['pv01_total_usd']*100/1e6,2),
      "PVCompra":(s['pv01_compra_usd'],2),"PVVenta":(s['pv01_venta_usd'],2),
      "MTMAnual":(s['mtm_2026_usd']/1e6,2),"MTMTotal":(s['mtm_total_usd']/1e6,2),"PeorMTM":(s['peor_mtm_usd']/1e6,2),
      "HHI":(s['hhi'],4),"PrimeraContraparte":(s['primera_contraparte_pct'],2),"TopCinco":(s['top5']*100,2),
      "ShareCompraMin":(s['participacion_compra_min_pct'],3),"ShareCompraMax":(s['participacion_compra_max_pct'],3),
      "ShareVentaMin":(s['participacion_venta_min_pct'],3),"ShareVentaMax":(s['participacion_venta_max_pct'],3),
      "SaldoActual":(s['saldo_actual_UF_ejemplo'],2),"SaldoEscenario":(s['saldo_escenario_UF_ejemplo'],2),"DiferenciaSaldo":(s['diferencia_saldo_UF_ejemplo'],2),"DiferenciaPension":(s['diferencia_pension_UF_ejemplo'],3),
      "CompraSept":(s['sept_compra_usd']/1e6,2),"VentaSept":(s['sept_venta_usd']/1e6,2),"NetoSept":(s['sept_neto_usd']/1e6,2),
      "CompraMarzo":(s['marzo_compra_usd']/1e6,2),"CompraAbril":(s['abril_compra_usd']/1e6,2),
      "PlazoCompra":(s['promedio_plazo_compra_base'],3),"PlazoVenta":(s['promedio_plazo_venta_base'],3),
      "ErrorPV":(s['pv01_paso_medio_diferencia_usd'],4)}
    macros.update(s["cifras_interpretacion"])
    lines=[r"% Archivo numérico generado por Python; no editar a mano."]
    for name,(value,n) in macros.items():
        lines.append("\\newcommand{\\"+name+"}{"+formato(value,n)+"}")
    lines.append(r"\newcommand{\Autores}{"+r"\\[3pt]".join(tex_escape(a) for a in config['autores'])+"}")
    lines.append(r"\newcommand{\FechaInforme}{"+tex_escape(config['fecha_informe'])+"}")
    link=config.get('enlace_codigo_datos','').strip()
    if link:
        lines.append(r"\urldef{\EnlaceCodigo}\url{" + link + "}")
    else:
        lines.append(r"\newcommand{\EnlaceCodigo}{\textcolor{red!65!black}{[Completar URL de repositorio o carpeta compartida]}}")
    (root/"resultados/tablas/resultados_macros.tex").write_text("\n".join(lines)+"\n",encoding="utf-8")
    template=(root/"informe/plantilla.tex").read_text(encoding="utf-8")
    authorization=""
    if config.get("autorizacion_compartir_consentida_por_todos",False):
        authorization=r"\section*{Declaración voluntaria} Los integrantes de este grupo autorizamos que este informe sea compartido con la Gerencia de Estudios de la Asociación de AFP y/o con la Gerencia de Inversiones de alguna AFP."
    fuente = template.replace("@@AUTORIZACION@@", authorization)
    (root/"informe.tex").write_text(fuente, encoding="utf-8")
    # Se publica el mismo informe.tex como main.tex dentro del paquete de Overleaf.
    overleaf=root.parent/"Overleaf_Informe_Uno_E.zip"
    with zipfile.ZipFile(overleaf,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.write(root/"informe.tex","main.tex")
        z.write(root/"informe/recursos/logo_uc.png","informe/recursos/logo_uc.png")
        for folder in [root/"resultados/figuras",root/"resultados/tablas"]:
            for p in sorted(folder.glob('*')):
                if p.suffix in {'.pdf','.png','.tex'}:z.write(p,p.relative_to(root))
        z.writestr("LEEME_Overleaf.txt","Subir este ZIP como proyecto nuevo en Overleaf. Compilador: pdfLaTeX. Archivo principal: main.tex. Editar los nombres y el enlace del código en resultados/tablas/resultados_macros.tex. Para modificar texto, editar main.tex. Las imágenes están en resultados/figuras y las tablas en resultados/tablas.\n")
    generar_autocontenido(root, fuente, root.parent / "Informe_Uno_E_Autocontenido.tex")
    compiled=False
    if compilar and shutil.which("pdflatex"):
        command=["pdflatex","-interaction=nonstopmode","-halt-on-error","-file-line-error","-jobname=Informe_Uno_E","-output-directory=informe","informe.tex"]
        logs=[]
        for i in range(3):
            run=subprocess.run(command,cwd=root,capture_output=True,text=True,encoding="utf-8",errors="replace")
            logs.append(run.stdout+run.stderr)
            if run.returncode:
                (root/"resultados/diagnosticos/compilacion_latex.log").write_text("\n".join(logs),encoding="utf-8")
                raise RuntimeError("LaTeX no compiló. Revisar resultados/diagnosticos/compilacion_latex.log; el ZIP de Overleaf ya fue generado.")
        (root/"resultados/diagnosticos/compilacion_latex.log").write_text("\n".join(logs),encoding="utf-8")
        compiled=True
    return overleaf,compiled
