# Cloudflare security-audit en Tenonderã

- Skill original MIT: https://github.com/cloudflare/security-audit-skill
- Commit fijado: c1c8a8c1471069fb0e188eeaff69b8e8db6564a8
- Interfaz de chat: /auditoria (visible solo para administradores)
- API: GET /api/security-audit/capabilities, POST /api/security-audit/chat
- Sin escaneos de URL, fetch de repositorios, subprocess ni ejecución del código recibido.
- El usuario proporciona código autorizado, confirma su procesamiento mediante el modelo configurado y recibe una **revisión estática orientativa**. No se persisten ni los fragmentos ni la respuesta del auditor.
- El código puede procesarse por el proveedor externo configurado. La pantalla informa de este hecho, sin asumir que Getangiru está activo.
- El backend aplica sesión, CSRF, rol administrador, tamaño máximo del mensaje/fuente y límite de una revisión simultánea. Otros perfiles reciben HTTP 403.
- Los 20 archivos originales se incorporan inalterados en `security-audit/`; los validadores oficiales corren en CI.
- `confirmado` exige verificación independiente según Cloudflare. El módulo NO declara seis fases completas ni hace pentests activos.
- La ruta se integra al chat propio de auditoría y no sustituye el flujo de simulaciones, la gestión de hallazgos de Ñandutest ni las autorizaciones existentes.
