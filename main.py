"""Reproduce datos, resultados e informe desde archivos locales.

Uso: python main.py
No requiere internet ni clave FRED: se conservan las descargas originales.
"""
from __future__ import annotations
import argparse
import contextlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solo-datos", action="store_true", help="Solo regenerar las bases procesadas.")
    parser.add_argument("--sin-pdf", action="store_true", help="Generar LaTeX y Overleaf sin compilar PDF local.")
    parser.add_argument("--usar-datos-procesados", action="store_true", help="Usar las bases ya procesadas.")
    args = parser.parse_args()
    results = ROOT / "resultados"
    (results / "diagnosticos").mkdir(parents=True, exist_ok=True)
    log_path = results / "ejecucion.log"
    with log_path.open("w", encoding="utf-8") as log:
        log.write(f"Inicio UTC: {datetime.now(timezone.utc).isoformat()}\n")
        log.write(f"Python: {sys.version}\nSistema: {platform.platform()}\n")
        if not args.usar_datos_procesados:
            print("1/3 Preparando y verificando las bases locales...", flush=True)
            import preparar_datos
            preparar_datos.CHECKS.clear()
            with contextlib.redirect_stdout(log):
                preparar_datos.main()
        if args.solo_datos:
            print(f"Bases listas. Registro: {log_path}")
            return
        print("2/3 Estimando curvas, reconstruyendo posiciones y valorizando swaps...", flush=True)
        from codigo.analisis import analizar
        summary = analizar(ROOT)
        log.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        print("3/3 Generando informe LaTeX y paquete de Overleaf...", flush=True)
        from codigo.reporte import generar
        overleaf, compiled = generar(ROOT, summary, compilar=not args.sin_pdf)
        manifest = []
        for folder in ("figuras", "tablas", "diagnosticos"):
            for path in sorted((results / folder).glob("*")):
                if path.is_file():
                    manifest.append({"archivo":path.relative_to(ROOT).as_posix(), "bytes":path.stat().st_size})
        (results / "indice_archivos.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
        log.write(f"Overleaf: {overleaf.name}\nPDF compilado localmente: {compiled}\n")
        log.write(f"Fin UTC: {datetime.now(timezone.utc).isoformat()}\n")
    print(f"Listo: {results}")
    print(f"Overleaf (pdfLaTeX): {overleaf}")
    print(f"Archivo individual (LuaLaTeX): {ROOT.parent / 'Informe_Uno_E_Autocontenido.tex'}")
    print("PDF: " + (str(ROOT / "informe/Informe_Uno_E.pdf") if compiled else "subir el ZIP de Overleaf para compilar; no se requiere LaTeX local."))
    print("Antes de entregar: completar la URL del código en informe/configuracion.json y volver a ejecutar.")


if __name__ == "__main__":
    main()
