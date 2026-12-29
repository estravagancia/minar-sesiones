#!/usr/bin/env python3
"""minar.py — extracción determinista (SOLO LECTURA) del histórico de sesiones de OpenCode.

Lee opencode.db en modo ro, extrae sesiones de un proyecto con métricas de fricción
(errores de herramienta, correcciones del usuario) y emite JSON crudo para agrupación
semántica posterior. Nunca escribe en la base de datos; el único fichero que escribe
es su salida y el watermark opcional (--watermark).

Trampas conocidas de esta máquina (2026-12-28):
- No hay CLI sqlite3: se usa la stdlib sqlite3 con URI mode=ro.
- Dos generaciones de tablas (session/session_v2, message/part, session_message/session_part).
  Las sesiones legadas fueron MIGRADAS: sus mensajes están también en session_message.
  Se lee la tabla nueva siempre, con fallback a la legada solo si la nueva no tiene filas.
- El texto de usuario puede contener secrets: se enmascaran antes de emitir.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

DEFAULT_DB = os.path.expanduser("~/.local/share/opencode/opencode.db")

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\b(api[_-]?key|key|token|password|secret|passwd)\b\s*[:=]\s*\S+"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"gho_[A-Za-z0-9]{20,}"),
]

# señales de que algo NO se resolvió a la primera (corrección explícita del usuario)
CORRECTION_RE = re.compile(
    r"(?i)^\s*(no\b|no es|no era|no esta|no está|sigue igual|otra vez|de nuevo|"
    r"incorrect|no funcion|no sirvió|no sirvio|fall[oó]|creo que no|otra cosa)"
)

MAX_USER_MSGS = 15          # mensajes de usuario por sesión (principales + últimos)
TRUNC_TEXT = 400            # caracteres por mensaje emitido
TRUNC_FINAL = 600           # caracteres del snippet final (con --include-final)


def mask(text: str) -> str:
    for pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTADO]", text)
    return text


def trunc(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text[:n] + ("…" if len(text) > n else "")


def get_sessions(conn, project, since):
    """UNION de session (legada) y session_v2; excluye subagentes; filtra por directorio."""
    sql = """
        SELECT id, directory, title, time_created, time_updated
        FROM session_v2
        WHERE directory = ? AND parent_id IS NULL
        UNION
        SELECT id, directory, title, time_created, time_updated
        FROM session
        WHERE directory = ? AND parent_id IS NULL
    """
    rows = conn.execute(sql, (project, project)).fetchall()
    if since:
        rows = [r for r in rows if r[4] and r[4] > since]
    return sorted(rows, key=lambda r: r[4] or 0, reverse=True)


def user_messages(conn, sid):
    """Mensajes de usuario; prefiere session_message, fallback a message (role en data)."""
    rows = conn.execute(
        "SELECT data FROM session_message WHERE session_id = ? AND type = 'user' "
        "ORDER BY time_created",
        (sid,),
    ).fetchall()
    msgs = []
    for (data,) in rows:
        try:
            msgs.append(json.loads(data).get("text", ""))
        except (json.JSONDecodeError, AttributeError):
            continue
    if msgs:
        return msgs
    rows = conn.execute(
        "SELECT data FROM message WHERE session_id = ? "
        "AND json_extract(data, '$.role') = 'user' ORDER BY time_created",
        (sid,),
    ).fetchall()
    for (data,) in rows:
        try:
            msgs.append(json.loads(data).get("text", ""))
        except (json.JSONDecodeError, AttributeError):
            continue
    return msgs


def tool_stats(conn, sid):
    """(n_tool_calls, n_errors, top_error_tools) desde session_part con fallback a part."""
    rows = conn.execute(
        "SELECT json_extract(data, '$.name'), json_extract(data, '$.state.status') "
        "FROM session_part WHERE session_id = ? AND type = 'tool'",
        (sid,),
    ).fetchall()
    if not rows:
        rows = conn.execute(
            "SELECT json_extract(data, '$.tool'), json_extract(data, '$.state.status') "
            "FROM part WHERE session_id = ? AND json_extract(data, '$.type') = 'tool'",
            (sid,),
        ).fetchall()
    errors = {}
    total = len(rows)
    for name, status in rows:
        if status == "error":
            errors[name or "?"] = errors.get(name or "?", 0) + 1
    top = sorted(errors.items(), key=lambda kv: -kv[1])[:5]
    return total, sum(errors.values()), top


def final_snippet(conn, sid):
    """Último texto de asistente de la sesión (pista de la solución final, no confirmada)."""
    row = conn.execute(
        "SELECT p.data FROM session_part p "
        "JOIN session_message m ON p.message_id = m.id "
        "WHERE p.session_id = ? AND p.type = 'text' AND m.type = 'assistant' "
        "ORDER BY p.time_created DESC LIMIT 1",
        (sid,),
    ).fetchone()
    if not row:
        # fallback legado: part (type en data) unido a message (role en data)
        row = conn.execute(
            "SELECT p.data FROM part p "
            "JOIN message m ON p.message_id = m.id "
            "WHERE p.session_id = ? "
            "AND json_extract(p.data, '$.type') = 'text' "
            "AND json_extract(m.data, '$.role') = 'assistant' "
            "ORDER BY p.time_created DESC LIMIT 1",
            (sid,),
        ).fetchone()
    if not row:
        return None
    try:
        return trunc(mask(json.loads(row[0]).get("text", "")), TRUNC_FINAL)
    except (json.JSONDecodeError, AttributeError, TypeError):
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", default=os.getcwd(),
                    help="ruta exacta del proyecto (coincidencia de directory, no prefijo)")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--limit", type=int, default=60, help="máximo de sesiones a emitir")
    ap.add_argument("--include-final", action="store_true",
                    help="incluir snippet del último mensaje de asistente (más caro)")
    ap.add_argument("--watermark", metavar="FICHE",
                    help="fiche JSON {time_updated:<ms} en el proyecto; omite sesiones ya minadas")
    ap.add_argument("--out",
                    help="ruta de salida (por defecto /tmp/opencode/$OPENCODE_SESSION_ID/minado-cruda.json)")
    args = ap.parse_args()

    project = str(Path(args.project).resolve())
    db = Path(args.db).expanduser()
    if not db.exists():
        sys.exit(f"no existe la base de datos: {db}")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)

    since = None
    wf = Path(args.watermark).expanduser() if args.watermark else None
    if wf and wf.exists():
        try:
            since = json.loads(wf.read_text()).get("time_updated")
        except json.JSONDecodeError:
            pass

    sessions = get_sessions(conn, project, since)
    out = []
    max_updated = since or 0
    for sid, directory, title, created, updated in sessions[: args.limit]:
        msgs = user_messages(conn, sid)
        corrections = sum(1 for m in msgs if CORRECTION_RE.match(m))
        n_calls, n_errors, top_err = tool_stats(conn, sid)
        kept = msgs[:5] + msgs[-10:] if len(msgs) > MAX_USER_MSGS else msgs
        entry = {
            "id": sid,
            "title": title,
            "created": created,
            "updated": updated,
            "user_turns": len(msgs),
            "corrections": corrections,
            "tool_calls": n_calls,
            "tool_errors": n_errors,
            "top_error_tools": top_err,
            "user_msgs": [trunc(mask(m), TRUNC_TEXT) for m in kept],
        }
        if args.include_final:
            entry["final_snippet"] = final_snippet(conn, sid)
        out.append(entry)
        if updated and updated > max_updated:
            max_updated = updated

    payload = {
        "project": project,
        "mined_at": int(time.time() * 1000),
        "since_watermark": since,
        "sessions_found": len(sessions),
        "sessions_emitted": len(out),
        "note": "crudo para agrupación semántica; nada de esto está verificado hoy",
        "sessions": out,
    }
    dest = Path(args.out).expanduser() if args.out else Path(
        f"/tmp/opencode/{os.environ.get('OPENCODE_SESSION_ID', 'minar-sesiones')}/minado-cruda.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=1))

    if wf and max_updated:
        wf.parent.mkdir(parents=True, exist_ok=True)
        wf.write_text(json.dumps({"time_updated": max_updated}))

    print(f"emitidas {len(out)}/{len(sessions)} sesiones -> {dest}")
    conn.close()


if __name__ == "__main__":
    main()
