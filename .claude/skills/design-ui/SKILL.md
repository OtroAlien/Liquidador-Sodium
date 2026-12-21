---
name: design-ui
description: "Use when hay que crear, rediseñar o revisar una pantalla, formulario, tabla, estado vacío, mensaje o estilo del Liquidador (plantillas Jinja2 y style.css)."
---

# Diseñar pantallas

La usuaria liquida muchas empresas por mes. Cada pantalla responde, en este orden: en qué estado está, qué falta y qué tiene que hacer ahora.

## Base existente

- Plantillas en `app/templates/`, que extienden `base.html`. Estilos en `app/static/style.css`. HTML del servidor, sin framework ni build.
- Colores solo con las variables de `:root` (`--primary`, `--ok`, `--warn`, `--err`, `--info` y sus `-bg`).
- Reutilizar antes de crear: `.panel`, `.cards`, `.grid`, `.tabs`, `.steps`, `.badge b-<estado>`, `.flash`, `.form-row`, `.field`, `.action-box`.
- Filtros `money`, `fecha` y `fechahora`. Textos de estado desde `STATUS_LABELS` y `PERIOD_STATUS_LABELS`.

## Cómo se arma una pantalla

- **Acción principal**: un solo botón `.primary` por sección, con verbo concreto ("Cargar planilla", no "Aceptar").
- **Importes**: `td.num`, alineados a la derecha, con el filtro `money`.
- **Estado**: color y texto juntos, nunca solo color.
- **Errores**: qué pasó, en qué fila o legajo y cómo se corrige.
- **Vacío**: qué va ahí y el botón para cargarlo.
- **Acciones que reabren etapas o borran**: avisar la consecuencia antes de confirmar.
- **Aprobaciones**: mostrar los totales y diferencias que se aprueban junto al botón.
- **Integración no conectada**: decirlo y ofrecer la carga manual.
- **Maquetas**: en `templates/demo/`, extendiendo `demo/_layout.html`, que pone el aviso de demostración.

## Verificación

1. Cargar datos ficticios con `python scripts/demo.py` y abrir la pantalla en el navegador.
2. Mirarla a 1280 px y a 400 px de ancho: sin desborde de la página; las tablas anchas se desplazan dentro de su contenedor.
3. Probar con datos vacíos, un nombre muy largo, muchas filas y un error.
4. Recorrerla con el teclado: foco visible y cada campo con su `label`.
5. Si es una ruta nueva, agregarla a `tests/test_web.py`.
