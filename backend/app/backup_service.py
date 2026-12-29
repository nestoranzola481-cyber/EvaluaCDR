"""Respaldo y verificación coherente de EvalúaCDR (SQLite + archivos + manifiesto SHA-256).

Usa sqlite3.Connection.backup() para garantizar copias consistentes incluso con
la base activa en modo WAL, sin necesidad de reiniciar ni bloquear la aplicación.
"""

import hashlib
import json
import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


def sha256_archivo(ruta):
    digest = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            digest.update(bloque)
    return digest.hexdigest()


def crear_respaldo(db_path, docs_dir, output_dir, app_version="1.0.0", schema_version="2.0"):
    """Crea un archivo .zip con snapshot SQLite, documentos privados y manifest.json."""
    db_path = Path(db_path)
    docs_dir = Path(docs_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not db_path.is_file():
        raise FileNotFoundError(f"No se encontró la base de datos: {db_path}")

    sello = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    zip_path = output_dir / f"evaluacdr_backup_{sello}.zip"

    archivos_manifiesto = []

    with tempfile.TemporaryDirectory(prefix="evaluacdr_bkp_") as tmp:
        tmp_db = Path(tmp) / "evaluacdr.db"

        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(tmp_db))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            # Base de datos
            zf.write(tmp_db, arcname="database/evaluacdr.db")
            archivos_manifiesto.append({
                "ruta": "database/evaluacdr.db",
                "tamano_bytes": tmp_db.stat().st_size,
                "sha256": sha256_archivo(tmp_db),
            })

            # Documentos privados (docentes, institucionales, estudiantiles)
            if docs_dir.is_dir():
                for ruta in sorted(docs_dir.rglob("*")):
                    if ruta.is_file():
                        rel = ruta.relative_to(docs_dir).as_posix()
                        arc = f"documentos/{rel}"
                        zf.write(ruta, arcname=arc)
                        archivos_manifiesto.append({
                            "ruta": arc,
                            "tamano_bytes": ruta.stat().st_size,
                            "sha256": sha256_archivo(ruta),
                        })

            manifest = {
                "aplicacion": "EvalúaCDR",
                "app_version": app_version,
                "schema_version": schema_version,
                "creado_en_utc": sello,
                "total_archivos": len(archivos_manifiesto),
                "archivos": archivos_manifiesto,
            }
            zf.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )

    return {
        "archivo": zip_path.name,
        "ruta": str(zip_path),
        "tamano_bytes": zip_path.stat().st_size,
        "sha256": sha256_archivo(zip_path),
        "total_archivos": len(archivos_manifiesto),
        "creado_en_utc": sello,
    }


def verificar_respaldo(zip_path):
    """Comprueba integridad del .zip y hashes SHA-256 de cada archivo declarado."""
    zip_path = Path(zip_path)
    if not zip_path.is_file():
        return {"valido": False, "errores": ["El archivo de respaldo no existe."]}

    errores = []
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            nombres = set(zf.namelist())
            if "manifest.json" not in nombres:
                return {"valido": False, "errores": ["Falta manifest.json en el respaldo."]}

            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            if "archivos" not in manifest or not isinstance(manifest["archivos"], list):
                return {"valido": False, "errores": ["El manifiesto no contiene lista de archivos."]}

            for entrada in manifest["archivos"]:
                ruta = entrada.get("ruta", "")
                if ruta.startswith("/") or ".." in Path(ruta).parts:
                    errores.append(f"Ruta insegura en manifiesto: {ruta}")
                    continue
                if ruta not in nombres:
                    errores.append(f"Falta archivo declarado: {ruta}")
                    continue
                data = zf.read(ruta)
                digest = hashlib.sha256(data).hexdigest()
                if digest != entrada.get("sha256"):
                    errores.append(f"Hash SHA-256 alterado en: {ruta}")
                if len(data) != entrada.get("tamano_bytes"):
                    errores.append(f"Tamaño no coincide en: {ruta}")

            return {
                "valido": len(errores) == 0,
                "errores": errores,
                "manifest": manifest,
            }
    except (zipfile.BadZipFile, json.JSONDecodeError, OSError) as exc:
        return {"valido": False, "errores": [f"No se pudo leer el respaldo: {exc}"]}


def restaurar_respaldo(zip_path, destino_db, destino_docs, seguridad_dir=None):
    """Restaura un respaldo verificado creando antes una copia de seguridad preventiva."""
    verificacion = verificar_respaldo(zip_path)
    if not verificacion["valido"]:
        raise ValueError(
            "Respaldo inválido; restauración cancelada: "
            + "; ".join(verificacion["errores"])
        )

    destino_db = Path(destino_db)
    destino_docs = Path(destino_docs)

    copia_previa = None
    if destino_db.is_file() and seguridad_dir is not None:
        copia_previa = crear_respaldo(destino_db, destino_docs, seguridad_dir)

    destino_db.parent.mkdir(parents=True, exist_ok=True)
    destino_docs.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        with tempfile.TemporaryDirectory(prefix="evaluacdr_rst_") as tmp:
            tmp_path = Path(tmp)
            zf.extract("database/evaluacdr.db", path=tmp_path)
            nueva_db = tmp_path / "database" / "evaluacdr.db"

            # Validar que SQLite esté sano antes de reemplazar.
            conn = sqlite3.connect(str(nueva_db))
            try:
                ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
                if ok != "ok":
                    raise ValueError(f"La base de datos del respaldo no superó integrity_check: {ok}")
            finally:
                conn.close()

            os.replace(nueva_db, destino_db)

            for miembro in zf.namelist():
                if not miembro.startswith("documentos/") or miembro.endswith("/"):
                    continue
                rel = Path(miembro).relative_to("documentos")
                if ".." in rel.parts or rel.is_absolute():
                    continue
                objetivo = (destino_docs / rel).resolve()
                if destino_docs.resolve() not in objetivo.parents:
                    continue
                objetivo.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(miembro) as src_f, open(objetivo, "wb") as dst_f:
                    dst_f.write(src_f.read())

    return {
        "restaurado": True,
        "copia_previa": copia_previa,
        "total_archivos": verificacion["manifest"].get("total_archivos", 0),
    }
