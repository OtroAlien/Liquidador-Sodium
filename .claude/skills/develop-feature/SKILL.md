---
name: develop-feature
description: "Use when hay que programar una función nueva, corregir un error o cambiar comportamiento en el Liquidador (rutas, etapas, cálculo, importadores, documentos)."
---

# Desarrollar un cambio

## Pasos

1. Crear una rama desde la rama base actualizada.
2. Correr `python -m pytest -q` y confirmar que pasa antes de tocar nada.
3. Escribir el test que describe el comportamiento y verlo fallar. Para un error, el test lo reproduce.
4. Programar el cambio mínimo que lo hace pasar, siguiendo la receta que corresponda.
5. Correr todos los tests. Si cambió una pantalla, abrirla en el navegador.
6. Actualizar `README.md` si cambió el flujo, un formato de archivo, un comando o una variable de entorno.
7. Resumir qué cambió, qué se probó y qué quedó pendiente.

## Recetas

**Ruta nueva** (`app/web.py`)
- `user: str = Depends(current_user)` en toda ruta salvo `/login` y `/logout`.
- Buscar con `get_client` / `get_period`. Si el registro pertenece a un cliente, verificar que `registro.client_id == client_id`.
- Después de modificar: `audit.log(...)`, `db.commit()`, `flash(...)`, `return back(...)`.
- Archivos: siempre con `read_upload()`, que limita el tamaño, y `storage.save()`.
- Test en `tests/test_web.py`.

**Etapa nueva o modificada** (`app/workflow.py`)
- `StageDef` en `STAGES` y manejador en `HANDLERS`: las automáticas por clave, las demás por tipo.
- El manejador asigna `st.status`, `st.message` y `st.result`; `advance()` hace los commits.
- Limpiar alertas con `_clear_alerts` antes de crear nuevas.
- Los períodos existentes no reciben una etapa nueva y `order_index` se guarda en la base: definir qué pasa con ellos.
- Tests: camino completo, bloqueo y reapertura al cargar un documento nuevo.

**Forma de cálculo nueva**
- Clave en `CALC_MODOS` (`app/models.py`) y rama en `_amount()` (`app/preliquidacion.py`).
- Si falta configuración, devolver un error; nunca asumir un valor.
- Test con importes calculados a mano, incluido un caso que redondee en medio centavo.
- Actualizar la tabla de formas de cálculo del `README.md`.

**Formato de archivo nuevo**
- Usar `tabular.read_file`, `find_header`, `parse_decimal` y `parse_date`.
- Informar los errores con número de fila. Probar `1.234,56`, `1234.56`, celdas vacías y encabezados con otro nombre.

**Función que hoy es maqueta en `/demo`**
- Construirla en las rutas y plantillas reales, y después quitar la maqueta y su entrada en `ROADMAP` y `SCREENS`.
