# minar-sesiones

Molde canónico de la skill **minar-sesiones**: minería del histórico de sesiones de
OpenCode (`opencode.db`) de un proyecto para hallar peticiones recurrentes y recetas que
ya funcionaron, y convertirlas en un borrador de mapa `se pide X → se resolvió Y` que el
usuario revisa y aprueba.

Igual que la semilla de memoria: una **semilla autocontenida** (este repo) que se copia a
cualquier proyecto y funciona sin config global previa.

## Qué incluye

| Pieza | Función |
|---|---|
| `README.md` | Este archivo: descripción pública del molde |
| `INSTALL.md` | Cómo instalar la skill en otro proyecto o máquina |
| `.opencode/skills/minar-sesiones/SKILL.md` | La skill: flujo de 3 pasos (extracción → agrupación semántica → borrador con gate de aprobación), clasificación temporal y rúbrica de confianza |
| `.opencode/skills/minar-sesiones/minar.py` | Extracción mecánica, determinista y **solo lectura** de `opencode.db` (stdlib sqlite3, modo ro) |
| `.opencode/skills/minar-sesiones/purgar.py` | Rutina hermana opcional: purga sesiones de proyectos inexistentes (backup + índice + transacción; nunca sin petición explícita) |

No hay config de proyecto: la skill no necesita `instructions` ni `memory/`; opera sobre la
DB global de OpenCode de la máquina y escribe sus borradores en `/tmp/opencode/<sessionID>/`.

## Cómo funciona

- **Portable por diseño**: los scripts resuelven la DB (`~/.local/share/opencode/opencode.db`)
  y las rutas del proyecto desde argumentos; no hay rutas locales embebidas.
- **Solo lectura sobre el sistema**: `minar.py` nunca escribe en la DB; `purgar.py` solo
  escribe con `--apply`, siempre tras backup íntegro y confirmación del usuario.
- **Gate humano**: el skill produce borradores; nada entra en la memoria de un proyecto sin
  OK explícito del usuario.

## Uso rápido

Copiar `.opencode/skills/minar-sesiones/` al proyecto destino y seguir [INSTALL.md](INSTALL.md).

## Origen

Evolucionó de la skill creada el 2026-12-28 en `~/IA/orquestador` (proyecto no-git) para
minar su histórico de sesiones; este repo la versiona como molde exportable, siguiendo el
patrón del repo «semilla de memoria» (`~/Proyectos/memoria persistente`).
