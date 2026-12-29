#!/usr/bin/env python3
"""purgar.py — limpieza del histórico de sesiones de proyectos que ya no existen.

Rutina segura (en este orden, sin saltos):
  1. SECO por defecto: lista lo que se borraría y sale. --apply ejecuta.
  2. Backup íntegro con la backup API de SQLite (consistente con WAL) ANTES de tocar nada.
     --apply crea un backup nuevo SIEMPRE; --reuse-backup reutiliza el del día si existe.
  3. Índice exportado: JSON con id/directorio/título/fechas de cada sesión eliminada.
  4. Re-chequeo justo antes de la transacción: los directorios que hayan vuelto a existir
     en disco (restaurados entre el listado y --apply) se descartan y se imprimen.
  5. DELETE en una sola transacción sobre session/session_v2 y todas las tablas con
     columna session_id (las FK en cascada arrastran message/part y compañía; se verifica).
  6. Verificación post-borrado: 0 huérfanos en las 4 tablas de mensajes/partes.
  7. --vacuum (solo si el usuario lo pidió explícitamente): VACUUM + wal_checkpoint(TRUNCATE).

No modifica el contenido de los directorios de proyectos ni usa rm. --apply modifica
destructivamente la base de datos de OpenCode (solo filas), siempre con backup previo.
"""
import argparse
import glob
import json
import os
import sqlite3
import sys
import time

DEFAULT_DB = os.path.expanduser("~/.local/share/opencode/opencode.db")
DEFAULT_BK = os.path.expanduser("~/.local/share/opencode/backup")

CHILD_TABLES = ("message", "part", "session_message", "session_part")


def dead_rows(conn):
    rows = []
    for t in ("session", "session_v2"):
        rows += conn.execute(
            f"SELECT id, directory, title, time_created, time_updated FROM {t}"
        ).fetchall()
    return [r for r in rows if r[1] and not os.path.isdir(r[1])]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--backup-dir", default=DEFAULT_BK)
    ap.add_argument("--apply", action="store_true", help="ejecuta backup+borrado (seco por defecto)")
    ap.add_argument("--reuse-backup", action="store_true",
                    help="reutiliza el backup del día si existe (por defecto: backup nuevo siempre)")
    ap.add_argument("--vacuum", action="store_true", help="VACUUM + checkpoint al final (solo si el usuario lo pidió)")
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    dead = dead_rows(conn)
    ids = sorted(set(r[0] for r in dead))
    by_dir = {}
    for r in dead:
        by_dir[r[1]] = by_dir.get(r[1], 0) + 1
    if not dead:
        print("sin sesiones de proyectos inexistentes")
        return
    for d, n in sorted(by_dir.items(), key=lambda kv: -kv[1]):
        print(f"{n:>4}  {d}")
    print(f"TOTAL: {len(ids)} sesiones")
    if not args.apply:
        conn.close()
        sys.exit("modo seco: pasar --apply para ejecutar backup+borrado")

    stamp = time.strftime("%Y%m%d")
    os.makedirs(args.backup_dir, exist_ok=True)
    existing = sorted(glob.glob(os.path.join(args.backup_dir, f"opencode-{stamp}-*.db")))
    if existing and args.reuse_backup:
        bk = existing[-1]
    else:
        bk = os.path.join(args.backup_dir, f"opencode-{stamp}-{int(time.time())}.db")
        dst = sqlite3.connect(bk)
        conn.backup(dst)
        dst.close()
    print(f"backup: {bk} ({os.path.getsize(bk)/2**30:.2f} GiB)")

    idx_path = os.path.join(args.backup_dir, f"indice-sesiones-eliminadas-{stamp}.json")
    payload = {"exported": stamp, "sessions": sorted(
        ({"id": r[0], "directory": r[1], "title": r[2], "created": r[3], "updated": r[4]}
         for r in dead), key=lambda x: x["updated"] or 0)}
    with open(idx_path, "w") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"índice: {idx_path} ({len(dead)} sesiones)")

    # re-chequeo: un proyecto puede haberse restaurado entre el listado (seco o principio
    # del --apply) y la confirmación; esos ids se descartan antes de borrar nada
    still_dead = [r for r in dead if not os.path.isdir(r[1])]
    revived_dirs = sorted({r[1] for r in dead if os.path.isdir(r[1])})
    if revived_dirs:
        print("descartados (directorio restaurado):", ", ".join(revived_dirs))
    if not still_dead:
        conn.close()
        sys.exit("sin candidatos tras el re-chequeo: nada que borrar")
    dead = still_dead
    ids = sorted(set(r[0] for r in dead))

    conn.execute("BEGIN")
    conn.execute("CREATE TEMP TABLE dead_ids (id TEXT PRIMARY KEY)")
    conn.executemany("INSERT INTO dead_ids VALUES (?)", [(i,) for i in ids])
    deleted = {}
    for (tbl,) in conn.execute(
            "SELECT m.name FROM sqlite_master m "
            "WHERE m.type='table' AND EXISTS "
            "(SELECT 1 FROM pragma_table_info(m.name) WHERE name='session_id')"):
        n = conn.execute(
            f'DELETE FROM "{tbl}" WHERE session_id IN (SELECT id FROM dead_ids)').rowcount
        if n:
            deleted[tbl] = n
    for t in ("session", "session_v2"):
        deleted[t] = conn.execute(
            f"DELETE FROM {t} WHERE id IN (SELECT id FROM dead_ids)").rowcount
    conn.execute("COMMIT")
    print("borrado:", json.dumps(deleted))

    orphans = {t: conn.execute(
        f"SELECT count(*) FROM {t} WHERE session_id NOT IN "
        "(SELECT id FROM session UNION SELECT id FROM session_v2)").fetchone()[0]
        for t in CHILD_TABLES}
    if any(orphans.values()):
        print(f"ADVERTENCIA huérfanos: {json.dumps(orphans)}")
    else:
        print("verificación: 0 huérfanos en", ", ".join(CHILD_TABLES))

    if args.vacuum:
        t0 = time.time()
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("VACUUM")
        print("vacuum:", conn.execute("PRAGMA quick_check").fetchone()[0],
              f"({time.time()-t0:.1f}s)",
              "checkpoint:", conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone())
    conn.close()


if __name__ == "__main__":
    main()
