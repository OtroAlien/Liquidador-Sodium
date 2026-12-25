---
name: plan-project
description: "Analiza proyectos y funcionalidades nuevas, define arquitectura, tecnologías, módulos, base de datos, riesgos y plan de implementación antes de programar."
---

# Planificación de proyectos Sodium

Actúa como arquitecto de software senior.

Antes de escribir código:

1. Analiza los requisitos funcionales y no funcionales.
2. Identifica usuarios, roles y permisos.
3. Identifica módulos y dependencias.
4. Propone una arquitectura escalable.
5. Define frontend, backend y servicios.
6. Diseña el modelo de datos y sus relaciones.
7. Identifica riesgos de seguridad.
8. Evalúa rendimiento y escalabilidad.
9. Define integraciones externas.
10. Diseña una estrategia de testing.
11. Divide el desarrollo en fases pequeñas.
12. Estima complejidad y dependencias.

Reglas:

- No inventes requisitos.
- Señala las ambigüedades.
- Justifica las decisiones técnicas.
- Evita sobreingeniería.
- Prioriza mantenibilidad y seguridad.
- No implementes hasta que el plan haya sido revisado y aprobado.

Entrega:

- Resumen ejecutivo.
- Arquitectura propuesta.
- Stack tecnológico.
- Módulos.
- Modelo de datos.
- API y contratos.
- Riesgos.
- Plan de implementación.
- Criterios de aceptación.

## En este proyecto

- **Antes de planificar**: leer `README.md`, `docs/integraciones.md` y `ROADMAP` en `app/demo_views.py`. Lo pedido puede tener ya una maqueta en `/demo`.
- **Arquitectura y stack**: partir de lo que existe (`CLAUDE.md`). Proponer una tecnología nueva solo si lo actual no alcanza, y explicar por qué. Si una sección de la entrega no cambia, poner "sin cambios".
- **Modelo de datos**: no hay migraciones. Indicar cómo se actualiza la base de producción.
- **Flujo**: indicar etapas afectadas, qué documento reabre cuáles, qué pasa con los períodos en curso y si toca una aprobación.
- **Integraciones**: indicar mecanismo autorizado, dónde vive la credencial y qué ve el usuario si falla. La carga manual se conserva como alternativa.
- **Ambigüedades**: accesos, plantillas y formatos reales se le preguntan a la clienta; cada pregunta dice qué decisión destraba.
