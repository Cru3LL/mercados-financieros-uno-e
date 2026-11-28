"""Empaqueta el proyecto con exclusión explícita de claves y temporales."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent


def include(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if not path.is_file():
        return False
    if path.name == "FRED_API_KEY.env" or path.suffix in {".env", ".pyc", ".aux", ".toc", ".out", ".fls", ".fdb_latexmk"}:
        return False
    if path.parent.name == "informe" and path.suffix == ".log":
        return False
    if any(p in {"__pycache__", ".ipynb_checkpoints", ".venv", ".git", "versiones_anteriores"}
           or p.startswith("fred_api_anterior_") for p in rel.parts):
        return False
    return True


def main() -> None:
    dest = ROOT.parent / "Proyecto_Completo_Uno_E.zip"
    paths = sorted(p for p in ROOT.rglob("*") if include(p))
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in paths:
            z.write(path, (Path("Mercados_Financieros_Uno_E") / path.relative_to(ROOT)).as_posix())
    with zipfile.ZipFile(dest) as z:
        if any(Path(n).name == "FRED_API_KEY.env" for n in z.namelist()):
            raise RuntimeError("El ZIP contiene una clave local y no puede entregarse.")
        bad = z.testzip()
        if bad:
            raise RuntimeError(f"Archivo corrupto en ZIP: {bad}")
    print(f"ZIP creado: {dest.name}; {dest.stat().st_size / 1024**2:.1f} MiB; {len(paths)} archivos.")


if __name__ == "__main__":
    main()
