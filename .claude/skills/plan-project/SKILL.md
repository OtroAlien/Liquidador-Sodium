---
name: plan-project
description: "Use when hay que planificar una función, etapa, integración o cambio grande del Liquidador antes de programar, o cuando piden alcance, pasos, estimación o prioridades."
---

# Planificar un cambio

El resultado es un plan que se puede aprobar o corregir antes de escribir código.

## Pasos

1. Leer `README.md`, `docs/integraciones.md` y `ROADMAP` en `app/demo_views.py`. Lo pedido puede tener ya una maqueta en `/demo`, que muestra lo conversado con la clienta.
2. Leer el código que se va a tocar y buscar qué se puede reutilizar.
3. Separar lo que se sabe de lo que hay que preguntarle a la clienta. Accesos, plantillas y formatos reales no se suponen: van como pregunta.
4. Escribir el plan con el formato de abajo y esperar la aprobación.

## Formato del plan

1. **Objetivo**: qué va a poder hacer el estudio que hoy no puede.
2. **Alcance**: qué incluye y qué queda afuera.
3. **Preguntas abiertas**: cada una con la decisión que destraba.
4. **Cambios por archivo**: módulo, qué cambia y por qué.
5. **Datos**: tablas o columnas nuevas y cómo se actualiza la base de producción (no hay migraciones).
6. **Flujo**: etapas afectadas, qué documento reabre cuáles y si toca una aprobación.
7. **Pasos**: en orden, cada uno entregable y con su test.
8. **Riesgos**: qué puede dar un importe mal, exponer datos o frenar un período en curso.

## Integraciones externas

Agregar al plan: mecanismo autorizado (API, archivo de importación o automatización de pantalla), dónde vive la credencial, qué ve el usuario si falla y cómo se sigue a mano. La carga manual se conserva siempre como alternativa.
