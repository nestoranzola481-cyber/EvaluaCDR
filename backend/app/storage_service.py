"""Capa desacoplada de almacenamiento de archivos para EvalúaCDR.

Soporta:
- local (por defecto): disco en EVALUACDR_DATA_DIR/recursos (o backups_sistema)
- supabase: Supabase Storage REST API (requiere SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_BUCKET)
- cloudinary: Cloudinary raw upload API (requiere CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET)

No requiere paquetes externos (usa únicamente urllib/hashlib de la biblioteca estándar).
"""

import hashlib
import json
import mimetypes
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import db


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def proveedor_activo() -> str:
    prov = os.environ.get("STORAGE_BACKEND", "local").strip().lower()
    if prov == "supabase" and _supabase_configurado():
        return "supabase"
    if prov == "cloudinary" and _cloudinary_configurado():
        return "cloudinary"
    return "local"


def _supabase_configurado() -> bool:
    return bool(
        os.environ.get("SUPABASE_URL", "").strip()
        and os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
        and os.environ.get("SUPABASE_BUCKET", "").strip()
    )


def _cloudinary_configurado() -> bool:
    return bool(
        os.environ.get("CLOUDINARY_CLOUD_NAME", "").strip()
        and os.environ.get("CLOUDINARY_API_KEY", "").strip()
        and os.environ.get("CLOUDINARY_API_SECRET", "").strip()
    )


def _turso_configurado() -> bool:
    return bool(
        os.environ.get("TURSO_DATABASE_URL", "").strip()
        and os.environ.get("TURSO_AUTH_TOKEN", "").strip()
    )


def _es_disco_efimero() -> bool:
    if os.environ.get("EVALUACDR_PERSISTENT_STORAGE", "").strip() == "1":
        return False
    # En contenedores sin volumen explícito (como Blitz/Render free tier), el HOME suele ser /root o /app
    data_str = str(Path(db.DATA_DIR).resolve())
    return (
        os.environ.get("EVALUACDR_DATA_DIR", "").startswith("/tmp")
        or data_str.startswith("/app/")
        or data_str.startswith("/root/")
        or bool(os.environ.get("BLITZ_APP_ID"))
        or bool(os.environ.get("RENDER"))
    )


def estado_persistencia() -> dict:
    """Devuelve diagnóstico seguro de persistencia (sin exponer claves ni tokens)."""
    prov = proveedor_activo()
    turso_ok = _turso_configurado()
    supa_ok = _supabase_configurado()
    cloud_ok = _cloudinary_configurado()
    efimero = _es_disco_efimero()
    return {
        "base_datos": {
            "motor_activo": "sqlite_local",
            "data_dir": str(db.DATA_DIR),
            "turso_configurado": turso_ok,
            "postgres_url_configurada": bool(os.environ.get("DATABASE_URL", "").strip()),
            "disco_potencialmente_efimero": efimero,
            "aviso": (
                "Advertencia: en planes gratuitos de nube el disco del contenedor puede reiniciarse al reconstruir. "
                "Conecta Turso o Supabase antes de cargar datos reales."
                if efimero
                else "Almacenamiento local persistente detectado."
            ),
        },
        "archivos": {
            "proveedor_solicitado": os.environ.get("STORAGE_BACKEND", "local").strip().lower(),
            "proveedor_activo": prov,
            "supabase_storage_listo": supa_ok,
            "cloudinary_listo": cloud_ok,
        },
    }


def _carpeta_local(subcarpeta: str) -> Path:
    limpia = Path(subcarpeta).name or "recursos"
    ruta = Path(db.DATA_DIR) / limpia
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def guardar_bytes(subcarpeta: str, nombre_clave: str, data: bytes, content_type: str = "application/octet-stream") -> dict:
    """Almacena bytes en el proveedor activo y devuelve metadatos de recuperación."""
    digest = sha256_bytes(data)
    prov = proveedor_activo()
    clave_segura = Path(nombre_clave).name

    if prov == "supabase":
        base = os.environ["SUPABASE_URL"].rstrip("/")
        bucket = os.environ["SUPABASE_BUCKET"].strip()
        key = os.environ["SUPABASE_SERVICE_KEY"].strip()
        object_path = f"{Path(subcarpeta).name}/{clave_segura}"
        url = f"{base}/storage/v1/object/{urllib.parse.quote(bucket)}/{urllib.parse.quote(object_path)}"
        req = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {key}",
                "apikey": key,
                "Content-Type": content_type,
                "x-upsert": "true",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status not in (200, 201):
                raise RuntimeError(f"Supabase Storage devolvió HTTP {resp.status}.")
        return {
            "storage_provider": "supabase",
            "storage_key": object_path,
            "sha256": digest,
            "tamano_bytes": len(data),
        }

    if prov == "cloudinary":
        cloud = os.environ["CLOUDINARY_CLOUD_NAME"].strip()
        api_key = os.environ["CLOUDINARY_API_KEY"].strip()
        api_secret = os.environ["CLOUDINARY_API_SECRET"].strip()
        folder = f"evaluacdr/{Path(subcarpeta).name}"
        public_id = Path(clave_segura).stem
        ts = str(int(time.time()))
        params_sig = f"folder={folder}&public_id={public_id}&timestamp={ts}{api_secret}"
        signature = hashlib.sha1(params_sig.encode("utf-8")).hexdigest()

        boundary = f"----EvaluaCDRBoundary{int(time.time() * 1000)}"
        partes = []

        def _campo(nombre, valor):
            partes.append(f"--{boundary}\r\n".encode("utf-8"))
            partes.append(f'Content-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n'.encode("utf-8"))

        _campo("api_key", api_key)
        _campo("timestamp", ts)
        _campo("folder", folder)
        _campo("public_id", public_id)
        _campo("signature", signature)
        partes.append(f"--{boundary}\r\n".encode("utf-8"))
        partes.append(
            f'Content-Disposition: form-data; name="file"; filename="{clave_segura}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n".encode("utf-8")
        )
        partes.append(data)
        partes.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(partes)

        url = f"https://api.cloudinary.com/v1_1/{urllib.parse.quote(cloud)}/raw/upload"
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        secure_url = payload.get("secure_url")
        if not secure_url:
            raise RuntimeError("Cloudinary no devolvió secure_url.")
        return {
            "storage_provider": "cloudinary",
            "storage_key": secure_url,
            "sha256": digest,
            "tamano_bytes": len(data),
        }

    # Proveedor local por defecto
    carpeta = _carpeta_local(subcarpeta)
    destino = (carpeta / clave_segura).resolve()
    if destino.parent != carpeta.resolve():
        raise ValueError("Ruta de archivo inválida.")
    destino.write_bytes(data)
    return {
        "storage_provider": "local",
        "storage_key": clave_segura,
        "sha256": digest,
        "tamano_bytes": len(data),
    }


def leer_bytes(subcarpeta: str, storage_provider: str, storage_key: str) -> bytes:
    """Lee bytes desde el proveedor donde fue guardado originalmente el recurso."""
    if storage_provider == "supabase":
        base = os.environ["SUPABASE_URL"].rstrip("/")
        bucket = os.environ["SUPABASE_BUCKET"].strip()
        key = os.environ["SUPABASE_SERVICE_KEY"].strip()
        url = f"{base}/storage/v1/object/authenticated/{urllib.parse.quote(bucket)}/{urllib.parse.quote(storage_key)}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "apikey": key})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()

    if storage_provider == "cloudinary":
        if not storage_key.startswith("https://"):
            raise ValueError("URL de Cloudinary inválida.")
        req = urllib.request.Request(storage_key)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()

    # Local
    clave_segura = Path(storage_key).name
    carpeta = _carpeta_local(subcarpeta).resolve()
    ruta = (carpeta / clave_segura).resolve(strict=True)
    if ruta.parent != carpeta or not ruta.is_file():
        raise FileNotFoundError("Archivo no encontrado.")
    return ruta.read_bytes()


def eliminar_bytes(subcarpeta: str, storage_provider: str, storage_key: str) -> bool:
    """Elimina el archivo físico local si existe (no lanza error si ya no está)."""
    if not storage_key or storage_provider != "local":
        return False
    try:
        clave_segura = Path(storage_key).name
        carpeta = _carpeta_local(subcarpeta).resolve()
        ruta = (carpeta / clave_segura).resolve(strict=False)
        if ruta.parent == carpeta and ruta.is_file():
            ruta.unlink()
            return True
    except OSError:
        return False
    return False


def adivinar_mime(nombre_archivo: str) -> str:
    return mimetypes.guess_type(nombre_archivo)[0] or "application/octet-stream"
