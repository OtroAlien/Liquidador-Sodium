---
name: release-check
description: "Use when se va a desplegar el Liquidador a Railway, fusionar a main o publicar una versión, o cuando preguntan si está listo para producción."
---

# Control antes de desplegar

Termina con un veredicto: **listo**, **listo con observaciones** o **no desplegar**. No fusiona ni despliega: eso lo decide el usuario.

## Controles

Ejecutar cada uno y anotar el resultado real. Lo que no se pudo comprobar se informa así, no como aprobado.

1. **Código**: `git status` limpio, rama al día con la base y diff completo leído.
2. **Tests**: `python -m pytest -q` en un entorno nuevo con Python 3.12 y `requirements.txt`.
3. **Arranque**: con `LIQ_DATA_DIR` en una carpeta vacía, iniciar con el comando de `railway.json` (con un puerto fijo en lugar de `$PORT`) y comprobar que `/login` responde 200.
4. **Base existente**: si cambió `app/models.py`, iniciar la versión nueva sobre una base creada con la versión publicada y abrir panel, cliente y período. Una columna nueva sin paso de actualización es **no desplegar**.
5. **Flujo**: con `scripts/demo.py`, recorrer un período hasta la aprobación. Una diferencia tiene que seguir bloqueando.
6. **Datos y secretos**: el diff no trae `data/`, `.env`, planillas reales ni credenciales.
7. **Documentación**: `README.md` al día con variables, comandos y flujo.

## Producción (confirmar con el usuario)

- Copia reciente de la base **y** de `documentos/`, hecha antes del despliegue.
- `LIQ_DATA_DIR=/data` con el volumen montado. Sin eso, los datos se pierden en cada despliegue.
- `LIQ_HTTPS_ONLY=1`, `LIQ_ADMIN_PASSWORD` borrada y `LIQ_DEMO_SEED` sin definir si hay clientes reales.
- Un solo proceso y una sola réplica.
- Momento del mes: evitar los días de liquidación.

## Informe

1. Veredicto y motivo en una línea.
2. Tabla de controles: resultado y evidencia.
3. Qué hay que resolver antes de desplegar.
4. Vuelta atrás: commit publicado al que volver y si la base es compatible con él.
5. Qué mirar después: `/login`, panel, un período abierto y los logs de Railway.
