---
name: performance-audit
description: "Use when el Liquidador anda lento, tarda en cargar una pantalla, importar o generar un Excel, consume mucha memoria, o cuando piden una auditoría de rendimiento."
---

# Auditoría de rendimiento

Medir antes de opinar: un hallazgo sin medición va como "por confirmar".

## Medición

1. Usar una carpeta de datos temporal (`LIQ_DATA_DIR`) con volumen realista. Preguntar cuántas empresas y empleados maneja el estudio; si no se sabe, probar con 100 empresas, 50 empleados cada una y 12 períodos, y decir que es un supuesto.
2. Medir la operación lenta tres veces y tomar la mediana. Contar consultas con `create_engine(..., echo=True)` o un evento `before_cursor_execute`.
3. Para cálculo o Excel: `python -m cProfile -s cumtime`.

## Dónde mirar

- **Panel** (`dashboard`): `period_status`, `progress` y `current_stage` leen `period.stages`, una consulta por empresa.
- **Preliquidación** (`compute`): `nl.concept` se carga por relación en cada novedad.
- **Detalle del período**: `Stage.result` guarda todas las líneas en JSON y se lee completo.
- **Auditoría y alertas**: filtros por `period_id`, `client_id` y `resolved` sin índice; las tablas solo crecen.
- **Excel**: `load_workbook` carga el archivo entero en memoria y `_autosize` recorre todas las celdas.
- **Rutas `async`** que procesan archivos: `advance()` e importadores son síncronos y, dentro de una ruta `async`, frenan a los demás usuarios.
- **Login**: las 390.000 iteraciones del hash son intencionales. No bajarlas.

## Límites para las propuestas

- Conservar `Decimal`, la comparación exacta y la auditoría, aunque cuesten tiempo.
- No agregar procesos (`--workers`): el bloqueo por período vive en memoria.
- Preferir `selectinload`, un índice o una consulta agrupada antes que caché o servicios nuevos.

## Informe

Ordenar por gravedad. Cada hallazgo lleva:

- **Gravedad**: crítica (importes erróneos, pérdida o exposición de datos), alta, media o baja.
- **Ubicación**: `archivo:línea`.
- **Qué pasa**: el caso concreto que falla, con datos de entrada y resultado.
- **Arreglo propuesto**: el cambio más chico que lo resuelve.
- **Verificación**: confirmado (se ejecutó o se siguió el código completo) o por confirmar.

Cerrar con lo que se revisó y está bien, y lo que no se pudo revisar. Si no hay hallazgos, decirlo. No modificar código: esperar a que el usuario elija qué arreglar.

Agregar a cada hallazgo el tiempo y la cantidad de consultas medidos, y el volumen de datos usado.
