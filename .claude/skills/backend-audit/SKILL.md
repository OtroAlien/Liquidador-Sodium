---
name: backend-audit
description: "Use when piden auditar o revisar el backend del Liquidador: rutas, motor de etapas, cálculo de la preliquidación, comparación, importadores, manejo de errores o calidad del código."
---

# Auditoría de backend

Prioridad: primero lo que puede dar un importe mal o saltear un control; al final, el estilo.

## Preparación

Definir el alcance (todo o el diff contra la rama base), correr `python -m pytest -q` y leer los módulos completos, no solo los resultados de búsqueda.

## Qué revisar

**Importes**
- `float(`, `round(` o división fuera de `Decimal`: `grep -rn "float(\|round(" app`. Son esperables en `app/preliquidacion.py` (celdas de Excel), `app/tabular.py` (fechas de Excel) y `workflow.progress()`.
- Redondeo por línea con `money()` y totales que suman líneas ya redondeadas.
- Configuración faltante que termina en cero en lugar de error. Atención a `qty or 0` en `_amount()`.
- Porcentajes, topes o códigos de concepto escritos en el código.

**Flujo**
- Cambios de `Stage.status` fuera de `workflow.py`.
- Caminos que completan una aprobación sin `approve()` o avanzan con diferencias.
- Cargas de documentos que no reabren las etapas posteriores.
- Mutación directa de `st.result` sin reasignar.

**Transacciones y errores**
- Modificaciones sin `audit.log()`, o con `audit.log()` después del `commit`.
- Excepciones capturadas sin `rollback` ni aviso.
- Archivo escrito en disco cuya transacción después falla.
- Dos operaciones simultáneas sobre el mismo período.

**Rutas**
- Validación de formularios: números inválidos, meses fuera de rango, `int()` sin proteger (terminan en error 500).
- Registros hijos sin verificar a qué cliente pertenecen.
- Lógica de negocio dentro de `web.py`.

**Tests**
- Reglas de `CLAUDE.md` sin test que las proteja.

Para todo importe sospechoso, armar el caso con los fixtures de `tests/conftest.py` y ejecutarlo antes de informarlo como confirmado.

## Informe

Ordenar por gravedad. Cada hallazgo lleva:

- **Gravedad**: crítica (importes erróneos, pérdida o exposición de datos), alta, media o baja.
- **Ubicación**: `archivo:línea`.
- **Qué pasa**: el caso concreto que falla, con datos de entrada y resultado.
- **Arreglo propuesto**: el cambio más chico que lo resuelve.
- **Verificación**: confirmado (se ejecutó o se siguió el código completo) o por confirmar.

Cerrar con lo que se revisó y está bien, y lo que no se pudo revisar. Si no hay hallazgos, decirlo. No modificar código: esperar a que el usuario elija qué arreglar.
