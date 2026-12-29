"""Bootstrap seguro del propietario/superadmin inicial de EvalúaCDR (solo uso local)."""

import argparse
import getpass
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import db


def crear_propietario(email, cedula, nombres, apellidos, password):
    if len(password) < 10:
        raise ValueError("La contraseña debe tener al menos 10 caracteres.")
    db.inicializar_db()
    conexion = db.conectar()
    try:
        existe_sa = conexion.execute(
            "SELECT 1 FROM platform_admins WHERE rol = 'superadmin' AND estado = 'activo' LIMIT 1"
        ).fetchone()
        if existe_sa:
            print("Ya existe un superadmin activo en esta base de datos. No se realizó ningún cambio.")
            return False

        with conexion:
            cur = conexion.execute(
                "INSERT INTO users (email, password_hash, estado) VALUES (?, ?, 'activo')",
                (email.strip().lower(), generate_password_hash(password)),
            )
            user_id = cur.lastrowid
            conexion.execute(
                "INSERT INTO user_profiles (user_id, cedula, nombres, apellidos) VALUES (?, ?, ?, ?)",
                (user_id, cedula.strip().upper(), nombres.strip(), apellidos.strip()),
            )
            cur_pa = conexion.execute(
                """
                INSERT INTO platform_admins (user_id, rol, estado, granted_by, observaciones)
                VALUES (?, 'superadmin', 'activo', NULL, 'Bootstrap local inicial del propietario.')
                """,
                (user_id,),
            )
            conexion.execute(
                """
                INSERT INTO platform_admin_events (
                    platform_admin_id, user_id, rol, accion, ejecutado_por, origen, observaciones
                )
                VALUES (?, ?, 'superadmin', 'otorgado', NULL, 'bootstrap_local', 'Titularidad inicial.')
                """,
                (cur_pa.lastrowid, user_id),
            )
        print(f"Propietario superadmin creado con éxito (user_id={user_id}).")
        return True
    finally:
        conexion.close()


def main():
    parser = argparse.ArgumentParser(description="Bootstrap local del propietario de EvalúaCDR")
    parser.add_argument("--email", required=True)
    parser.add_argument("--cedula", required=True)
    parser.add_argument("--nombres", required=True)
    parser.add_argument("--apellidos", required=True)
    parser.add_argument("--password", help="Opcional; si se omite, se solicita por consola.")
    args = parser.parse_args()
    pwd = args.password or getpass.getpass("Contraseña (mínimo 10 caracteres): ")
    crear_propietario(args.email, args.cedula, args.nombres, args.apellidos, pwd)


if __name__ == "__main__":
    main()
