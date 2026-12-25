---
name: database-audit
description: "Use when piden auditar la base de datos o el modelo del Liquidador, cuando se cambia app/models.py, o ante errores como no such column, database is locked o FOREIGN KEY constraint failed."
---

# Auditoría de base de datos

SQLite en modo WAL con SQLAlchemy 2. En producción, base y documentos viven en el volumen `/data`. Trabajar sobre una base de prueba o una copia; nunca sobre la de producción.

## Qué revisar

**Cambios de esquema** (lo primero si el diff toca `app/models.py`)
- No hay migraciones y `create_all()` no modifica tablas existentes. Una columna, restricción o índice nuevo en una tabla existente necesita un paso explícito, con copia previa y probado sobre una base con el esquema anterior.
- Columna nueva obligatoria: definir el valor para las filas que ya existen.

**Integridad**
- Unicidad: `UniqueConstraint` donde el código solo verifica antes de insertar.
- `ondelete="CASCADE"`: borrar un cliente se lleva su historial. Las bajas se hacen con `active = False`.
- `NoveltyLine.document_id`, `employee_id` y `concept_id` no tienen `ondelete`: revisar los borrados que las afectan.
- `AuditLog`: ningún `UPDATE` ni `DELETE`.

**Tipos**
- Importes en `DecimalStr`, que guarda texto: ordenar, comparar o sumar en SQL da resultados incorrectos. Esas operaciones van en Python.
- Fechas sin zona horaria: el servidor puede no estar en hora argentina.

**Consultas**
- Claves foráneas usadas en filtros sin índice: SQLite no las indexa solo.
- Relaciones cargadas dentro de un bucle (N+1).

**Coherencia entre base y disco**
- `Document` cuyo `stored_path` no existe, archivos sin registro o SHA-256 distinto.
- Más de una versión vigente por tipo, salvo `boleta_sindical` y `otro`, que lo permiten.

**Copias de seguridad**
- Con WAL, copiar solo el `.db` puede perder datos: usar `sqlite3 origen.db ".backup destino.db"`. La copia incluye también la carpeta `documentos/`.
- Que exista una restauración probada.

## Comprobaciones

Sobre una copia: `PRAGMA integrity_check;`, `PRAGMA foreign_key_check;` y `EXPLAIN QUERY PLAN` en las consultas dudosas.

## Informe

Ordenar por gravedad. Cada hallazgo lleva:

- **Gravedad**: crítica (importes erróneos, pérdida o exposición de datos), alta, media o baja.
- **Ubicación**: `archivo:línea`.
- **Qué pasa**: el caso concreto que falla, con datos de entrada y resultado.
- **Arreglo propuesto**: el cambio más chico que lo resuelve.
- **Verificación**: confirmado (se ejecutó o se siguió el código completo) o por confirmar.

Cerrar con lo que se revisó y está bien, y lo que no se pudo revisar. Si no hay hallazgos, decirlo. No modificar código: esperar a que el usuario elija qué arreglar.
