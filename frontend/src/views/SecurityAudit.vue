<template>
  <TenonderaShell
    title="Auditoría de seguridad de código"
    subtitle="Revisá fragmentos autorizados mediante la metodología de Cloudflare."
    section="SEGURIDAD / AUDITORÍA"
  >
    <div class="audit-page">
      <section class="intro-panel">
        <div class="intro-text">
          <span class="eyebrow">CLOUDFLARE · SECURITY AUDIT</span>
          <h2>Revisión estática desde el chat</h2>
          <p>Analizá código fuente en un espacio aislado de tus simulaciones. El asistente identifica candidatos, límites de confianza, posibles impactos y verificaciones pendientes.</p>
          <div class="indicators">
            <span class="indicate" :class="{ ready: capabilities?.installed }">
              {{ capabilities?.installed ? '✓ Metodología instalada' : '○ Verificando metodología' }}
            </span>
            <span class="indicate neutral">Sin escaneos activos</span>
            <span class="indicate neutral">Resultados preliminares</span>
          </div>
        </div>
        <div class="badge-icon" aria-hidden="true">⛨</div>
      </section>

      <div class="columns">
        <section class="editor-panel" aria-label="Preparación de la auditoría">
          <h3>Preparar revisión</h3>
          <p class="section-help">Podés pedir una auditoría directamente en español. Para analizar vulnerabilidades, pegá el código a revisar; no se descargan repositorios ni se ejecuta ningún archivo.</p>

          <label for="audit-prompt">¿Qué querés revisar?</label>
          <textarea
            id="audit-prompt"
            v-model="prompt"
            rows="3"
            maxlength="1200"
            placeholder="Ej.: Auditá las validaciones de acceso, autenticación e inyección de este código."
            :disabled="busy"
          ></textarea>
          <span class="counter">{{ prompt.length }} / 1200</span>

          <label for="audit-source">Código fuente autorizado <small>(opcional para orientación)</small></label>
          <textarea
            id="audit-source"
            v-model="source"
            class="code-input"
            rows="13"
            maxlength="12000"
            spellcheck="false"
            placeholder="# Pegá aquí un fragmento de código para su revisión estática. No incluyas secretos, contraseñas ni datos personales."
            :disabled="busy"
          ></textarea>
          <span class="counter">{{ source.length }} / 12000</span>

          <label class="consent-check" for="consent-audit">
            <input id="consent-audit" type="checkbox" v-model="confirmed" :disabled="busy" />
            <span>Confirmo que tengo permiso para revisar este código, que eliminé secretos y datos personales y que autorizo su procesamiento por el modelo configurado.</span>
          </label>
          <p class="privacy-info" role="note">
            {{ capabilities?.external_model
              ? 'El modelo configurado es externo: el contenido pegado se enviará al proveedor de IA.'
              : 'Se usará el modelo configurado. Comprobá que no pegues información confidencial antes de enviar.' }}
            El historial de esta página no se guarda en el servidor.
          </p>

          <p v-if="error" class="error-msg" role="alert">{{ error }}</p>
          <button class="submit" type="button" :disabled="busy || !confirmed || prompt.trim().length < 4 || !capabilities?.installed" @click="runAudit">
            {{ busy ? 'Analizando el fragmento…' : '⛨ Solicitar auditoría' }}
          </button>
        </section>

        <section class="chat-panel" aria-label="Resultados de auditoría">
          <div class="chat-header">
            <div>
              <span class="eyebrow">RESULTADOS Y EVIDENCIAS</span>
              <h3>Asistente de auditoría</h3>
              <p>Basado en Cloudflare Security Audit · Respuestas en español</p>
            </div>
            <button v-if="lastAnswer" class="download" type="button" @click="downloadReport">Exportar .md</button>
          </div>
          <div v-if="!messages.length" class="empty-chat">
            <div class="empty-icon">▤</div>
            <strong>Preparado para revisar tu código</strong>
            <p>Ingresá una solicitud y un fragmento autorizado. La revisión identificará hipótesis sustentadas y te indicará qué pruebas independientes faltan.</p>
            <div class="suggestions">
              <button type="button" @click="prompt = 'Auditá controles de autenticación, autorización y aislamiento de datos de este código.'">Autenticación e IAM</button>
              <button type="button" @click="prompt = 'Buscá posibles vulnerabilidades de inyección, validación de entrada y manejo de errores.'">AppSec</button>
              <button type="button" @click="prompt = 'Revisá riesgos de prompt injection, acceso a herramientas y tratamiento de respuestas del LLM.'">Seguridad de IA</button>
            </div>
          </div>
          <div v-else class="chat-list" aria-live="polite">
            <div v-for="(entry,index) in messages" :key="index" :class="['chat-bubble', entry.role]">
              <span class="sender">{{ entry.role === 'user' ? 'Tu solicitud' : 'Revisor Cloudflare' }}</span>
              <p>{{ entry.text }}</p>
            </div>
          </div>
          <div class="chat-foot">
            <strong>Importante:</strong> un resultado generado por IA no equivale a una vulnerabilidad confirmada. La metodología original exige evidencia trazable, validadores e independencia del verificador.
          </div>
        </section>
      </div>
    </div>
  </TenonderaShell>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import TenonderaShell from '../components/TenonderaShell.vue'
import service from '../api'

const capabilities = ref(null)
const prompt = ref('Auditá este código con la metodología de Cloudflare. Identificá riesgos, evidencias y validaciones pendientes.')
const source = ref('')
const confirmed = ref(false)
const error = ref('')
const busy = ref(false)
const messages = ref([])
const lastAnswer = computed(() => [...messages.value].reverse().find(item => item.role === 'assistant')?.text || '')

onMounted(async () => {
  try {
    const result = await service.get('/api/security-audit/capabilities')
    capabilities.value = result.data
    if (!result.data?.installed) error.value = 'La metodología Cloudflare no está disponible en este servidor.'
  } catch (err) {
    error.value = err.message || 'No se pudo verificar el módulo de auditoría.'
  }
})

async function runAudit() {
  if (busy.value || !confirmed.value || prompt.value.trim().length < 4 || !capabilities.value?.installed) return
  busy.value = true
  error.value = ''
  try {
    const result = await service.post('/api/security-audit/chat', {
      prompt: prompt.value,
      source: source.value,
      confirmed_source_authorization: true
    })
    messages.value.push({ role: 'user', text: prompt.value })
    messages.value.push({ role: 'assistant', text: result.data.answer })
    if (messages.value.length > 12) messages.value.splice(0, messages.value.length - 12)
    source.value = ''
    confirmed.value = false
  } catch (err) {
    error.value = err.message || 'La revisión no pudo completarse.'
  } finally {
    busy.value = false
  }
}

function downloadReport() {
  const content = '# Revisión estática de código — Tenonderã\n\n'
    + 'Metodología: Cloudflare security-audit\n\n'
    + 'Estado: análisis orientativo; sin verificación independiente ni ejecución de pruebas\n\n'
    + lastAnswer.value
  const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'tenondera-auditoria-estatica.md'
  link.click()
  URL.revokeObjectURL(url)
}
</script>

<style scoped>
.audit-page{display:grid;gap:24px;color:#143653}
.intro-panel{background:#fff;border:1px solid #e0edf5;border-radius:20px;padding:30px 34px;display:flex;justify-content:space-between;gap:20px;box-shadow:0 8px 24px #2447680a}
.eyebrow{font-size:11px;font-weight:800;letter-spacing:.13em;color:#078e9e}
.intro-panel h2{font-size:clamp(22px,2.5vw,30px);margin:12px 0;letter-spacing:-.035em;color:#122d51}
.intro-panel p{font-size:13px;line-height:1.65;max-width:740px;color:#5c7790}
.badge-icon{font-size:75px;min-width:96px;align-self:center;text-align:center;color:#079aab}
.indicators{display:flex;gap:8px;flex-wrap:wrap;margin-top:17px}
.indicate{border-radius:100px;padding:6px 10px;font-size:11px;background:#fff1e6;color:#975b23}
.indicate.ready{background:#e5f7ee;color:#176a48}.indicate.neutral{background:#f1f6fa;color:#527189}
.columns{display:grid;grid-template-columns:minmax(300px,.95fr) minmax(330px,1.2fr);gap:20px;align-items:start}
.editor-panel,.chat-panel{background:#fff;border:1px solid #dfeaf3;border-radius:17px;box-shadow:0 8px 30px #1837570b}
.editor-panel{padding:25px}.editor-panel h3,.chat-header h3{font-size:20px;margin:0 0 10px;letter-spacing:-.03em}
.section-help{font-size:12px;line-height:1.6;color:#637b90;margin:0 0 18px}
.editor-panel label:not(.consent-check){display:block;font-size:12px;font-weight:800;margin:20px 0 8px}
.editor-panel label small{font-weight:500;color:#8094a4}
.editor-panel textarea{display:block;width:100%;border:1px solid #d2e1eb;background:#f9fcff;border-radius:10px;font:inherit;font-size:13px;line-height:1.55;padding:12px;resize:vertical;color:#143653;outline:none;min-width:0}
.editor-panel textarea:focus{border-color:#0c9eb2;box-shadow:0 0 0 3px #03a3b31c}
.editor-panel textarea.code-input{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12px}
.counter{text-align:right;display:block;font-size:10px;margin-top:5px;color:#8ba1b1}
.consent-check{display:flex;align-items:flex-start;gap:9px;margin-top:20px;font-size:11px;line-height:1.6;color:#2d5066;cursor:pointer}.consent-check input{margin-top:2px;accent-color:#088ca9;min-width:16px;min-height:16px}
.privacy-info{font-size:11px;line-height:1.6;color:#698193;margin:11px 0}
.submit{width:100%;border:0;border-radius:10px;padding:14px 18px;background:linear-gradient(110deg,#086eb5,#049caa);color:white;font-weight:800;font-size:13px;cursor:pointer;margin-top:10px}.submit:disabled{opacity:.5;cursor:not-allowed}
.error-msg{color:#a02739;background:#fff1f2;border-radius:8px;padding:10px;font-size:12px;margin:8px 0}
.chat-panel{min-height:680px;display:flex;flex-direction:column;overflow:hidden}.chat-header{padding:22px 24px;border-bottom:1px solid #e3edf4;display:flex;align-items:center;justify-content:space-between;gap:12px}.chat-header p{color:#718a9d;font-size:11px;margin:0}.chat-header h3{margin:6px 0}.download{white-space:nowrap;border:1px solid #cbdfe9;background:#f5fbfd;padding:9px 11px;border-radius:8px;font-size:11px;color:#075d79;cursor:pointer;font-weight:800}
.empty-chat{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:28px 26px}.empty-icon{font-size:55px;color:#0fa3b2;margin-bottom:16px}.empty-chat strong{font-size:18px}.empty-chat p{font-size:12px;line-height:1.75;color:#6c869b;max-width:460px;margin:12px 0 18px}
.suggestions{display:flex;gap:7px;flex-wrap:wrap;justify-content:center}.suggestions button{border:1px solid #daeaf1;background:#f9fcfd;color:#1c6680;border-radius:100px;padding:7px 10px;font-size:11px;cursor:pointer}
.chat-list{padding:24px;display:grid;gap:20px;max-height:590px;overflow:auto;align-content:start}.chat-bubble{display:grid;gap:8px;max-width:95%;border-radius:13px;padding:14px 17px;font-size:12px;line-height:1.75}.chat-bubble p{white-space:pre-wrap;overflow-wrap:anywhere;margin:0}.chat-bubble.user{background:#eff8fb;justify-self:end}.chat-bubble.assistant{background:#f5f7fa;border:1px solid #e5edf3}.sender{font-weight:800;color:#176b82;font-size:10px;letter-spacing:.04em}
.chat-foot{border-top:1px solid #e7eef4;padding:17px 24px;background:#fbfcfd;color:#6b8497;font-size:11px;line-height:1.65;margin-top:auto}
@media(max-width:1100px){.columns{grid-template-columns:1fr}.chat-panel{min-height:360px}}
@media(max-width:640px){.intro-panel{padding:22px;flex-direction:column}.badge-icon{display:none}.editor-panel{padding:18px}.chat-header{padding:17px}.chat-list{padding:15px}.intro-panel h2{font-size:23px}}
</style>
