# INSTALL — usar minar-sesiones en otro proyecto o máquina

## A. Instalar la skill en un proyecto
1. Copiar `.opencode/skills/minar-sesiones/` (SKILL.md + `minar.py` + `purgar.py`) al
   proyecto destino, respetando la ruta `.opencode/skills/minar-sesiones/`.
2. El proyecto destino debe ser un **worktree git** para que OpenCode descubra la skill.
   Si no es repo: `git init`.
3. `__pycache__/` no se copia (se regenera solo).
4. Requisitos de la máquina: Python 3 con stdlib `sqlite3` (no hace falta el CLI `sqlite3`).
   La DB se busca en `~/.local/share/opencode/opencode.db`; se puede sobreescribir con una
   opción del script si la máquina usa otra ruta.
5. Opcional: añadir al `AGENTS.md` del destino una línea en la tabla de acceso rápido
   («minar el histórico de sesiones → skill `minar-sesiones`»). Nunca sobrescribir un
   AGENTS.md existente.

Comprobación tras copiar:
```bash
python3 .opencode/skills/minar-sesiones/minar.py --project <ruta-exacta-del-proyecto> --limit 1
python3 .opencode/skills/minar-sesiones/purgar.py   # seco: solo lista, no borra nada
```

## B. Dependencias y hermanas
- La skill referencia a `memoria-workflow` para decidir DÓNDE entran las recetas aprobadas.
  Si el proyecto no tiene esa skill (repo semilla de memoria), el usuario decide el destino
  del mapa aprobado; la minería funciona igual.
- No duplicar la skill si ya existe una global con el mismo nombre (regla anti-colisión).

## C. NO es portable (por máquina)
- La DB `opencode.db` y su carpeta `backup/`: viven en el home de cada máquina.
- Los borradores (`/tmp/opencode/<sessionID>/`) y el watermark por proyecto
  (`<proyecto>/.opencode/minado/state.json`): se crean en el destino, no viajan.
