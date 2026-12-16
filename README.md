# Liquidador Sodium

Plataforma web para automatizar el proceso mensual de liquidación de sueldos de un estudio
(~60 empresas, 1 a 10 empleados cada una). Ejecuta el procedimiento paso a paso, valida cada
resultado y se detiene en los puntos donde hace falta una persona.

**Regla del proyecto:** automatizar todo lo repetitivo sin sacrificar precisión. Cada resultado se
puede verificar, rastrear y aprobar antes de avanzar.

## Qué incluye esta primera versión (fase 1)

| Módulo | Estado |
|---|---|
| Clientes: datos, CUIT, carpeta de Drive (enlace), sistema de liquidación, accesos externos (sin contraseñas), sindicatos, correo de cierre personalizable | ✅ |
| Nómina, tabla de conceptos por cliente y escalas salariales con vigencia (carga manual o importación Excel/CSV) | ✅ |
| Períodos por cliente/año/mes con historial completo | ✅ |
| Documentos versionados por cliente/año/período (nunca se sobrescriben, hash SHA-256, sin duplicados) | ✅ |
| Lectura y validación de la planilla de novedades (Excel, CSV, TXT) con los códigos de cada cliente | ✅ |
| Preliquidación Excel independiente + copia de la planilla de trabajo con la pestaña del período | ✅ |
| Comparación exacta (al centavo) entre el resultado del sistema de liquidación y la preliquidación | ✅ |
| Flujo de 13 etapas con 2 aprobaciones obligatorias, correcciones, pausa/reanudación y recuperación ante cortes | ✅ |
| Panel con estado y progreso por empresa, alertas y registro de auditoría | ✅ |
| Integraciones externas (Gmail, Google Drive, sistema de liquidación, ARCA, sindicatos, ChatGPT) | ⏳ ver [docs/integraciones.md](docs/integraciones.md) |

Las etapas que dependen de una integración todavía no conectada **no se simulan**: la pantalla lo
indica y pide cargar el documento a mano (por ejemplo, el resultado exportado del sistema de
liquidación). Así el flujo de control funciona completo desde hoy.

## Flujo mensual

1. Recepción de novedades (carga de la planilla) →
2. Validación de novedades →
3. Escala salarial (si no tiene vigencia del mes, pide confirmación o actualización) →
4. Preliquidación Excel →
5. Liquidación en el sistema (carga del resultado exportado) →
6. Control sistema vs. preliquidación (cualquier diferencia frena el proceso) →
7. **Aprobación de la liquidación** (obligatoria) →
8. Libro de sueldos → 9. Cargas sociales →
10. **Aprobación de cargas sociales** (obligatoria) →
11. Boletas sindicales (o "no corresponde" con motivo) →
12. Cierre (verifica etapas, aprobaciones y documentación) →
13. Envío al cliente (borrador estandarizado; se registra el envío).

Cargar una nueva versión de un documento reabre su etapa y todas las siguientes. Una corrección
solicitada vuelve a la etapa elegida. Todo queda en el registro de operaciones.

## Instalación local (Windows)

Requiere Python 3.12.

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

Crear el usuario (la contraseña se pide por consola, mínimo 10 caracteres):

```powershell
.venv\Scripts\python scripts\crear_usuario.py flor "Nombre Apellido"
```

Opcional, cargar 7 empresas ficticias en distintas etapas del flujo (también en un servidor con `LIQ_DEMO_SEED=1`):

```powershell
.venv\Scripts\python scripts\demo.py
```

Iniciar la aplicación y abrir http://localhost:8000 :

```powershell
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Los datos (base SQLite y documentos) quedan en `data\`, que no se sube a git porque contiene
información personal y salarial. Se puede cambiar con la variable `LIQ_DATA_DIR`.

Tests:

```powershell
.venv\Scripts\python -m pytest -q
```

## Cómo se calcula la preliquidación

No hay reglas de liquidación escondidas en el código: cada concepto de la tabla del cliente define
su forma de cálculo.

| Forma de cálculo | Importe |
|---|---|
| `basico_escala` | básico de la escala × factor (automático para cada empleado) |
| `dias_basico` / `horas_basico` | básico ÷ divisor × cantidad × factor |
| `valor_unitario` | valor unitario × cantidad × factor |
| `importe_informado` | importe de la novedad × factor |
| `porcentaje_remunerativo` | % sobre el total remunerativo × factor (p. ej. aportes, con factor −1) |
| `informativo` | solo cantidad, sin importe |

El signo lo da el factor (−1 para descuentos). Cada línea se redondea a 2 decimales (mitad hacia
arriba); los totales suman líneas redondeadas. Los importes se manejan con `Decimal`, nunca con
punto flotante.

## Formatos de archivo

* **Novedades:** una fila por novedad con `Legajo`, `Apellido y nombre`, `Código`, `Cantidad`,
  `Desde`, `Hasta`, `Importe`, `Observaciones`. Los encabezados se buscan en las primeras 15 filas y
  aceptan sinónimos; cada cliente puede definir sus propios nombres de columna. Hay una plantilla
  descargable en la aplicación.
* **Resultado del sistema de liquidación:** `Legajo`, `Código`, `Importe` (y opcional `Cantidad`),
  una fila por concepto. El código se compara con el "código sistema" de cada concepto.
* Números en formato argentino (`1.234,56`) o internacional; fechas `dd/mm/aaaa` o fecha de Excel.

## Estructura

```
app/
  models.py          modelo de datos
  workflow.py        etapas, motor del flujo, aprobaciones
  novedades.py       lectura y validación de novedades
  preliquidacion.py  cálculo y Excel de preliquidación
  comparacion.py     control sistema vs. preliquidación
  storage.py         documentos versionados
  importers.py       importación de nómina/conceptos/escalas y plantillas
  web.py             interfaz web
scripts/             crear usuario, datos de demostración
tests/               tests automáticos
docs/                integraciones y próximos pasos
```

## Despliegue en Railway

Proyecto y servicio `Liquidador-Sodium` (workspace del estudio), conectado a este repositorio.
`railway.json` define el comando de inicio. La base y los documentos viven en un volumen montado en
`/data`. Variables del servicio:

| Variable | Valor |
|---|---|
| `LIQ_DATA_DIR` | `/data` (volumen persistente) |
| `LIQ_HTTPS_ONLY` | `1` |
| `LIQ_ADMIN_USER` / `LIQ_ADMIN_PASSWORD` | Solo para crear el primer usuario cuando la base está vacía (mínimo 10 caracteres). Borrar `LIQ_ADMIN_PASSWORD` después del primer ingreso. |
