# Liquidador Sodium

Automatiza el circuito mensual de liquidación de sueldos de un estudio: novedades → validación → preliquidación → control contra el sistema de liquidación → aprobaciones → cierre y envío. El detalle funcional está en `README.md`; las integraciones pendientes, en `docs/integraciones.md`.

Python 3.12, FastAPI, SQLAlchemy 2 sobre SQLite, Jinja2 renderizado en el servidor, openpyxl. Sin framework de frontend ni paso de build. Despliegue en Railway.

## Comandos

Windows (en Linux/macOS, `.venv/bin/python`):

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m pytest -q tests/test_workflow.py -k pausa
.venv\Scripts\python scripts\crear_usuario.py USUARIO "Nombre Apellido"
.venv\Scripts\python scripts\demo.py
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

No hay linter ni formateador configurados.

## Dónde va cada cosa

- `app/web.py`: rutas. Leen el formulario, llaman al módulo que corresponde, hacen `db.commit()` y redirigen con `back()`.
- `app/workflow.py`: las 13 etapas (`STAGES`), los manejadores (`HANDLERS`) y las decisiones humanas. Todo cambio de estado de una etapa pasa por acá.
- `app/preliquidacion.py`, `app/comparacion.py`, `app/novedades.py`: cálculo, control y validación, sin rutas ni HTML.
- `app/tabular.py`: lectura de Excel/CSV/TXT, números y fechas en formato argentino.
- `app/storage.py`: documentos versionados. `app/audit.py`: registro de operaciones.
- `app/demo_views.py` y `app/templates/demo/`: maquetas de la hoja de ruta. No son funciones reales.

## Reglas que no se rompen

1. **Importes con `Decimal`**, nunca `float`. Se guardan con `DecimalStr` y se redondean por línea con `preliquidacion.money()`. La única conversión a `float` admitida es al escribir celdas de Excel (`_num` y la fila de totales).
2. **Ninguna regla de liquidación en el código.** Porcentajes, divisores y factores salen de la tabla de conceptos de cada cliente.
3. **Las dos aprobaciones las registra una persona.** Ningún proceso automático ni IA llama a `workflow.approve()`; la excepción es `app/demo.py`, con datos ficticios.
4. **Una diferencia entre el sistema y la preliquidación bloquea el avance.** La comparación es exacta al centavo, sin tolerancias.
5. **Los documentos no se sobrescriben.** Se guardan con `storage.save()`, que versiona y calcula el SHA-256.
6. **Toda modificación de datos llama a `audit.log()`** en la misma transacción, antes del `commit`. El registro solo se agrega.
7. **Las integraciones no se simulan.** Si no está conectada, la etapa pide el documento a mano y lo dice en pantalla.
8. **El repositorio es público.** Nunca subir `data/`, `.env`, planillas reales, CUIL, sueldos ni credenciales. En tests y demo, solo datos inventados.

## Trampas conocidas

- No hay migraciones: `Base.metadata.create_all()` crea tablas nuevas, pero **no agrega columnas** a las existentes. Agregar una columna al modelo rompe la base de producción si no se la modifica aparte.
- `Stage.result` y las demás columnas JSON no detectan cambios internos. Reasignar el diccionario completo: `st.result = dict(st.result) | {...}`.
- El bloqueo por período (`_locks`) vive en memoria: la aplicación tiene que correr con un solo proceso.
- `advance()` hace `commit` al empezar y al terminar cada etapa.

## Convenciones

- Textos de pantalla, mensajes, commits y documentación en español rioplatense (voseo). Identificadores en inglés, salvo los términos del dominio (`legajo`, `novedades`, `escala`).
- Los comentarios explican el porqué, no el qué.
- Todo cambio de comportamiento lleva test. Usar los fixtures `session` y `client` de `tests/conftest.py`.
- Trabajar en una rama y abrir pull request; no subir directo a `main`.

## Skills del proyecto

| Momento | Skill |
|---|---|
| Definir alcance y pasos | `/plan-project` |
| Programar una función o corrección | `/develop-feature` |
| Crear o cambiar pantallas | `/design-ui` |
| Revisar rutas, flujo y cálculo | `/backend-audit` |
| Revisar modelo y datos | `/database-audit` |
| Revisar accesos y datos personales | `/security-audit` |
| Revisar lentitud | `/performance-audit` |
| Antes de desplegar | `/release-check` |

Las cuatro auditorías y `release-check` informan; no modifican código salvo que se pida.
