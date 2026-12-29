# AGENTS.md — repo minar-sesiones

Molde canónico versionado de la skill `minar-sesiones` (minería del histórico de sesiones
de OpenCode). Semilla autocontenida: se copia a cualquier proyecto y funciona sin config global.

## Reglas del proyecto
- Este repo es la **fuente versionada** de la skill; las copias instaladas en proyectos
  destino se actualizan desde aquí, nunca al revés (salido de portabilidad → cherry-pick).
- Los scripts deben mantenerse neutros: sin rutas de esta máquina embebidas fuera de los
  defaults documentados (`~/.local/share/opencode/`).
- `minar.py` es solo lectura sobre la DB; cualquier escritura nueva exige backup + OK del usuario.
- Cambios en SKILL.md se prueban con una minería real (`--limit`) antes de commitear.

## Acceso rápido
| Quiero… | Archivo |
|---|---|
| Flujo completo y reglas de clasificación | .opencode/skills/minar-sesiones/SKILL.md |
| Extracción mecánica | .opencode/skills/minar-sesiones/minar.py |
| Purga de proyectos inexistentes | .opencode/skills/minar-sesiones/purgar.py |
| Instalar en otro proyecto/máquina | INSTALL.md |
