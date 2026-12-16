# Integraciones externas: estado y próximos pasos

Regla: ninguna integración se simula. Mientras una integración no esté conectada, su etapa pide el
documento a mano y lo indica en pantalla. Antes de implementar cada una hay que confirmar con la
clienta los accesos reales y el mecanismo autorizado.

| Integración | Mecanismo previsto | Qué falta para implementarla |
|---|---|---|
| **Correo (recepción de novedades y envío del cierre)** | API de Gmail (OAuth) o IMAP/SMTP según el proveedor de la casilla del estudio | Saber qué proveedor de correo usa el estudio y autorizar una cuenta. Definir cómo se identifica al cliente (remitente, asunto). |
| **Google Drive** | API de Google Drive con una cuenta de servicio o OAuth de la cuenta del estudio | Autorización y estructura de carpetas actual (cliente / año / período). Hoy se guarda el enlace de la carpeta de cada cliente y los documentos se versionan localmente con la misma estructura, listos para sincronizar. |
| **Sistema de liquidación** | API si el proveedor la ofrece; si no, automatización de interfaz con un navegador controlado | **Saber qué software usa la clienta**, si tiene API o importación de novedades por archivo, y qué exporta (resultado por concepto, libro, recibos). Mientras tanto se carga el resultado exportado y se compara igual. |
| **ARCA** | Web services de ARCA con certificado digital donde existan; si no, carga manual | Identificar qué trámites se quieren automatizar (F.931, Libro de Sueldos Digital) y si tienen servicio web habilitado para el estudio. |
| **Sindicatos (SEFA, La Estrella, Camioneros, otros)** | Generación de archivos Excel/TXT con las plantillas que ya usa la clienta; subida al portal cuando sea viable | Recibir las plantillas y una boleta de ejemplo de cada sindicato. Cada sindicato tendrá su propio generador; no se asume un formato universal. |
| **Asistente de IA (ChatGPT de la clienta)** | API de OpenAI | Confirmar cómo está armado su asistente. Los GPT personalizados de ChatGPT no se pueden llamar directamente por API, por lo que habría que replicar sus instrucciones y documentos en un asistente por API (a validar). La IA solo analiza y propone: no modifica ni aprueba nada. |
| **Asistente de operaciones en lenguaje natural** | Modelo de lenguaje con herramientas que consultan el estado y ejecutan solo operaciones permitidas | Se apoya en el motor de etapas actual, que ya impide saltear aprobaciones. Se implementa después de las integraciones principales. |

## Datos que conviene pedir a la clienta

1. Nombre del sistema de liquidación y un archivo exportado de una liquidación real (resultado por
   concepto, libro de sueldos, recibos).
2. Su planilla estándar de novedades y la planilla de trabajo de un cliente tipo.
3. La tabla de códigos de conceptos de un cliente, con la forma de cálculo de cada uno.
4. Plantillas de importación de cada sindicato.
5. Casilla de correo y cuenta de Google Drive que se van a usar.
