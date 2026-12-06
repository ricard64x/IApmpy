# CTI Expert: importación defensiva (fase 1)

Origen: https://github.com/7onez/cti-expert

API nativa de Tenonderã, exclusiva para administradores autenticados:
- GET /api/cti/capabilities
- POST /api/cti/preview: JSON con un bundle STIX exportado desde CTI Expert, máximo 512 KiB y 1000 objetos. Requiere token CSRF de la sesión.

El resultado es un inventario de tipos de objetos e identificadores únicos, sin verificar los indicadores ni conservar el contenido. No constituye una validación completa de STIX ni una atribución. No se ejecuta el motor upstream ni se realizan conexiones externas. No cambia permisos de Ñandutest. La interfaz gráfica, la persistencia en Getangiru y el motor CTI completo quedan fuera de esta fase.
