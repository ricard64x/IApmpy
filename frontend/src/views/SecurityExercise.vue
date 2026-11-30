<template>
  <TenonderaShell
    title="Simulación y pruebas de seguridad"
    subtitle="Modelá amenazas con Getangiru, vinculá una tarea autorizada de Ñandutest y consolidá las evidencias."
    section="SIMULACIÓN / CIBERSEGURIDAD"
  >
    <div class="security-exercise">
      <section class="hero">
        <div>
          <span class="kicker">TENONDERÃ · GETANGIRU · ÑANDUTEST</span>
          <h2>Del modelo de amenazas a un informe verificable</h2>
          <p>Empezá con una solicitud en lenguaje natural. La plataforma prepara escenarios simultáneos de análisis; las comprobaciones reales dependen de una autorización vigente y de una tarea previamente configurada en Ñandutest.</p>
          <div class="pills">
            <span>1. Modelo STRIDE</span><span>2. Autorización y alcance</span><span>3. Evidencias Ñandutest</span><span>4. Informe</span>
          </div>
        </div>
      </section>
      <ResearchApprovals v-if="isAdmin" @changed="refreshCapabilities" />
      <section class="voice-console" aria-label="Órdenes de voz para seguridad">
        <div class="voice-head">
          <div><span class="kicker">🎙️ CONTROL POR VOZ</span><h3>Indicá la orden en español</h3>
            <p>Ejemplos: «iniciar revisión», «consultar evidencias», «generar informe» o «preparar dominio procesa.com.py».</p></div>
          <button type="button" class="outline" :disabled="voiceListening" @click="startVoice">
            {{ voiceListening ? 'Escuchando…' : '🎤 Hablar' }}
          </button>
        </div>
        <div class="voice-input-row">
          <input v-model="voiceTranscript" placeholder="También podés escribir aquí la orden" :disabled="voiceListening" @keydown.enter.prevent="processVoiceCommand" />
          <button type="button" class="outline" :disabled="working || !voiceTranscript.trim()" @click="processVoiceCommand">Ejecutar orden</button>
        </div>
        <p class="voice-note" role="status">{{ voiceNotice || 'La autorización del administrador sigue siendo obligatoria. El audio no se almacena en Tenonderã.' }}</p>
      </section>
      <div class="layout">
        <section class="editor">
          <h3>Solicitud desde la simulación</h3>
          <p class="permission-help">Tenonderã crea la tarea, coordina una comprobación HTTPS pasiva según el alcance y registra las evidencias en Ñandutest. Getangiru reutiliza métricas reales para priorizar futuros análisis.</p>
          <template v-if="isResearcher">
            <label for="researcher-mandate">Autorización vigente del administrador</label>
            <select id="researcher-mandate" v-model="selectedGrantId" class="mandate-select" @change="applySelectedGrant">
              <option value="">Seleccioná un objetivo autorizado</option>
              <option v-for="grant in activeGrants" :key="grant.id" :value="grant.id">
                {{ grant.target }} · Ñandutest #{{ grant.task_id }} · {{ grant.allow_passive ? 'comprobación pasiva permitida' : 'solo modelado' }}
              </option>
            </select>
            <p class="permission-help" v-if="!activeGrants.length">El administrador todavía no te asignó un objetivo. Solicitá su aprobación en el panel de usuarios.</p>
            <p v-else class="permission-help">Tu autorización cubre el alcance asignado. No necesitás otro ticket ni confirmaciones adicionales para estas fases.</p>
          </template>
          <label for="scope-target">Dominio exacto del objetivo</label>
          <input id="scope-target" v-model.trim="target" placeholder="empresa-autorizada.com" autocomplete="off" :readonly="isResearcher" :disabled="working" />
          <label for="objective">¿Qué querés evaluar?</label>
          <textarea id="objective" v-model="objective" rows="5" maxlength="1200" :disabled="working" placeholder="Ej.: Modelar las amenazas a la plataforma de pagos y ejecutar una prueba de intrusión autorizada, con controles de autenticación, API, perímetro y resiliencia."></textarea>
          <small>{{ objective.length }} / 1200 caracteres</small>
          <div v-if="isAdmin" class="input-row">
            <div><label for="task-id">Tarea de Ñandutest</label>
              <p class="permission-help" id="task-id">Automática. Tenonderã la creará al iniciar el ejercicio; no necesitás un ID manual.</p></div>
            <div><label for="scope-note">Autorización</label>
              <p id="scope-note" class="permission-help">Administrador: mandato único. No se necesita otro ticket para generar el expediente.</p></div>
          </div>
          <p v-if="isResearcher && selectedGrantId" class="permission-help">Tarea Ñandutest #{{ taskID }} · Se mantiene el alcance del administrador.</p>
          <label for="project-id">Proyecto Tenonderã <em>(opcional)</em></label>
          <input id="project-id" v-model.trim="projectID" placeholder="proj_…" :readonly="isResearcher" :disabled="working" />
          <label class="check"><input type="checkbox" v-model="consentContext" :disabled="working"/><span>Autorizo consultar el contexto limitado del grafo o memoria de Getangiru para este objetivo.</span></label>
          <button type="button" class="primary" :disabled="working || (isResearcher && !selectedGrantId) || !target.trim() || objective.trim().length < 10" @click="createCase">
            {{ working ? 'Procesando…' : 'Generar modelo de amenazas' }}
          </button>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <div class="constraints">
            <strong>Controles obligatorios</strong>
            <p>Una autorización del administrador habilita al investigador para todas las fases de modelado y revisión de ese objetivo, sin tickets ni confirmaciones reiteradas. Ñandutest mantiene el control técnico del alcance y de la frecuencia de las comprobaciones reales. No se ejecutan vectores intrusivos ni de saturación.</p>
          </div>
          <div class="saved" v-if="history.length">
            <strong>Expedientes anteriores</strong>
            <button v-for="c in history.slice(0, 6)" :key="c.id" type="button" @click="selected=c;error=''" class="saved-item">
              <span>{{ c.target }}</span><small>{{ c.state }} · {{ c.id }}</small>
            </button>
          </div>
        </section>
        <section class="results">
          <div class="results-top">
            <div>
              <span class="kicker">EXPEDIENTE Y EVIDENCIAS</span>
              <h3>{{ selected ? selected.target : 'Sin expediente iniciado' }}</h3>
              <p>{{ selected ? 'Modelo generado y registrado. Las comprobaciones reales se consultan desde Ñandutest.' : 'Generá un modelo de amenazas para visualizar los vectores y las verificaciones.' }}</p>
            </div>
            <button v-if="selected" type="button" class="export" @click="downloadReport">Exportar reporte</button>
          </div>
          <div v-if="!selected" class="empty">
            <div class="empty-icon">⛨</div>
            <strong>Modelado de amenazas previo al pentest</strong>
            <p>Se mostrarán cinco familias de riesgos y cuatro perspectivas de análisis. Solo los resultados observados en Ñandutest se identificarán como comprobaciones reales.</p>
          </div>
          <template v-else>
            <div class="stat-grid">
              <article><span>Motor del modelo</span><strong>{{ selected.threat_model.context.engine.replaceAll('_',' ') }}</strong></article>
              <article><span>Vectores propuestos</span><strong>{{ selected.threat_model.vectors.length }}</strong></article>
              <article><span>Pruebas activas completadas</span><strong>0</strong></article>
              <article><span>Estado de vinculación</span><strong>{{ bridgeStatus }}</strong></article>
            </div>
            <div class="section-title">
              <h4>Matriz de amenazas · hipótesis</h4><span>2 análisis paralelos como máximo</span>
            </div>
            <div class="vector-list">
              <article v-for="v in selected.threat_model.vectors" :key="v.id" class="vector">
                <div class="vector-head"><strong>{{ v.label }}</strong><span>Por verificar</span></div>
                <p>{{ v.hypothesis }}</p>
                <small>STRIDE: {{ v.stride }} · Perspectiva {{ v.perspective }} · Sin test real</small>
              </article>
            </div>
            <div class="section-title"><h4>Resultados reales · Ñandutest</h4></div>
            <div class="real">
              <p v-if="!selected.task_id">Este expediente no tiene una tarea técnica. Creá una nueva revisión desde Tenonderã para aprovisionarla automáticamente.</p>
              <template v-else>
                <p>ID de tarea: <strong>#{{ selected.task_id }}</strong> · Dominio: <strong>{{ selected.target }}</strong></p>
                <p>Estado de autorización: <strong>{{ selected.ndt_status.authorization_status || 'Sin consultar' }}</strong></p>
                <p>Comprobaciones observadas: <strong>{{ selected.ndt_status.checks?.length || 0 }}</strong> · Hallazgos confirmados declarados: <strong>{{ selected.ndt_status.confirmed_findings_count ?? 'Sin consultar' }}</strong></p>
                <p v-if="selected.check_result.outcome">Último intento: <strong>{{ selected.check_result.outcome }}</strong> · modo {{ selected.check_result.mode }}</p>
                <div class="run-controls">
                  <button type="button" class="outline" :disabled="working || !capabilities?.nandutest_bridge_configured" @click="refreshEvidence">
                    Consultar autorización y evidencias
                  </button>
                  <button type="button" class="primary" :disabled="working || !selected.ndt_status.approved || !capabilities?.nandutest_bridge_configured || !canCheckSelected" @click="runPassiveCheck">
                    Ejecutar comprobación dentro de la autorización
                  </button>
                </div>
                <p v-if="!capabilities?.nandutest_bridge_configured" class="hint">La conexión firmada entre las dos plataformas aún requiere configuración para obtener evidencias.</p>
              </template>
            </div>
            <div class="report-note">El reporte separa amenazas modeladas, evaluaciones analíticas y resultados realmente registrados. Un resultado correcto de HTTPS no confirma ni descarta vulnerabilidades de otros vectores. Las métricas históricas alimentan Getangiru sin reentrenar automáticamente el modelo.</div>
            <div class="security-metrics" v-if="selected && metrics"><strong>Telemetría de seguridad</strong><p>{{ metrics.passive_observations }} observaciones HTTPS pasivas · {{ metrics.availability_errors }} errores de disponibilidad · Datos históricos, no hallazgos confirmados</p></div>
          </template>
        </section>
      </div>
    </div>
  </TenonderaShell>
</template>

<script setup>
import { onMounted, onUnmounted, ref, computed } from 'vue'
import { activeUser } from '../api/auth'
import ResearchApprovals from '../components/ResearchApprovals.vue'
import { useRoute } from 'vue-router'
import service from '../api'
import TenonderaShell from '../components/TenonderaShell.vue'

const route = useRoute()
const isAdmin = computed(() => activeUser.value?.role === 'administrator')
const isResearcher = computed(() => activeUser.value?.role === 'researcher')
const selectedGrantId = ref('')
const activeGrants = computed(() => capabilities.value?.researcher_grants || [])
const canCheckSelected = computed(() => isAdmin.value || activeGrants.value.some(grant =>
  grant.target === selected.value?.target && grant.task_id === selected.value?.task_id &&
  (grant.project_id || null) === (selected.value?.project_id || null) && grant.allow_passive && grant.active
))
const target = ref('')
const objective = ref('Solicito un pentest autorizado de este objetivo. Primero modelar amenazas y priorizar los vectores de autenticación, APIs, exposición, datos y continuidad. Mostrar únicamente resultados verificables.')
const projectID = ref(typeof route.query.proyecto === 'string' ? route.query.proyecto : '')
const taskID = ref('')
const consentContext = ref(false)
const selected = ref(null)
const capabilities = ref(null)
const error = ref('')
const working = ref(false)
const history = ref([])
const bridgeStatus = computed(() => !selected.value?.task_id ? 'Sin vincular' : selected.value.ndt_status.approved ? 'Autorizada' : 'Pendiente')
const metrics = ref(null)
const voiceTranscript = ref('')
const voiceListening = ref(false)
const voiceNotice = ref('')
let recognition = null

function startVoice() {
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition
  if (!Speech) {
    voiceNotice.value = 'Este navegador no admite reconocimiento de voz. Escribí la orden para continuar.'
    return
  }
  if (voiceListening.value) return
  recognition = new Speech()
  recognition.lang = 'es-PY'
  recognition.continuous = false
  recognition.interimResults = false
  recognition.onresult = event => {
    const message = event.results?.[0]?.[0]?.transcript || ''
    voiceTranscript.value = message.slice(0, 500)
    processVoiceCommand()
  }
  recognition.onerror = () => { voiceNotice.value = 'No fue posible reconocer la voz. También podés escribir la orden.' }
  recognition.onend = () => { voiceListening.value = false }
  try { recognition.start(); voiceListening.value = true; voiceNotice.value = 'Escuchando…' }
  catch (_) { voiceListening.value = false; voiceNotice.value = 'No se pudo iniciar el micrófono.' }
}
onUnmounted(() => { try { recognition?.abort() } catch (_) { /* audio is not persisted */ } })

function processVoiceCommand() {
  const spoken = voiceTranscript.value.trim().toLocaleLowerCase('es-PY').replace(/\s+punto\s+/g, '.')
  if (!spoken || working.value) return
  const extracted = spoken.match(/(?:dominio|objetivo|sobre|para|con)\s+([a-z0-9][a-z0-9.-]+\.[a-z]{2,})/i)
  if (extracted) {
    if (isAdmin.value) {
      target.value = extracted[1].replace(/\.$/, '').toLowerCase()
      voiceNotice.value = 'Dominio cargado: ' + target.value + '. Revisá el alcance y pulsá Generar modelo de amenazas para autorizar la ejecución pasiva.'
    } else {
      const grant = activeGrants.value.find(item => item.id === selectedGrantId.value)
      const requested = extracted[1].replace(/\.$/, '').toLowerCase()
      if (!grant || grant.target !== requested) {
        voiceNotice.value = 'El objetivo solicitado por voz no está incluido en la autorización vigente.'
      } else if (/probar|hacer una prueba|iniciar|evaluar|ejecutar/.test(spoken)) {
        voiceNotice.value = 'Iniciando el ejercicio del dominio autorizado mediante la orden de voz.'
        createCase()
      } else {
        voiceNotice.value = 'Objetivo reconocido y autorizado. Decí «iniciar revisión» para continuar.'
      }
    }
  } else if (/iniciar|comenzar|ejecutar|revisar|evaluar|probar|hacer una prueba/.test(spoken)) {
    if (!isAdmin.value && !selectedGrantId.value) {
      voiceNotice.value = 'Primero seleccioná una autorización vigente del administrador.'
    } else if (!target.value || objective.value.length < 10) {
      voiceNotice.value = 'Seleccioná un objetivo y describí la prueba antes de ejecutarla.'
    } else {
      voiceNotice.value = 'Orden autorizada: preparando modelo, revisión pasiva y auditoría.'
      createCase()
    }
  } else if (/consultar|actualizar|evidencias|estado/.test(spoken)) {
    voiceNotice.value = selected.value ? 'Consultando evidencias autorizadas de Ñandutest.' : 'Seleccioná un expediente para consultar evidencias.'
    if (selected.value) refreshEvidence()
  } else if (/informe|reporte|exportar|descargar/.test(spoken)) {
    voiceNotice.value = selected.value ? 'Preparando el informe disponible.' : 'Generá o elegí un expediente antes de solicitar un informe.'
    if (selected.value) downloadReport()
  } else {
    voiceNotice.value = 'Orden no reconocida. Probá «iniciar revisión», «consultar evidencias» o «generar informe».'
  }
}

async function loadMetrics() {
  if (!selected.value?.target) { metrics.value = null; return }
  try {
    const response = await service.get('/api/security-exercises/metrics?target=' + encodeURIComponent(selected.value.target))
    metrics.value = response.data || null
  } catch (_) { metrics.value = null }
}

function applySelectedGrant() {
  const grant = activeGrants.value.find(item => item.id === selectedGrantId.value)
  if (!grant) {
    target.value = ''
    taskID.value = ''
    projectID.value = ''
    return
  }
  target.value = grant.target
  taskID.value = String(grant.task_id)
  projectID.value = grant.project_id || ''
}

async function refreshCapabilities() {
  const response = await service.get('/api/security-exercises/capabilities')
  capabilities.value = response.data
  if (isResearcher.value && activeGrants.value.length) {
    if (!activeGrants.value.some(g => g.id === selectedGrantId.value)) selectedGrantId.value = activeGrants.value[0].id
    applySelectedGrant()
  }
}

async function loadCases() {
  try {
    const response = await service.get('/api/security-exercises/cases')
    history.value = response.data || []
  } catch (e) { error.value = e.message || 'No se pudo consultar el historial.' }
}
onMounted(async () => {
  try {
    await refreshCapabilities()
    await loadCases()
  } catch (e) { error.value = e.message || 'Módulo de seguridad no disponible.' }
})
async function createCase() {
  if (working.value) return
  working.value = true
  error.value = ''
  try {
    const response = await service.post('/api/security-exercises/cases', {
      target: target.value.trim().toLowerCase(), objective: objective.value.trim(),
      project_id: projectID.value.trim() || null,
      task_id: taskID.value ? Number(taskID.value) : null,
      approval_ticket: '',
      getangiru_consent: consentContext.value,
    })
    selected.value = response.data
    await loadCases()
    await loadMetrics()
  } catch (e) { error.value = e.message || 'No se pudo modelar el objetivo.' }
  finally { working.value = false }
}
async function refreshEvidence() {
  if (!selected.value || working.value) return
  working.value = true
  error.value = ''
  try {
    const response = await service.post('/api/security-exercises/cases/' + encodeURIComponent(selected.value.id) + '/refresh', {})
    selected.value = response.data
    await loadCases()
    await loadMetrics()
  } catch (e) { error.value = e.message || 'No se pudo consultar Ñandutest.' }
  finally { working.value = false }
}
async function runPassiveCheck() {
  if (!selected.value?.ndt_status.approved || working.value) return
  // The administrator's existing mandate is sufficient; no repeated prompts.
  working.value = true
  error.value = ''
  try {
    const response = await service.post('/api/security-exercises/cases/' + encodeURIComponent(selected.value.id) + '/check', {})
    selected.value = response.data
    await loadCases()
    await loadMetrics()
  } catch (e) { error.value = e.message || 'Ñandutest no pudo realizar la comprobación.' }
  finally { working.value = false }
}
function downloadReport() {
  if (!selected.value) return
  window.open('/api/security-exercises/cases/' + encodeURIComponent(selected.value.id) + '/report', '_blank', 'noopener,noreferrer')
}
</script>

<style scoped>
.security-exercise{display:grid;gap:22px}
.hero{background:#fff;border:1px solid #dfebf3;border-radius:18px;padding:28px 30px;box-shadow:0 7px 25px #14304d0a}
.kicker{font-size:10px;color:#0d91a4;letter-spacing:.13em;font-weight:850}
.hero h2{font-size:clamp(21px,2.5vw,30px);letter-spacing:-.045em;margin:10px 0;color:#103359}
.hero p{max-width:820px;font-size:13px;line-height:1.65;color:#607b91}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin-top:17px}
.pills span{border-radius:50px;background:#eaf5fa;color:#1e6980;font-size:11px;padding:7px 10px}
.layout{display:grid;grid-template-columns:minmax(315px,.88fr) minmax(340px,1.2fr);gap:20px;align-items:start}
.editor,.results{border:1px solid #dfeaf3;background:#fff;border-radius:16px;box-shadow:0 8px 26px #173b570c;min-width:0}
.editor{padding:24px}.editor h3{font-size:19px;margin:0 0 15px}.editor label:not(.check){display:block;font-size:12px;font-weight:780;margin:17px 0 7px}
.editor input:not([type=checkbox]),.editor textarea,.editor select{width:100%;border:1px solid #cedfe9;border-radius:9px;padding:11px 12px;font:inherit;font-size:12px;line-height:1.55;color:#16405b;background:#fbfdff;outline:none;min-width:0}
.editor input:focus,.editor textarea:focus,.editor select:focus{border-color:#0596b0}.editor textarea{resize:vertical}
.editor small,.editor em{font-size:10px;color:#7890a3;font-style:normal}
.input-row{display:grid;grid-template-columns:1fr 1.3fr;gap:10px}
.permission-help{font-size:11px;line-height:1.55;color:#4a778b;background:#f2f8fb;border-radius:9px;padding:10px;margin:10px 0}
.mandate-select{width:100%;border:1px solid #cde1ea;border-radius:9px;padding:11px;color:#1b536d;background:#f7fbfd;font-size:12px}
.check{display:flex;gap:9px;font-size:11px;color:#476a83;line-height:1.55;margin-top:15px;align-items:flex-start}
.check input{margin-top:2px;min-width:17px;min-height:17px;accent-color:#058fb0}
.primary,.outline,.export{border-radius:9px;border:0;background:#057aa7;color:white;font-weight:780;padding:12px 13px;font-size:12px;cursor:pointer}
.primary:disabled,.outline:disabled{opacity:.42;cursor:not-allowed}.editor>.primary{width:100%;margin-top:18px}
.outline,.export{background:#f5fafc;border:1px solid #cbe2ed;color:#0b708b}
.error{background:#fff0f2;border-radius:9px;padding:11px;color:#a5283b;font-size:12px;line-height:1.5;margin-top:14px}
.constraints{background:#f6f9fd;border:1px solid #e3edf3;border-radius:10px;padding:15px;margin-top:18px}
.constraints strong{font-size:12px;color:#194c69}.constraints p{font-size:11px;line-height:1.7;color:#678092;margin:7px 0 0}
.saved{border-top:1px solid #e3eaf1;margin-top:20px;padding-top:16px;display:grid;gap:7px}.saved>strong{font-size:12px;margin-bottom:6px}.saved-item{background:#fafcfe;border:1px solid #e6eef4;border-radius:9px;padding:9px 11px;text-align:left;cursor:pointer;color:#175977;font-size:12px;display:grid;gap:4px}.saved-item small{color:#8299ab}
.results-top{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;padding:22px 24px;border-bottom:1px solid #e6edf3}.results-top h3{font-size:19px;margin:7px 0}.results-top p{font-size:11px;color:#648297;line-height:1.55}
.empty{min-height:390px;padding:35px;text-align:center;display:flex;flex-direction:column;justify-content:center;align-items:center}.empty-icon{font-size:60px;color:#138fad}.empty strong{font-size:17px}.empty p{font-size:12px;line-height:1.7;max-width:390px;color:#718c9f;margin-top:12px}
.stat-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;padding:22px 24px 10px}.stat-grid article{border:1px solid #e3edf2;background:#f8fbfd;border-radius:10px;padding:12px;display:grid;gap:7px;min-width:0}.stat-grid span{font-size:10px;color:#71869a}.stat-grid strong{font-size:13px;color:#12506c;overflow-wrap:anywhere}
.section-title{padding:20px 24px 8px;display:flex;justify-content:space-between;gap:10px;align-items:center}.section-title h4{margin:0;font-size:14px}.section-title span{font-size:10px;color:#7b92a3}
.vector-list{display:grid;gap:9px;padding:7px 24px}.vector{background:#fcfdff;border:1px solid #e0eaf1;border-radius:10px;padding:12px 14px}.vector-head{display:flex;justify-content:space-between;gap:10px}.vector strong{font-size:12px}.vector-head span{color:#8a6941;background:#fff4e5;padding:3px 7px;border-radius:50px;font-size:10px;white-space:nowrap}.vector p{font-size:11px;color:#5f7a8e;line-height:1.55;margin:8px 0}.vector small{color:#879bad;font-size:10px}
.real{padding:12px 24px 22px}.real p{font-size:12px;line-height:1.7;color:#5f7a8e}.real strong{color:#155274}.run-controls{display:flex;flex-wrap:wrap;gap:8px;margin-top:15px}.hint{color:#96632b!important}.report-note{padding:16px 24px;background:#f1f7fa;border-top:1px solid #e3edf3;font-size:11px;line-height:1.65;color:#58788a}
@media(max-width:1100px){.layout{grid-template-columns:1fr}}
@media(max-width:620px){.hero{padding:20px}.editor{padding:18px}.input-row{grid-template-columns:1fr}.stat-grid{padding:14px;grid-template-columns:1fr 1fr}.results-top{padding:18px}.vector-list{padding:7px 14px}.section-title{padding:17px 14px 7px}.real{padding:12px 14px 20px}.run-controls button{width:100%}}
</style>
<style scoped>
.voice-console{background:#fff;border:1px solid #deebf3;border-radius:17px;padding:18px 22px;display:grid;gap:11px}
.voice-head{display:flex;justify-content:space-between;align-items:center;gap:13px}
.voice-head h3{font-size:17px;margin:5px 0}.voice-head p,.voice-note{font-size:11px;line-height:1.6;color:#648199;margin:4px 0}
.voice-input-row{display:flex;gap:9px}.voice-input-row input{flex:1;min-width:0;border:1px solid #cce0ed;background:#fafdff;padding:10px;border-radius:8px;font:inherit;font-size:12px}
.voice-note{margin:0}.security-metrics{margin:14px 24px;padding:12px;border:1px solid #deebf3;border-radius:10px;font-size:12px}
.security-metrics p{font-size:11px;line-height:1.6;color:#5d7d91}
@media(max-width:650px){.voice-head,.voice-input-row{flex-direction:column;align-items:stretch}.voice-console{padding:15px}}
</style>
