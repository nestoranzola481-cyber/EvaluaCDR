"""CLI seguro para crear, verificar y restaurar respaldos de EvalúaCDR."""

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from backup_service import crear_respaldo, restaurar_respaldo, verificar_respaldo
import db


def main():
    parser = argparse.ArgumentParser(description="Respaldos y restauración de EvalúaCDR")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_crear = sub.add_parser("crear", help="Crea un respaldo coherente (SQLite + archivos + manifiesto)")
    p_crear.add_argument("--salida", default=str(db.DATA_DIR / "backups_sistema"))

    p_ver = sub.add_parser("verificar", help="Verifica integridad y SHA-256 de un respaldo .zip")
    p_ver.add_argument("archivo")

    p_rst = sub.add_parser("restaurar", help="Restaura un respaldo verificado creando copia preventiva")
    p_rst.add_argument("archivo")
    p_rst.add_argument("--confirmar-restauracion", action="store_true", required=True)

    args = parser.parse_args()
    docs_dir = db.DATA_DIR / "documentos"

    if args.comando == "crear":
        res = crear_respaldo(db.DB_PATH, docs_dir, args.salida)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.comando == "verificar":
        res = verificar_respaldo(args.archivo)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["valido"] else 1)
    elif args.comando == "restaurar":
        res = restaurar_respaldo(
            args.archivo,
            db.DB_PATH,
            docs_dir,
            seguridad_dir=db.DATA_DIR / "backups_sistema",
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
