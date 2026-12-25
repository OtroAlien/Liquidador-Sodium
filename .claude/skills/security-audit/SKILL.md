---
name: security-audit
description: "Use when piden auditar la seguridad del Liquidador, o cuando un cambio toca login, sesiones, permisos, carga o descarga de archivos, credenciales, datos personales o integraciones externas."
---

# Auditoría de seguridad

El sistema guarda CUIL, sueldos y licencias médicas, y el repositorio es público. Revisar solo el código y una instancia local con datos ficticios: no probar ataques contra producción.

## Qué revisar

**Exposición en el repositorio**
- `git ls-files` sin `data/`, `.db`, `.env` ni planillas reales.
- Historial: `git log -p --all -S"<patrón>"` para claves, contraseñas y CUIL. En un clon superficial, avisar que la historia está incompleta.
- Si aparece un secreto, no copiarlo en el informe: indicar archivo y commit, y recomendar cambiarlo. Borrarlo del código no alcanza.

**Acceso**
- Toda ruta con `Depends(current_user)`, salvo `/login` y `/logout`. Incluir `demo_views.py`.
- `current_user` solo lee la sesión: ver qué pasa con un usuario desactivado o que cambió la contraseña y tiene una sesión abierta (duran 10 horas).
- Límite de intentos en `/login`. Los fallos se registran en auditoría, pero hay que comprobar si algo los frena.
- No hay roles: cualquier usuario ve todos los clientes. Es relevante antes de abrir un portal para clientes.

**Sesión y formularios**
- `LIQ_HTTPS_ONLY=1` en producción y `same_site="strict"`, que hoy es la defensa contra CSRF. Si se relaja, hacen falta tokens.
- Ninguna acción que modifique datos por GET.

**Archivos**
- Tamaño limitado con `read_upload()` y descargas resueltas con `storage.absolute_path()`.
- Excel comprimidos que se expanden mucho en memoria.
- Celdas que empiezan con `=`, `+`, `-` o `@` y llegan a un Excel generado: inyección de fórmulas.

**Salida y registro**
- `|safe` o `Markup` en plantillas. Enlaces guardados por usuarios (`url`, `drive_folder_url`) con esquema `javascript:`.
- Contraseñas o datos sensibles en `audit.log()`, mensajes de error o logs.

**Credenciales externas**
- `ExternalAccess` guarda una referencia al gestor, nunca la contraseña.
- `LIQ_ADMIN_PASSWORD` borrada después del primer ingreso. `secret.key` fuera de git.

**Dependencias**
- `pip-audit -r requirements.txt` (instalar en un entorno aparte). Si no hay red, informarlo como no revisado.

## Informe

Ordenar por gravedad. Cada hallazgo lleva:

- **Gravedad**: crítica (importes erróneos, pérdida o exposición de datos), alta, media o baja.
- **Ubicación**: `archivo:línea`.
- **Qué pasa**: el caso concreto que falla, con datos de entrada y resultado.
- **Arreglo propuesto**: el cambio más chico que lo resuelve.
- **Verificación**: confirmado (se ejecutó o se siguió el código completo) o por confirmar.

Cerrar con lo que se revisó y está bien, y lo que no se pudo revisar. Si no hay hallazgos, decirlo. No modificar código: esperar a que el usuario elija qué arreglar.
