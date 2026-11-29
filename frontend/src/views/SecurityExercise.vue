<template>
  <TenonderaShell title="Seguridad autorizada" section="SIMULACIÓN / CIBERSEGURIDAD"
    subtitle="Aprobaciones centralizadas para investigadores, ejercicios y reportes.">
    <div class="exercise">
      <section class="hero">
        <div class="eyebrow">TENONDERÃ · GETANGIRU · ÑANDUTEST</div>
        <h2>El administrador aprueba. Los investigadores ejecutan.</h2>
        <p>Una autorización identifica al investigador, el dominio exacto y los vectores permitidos. El investigador puede crear tantas revisiones como necesite dentro de ese alcance, sin pedir aprobaciones repetidas en Tenonderã.</p>
        <div class="steps"><span>01 · Autorizar</span><span>02 · Modelar amenazas</span><span>03 · Evaluar</span><span>04 · Reportar</span></div>
      </section>

      <section v-if="isAdmin" class="panel grant-panel">
        <div class="panel-header">
          <div><div class="eyebrow">ADMINISTRACIÓN</div><h3>Autorizar investigadores</h3>
            <p>Asigná un alcance una sola vez. Podés revocarlo cuando sea necesario. Un permiso no amplía automáticamente el alcance técnico de Ñandutest.</p></div>
        </div>
        <div class="grant-fields">
          <label>Investigador
            <select v-model="grantUserID"><option value="">Seleccionar usuario</option>
              <option v-for="u in users" :key="u.id" :value="u.id" :disabled="!u.active">{{ u.name }} · {{ roleName(u.role) }}</option>
            </select>
          </label>
          <label>Dominio autorizado
            <input v-model.trim="grantTarget" placeholder="objetivo-autorizado.com" autocomplete="off" />
          </label>
          <label>Tarea Ñandutest (opcional para modelado)
            <input v-model="grantTaskID" type="number" inputmode="numeric" min="1" placeholder="N.º de tarea" />
          </label>
          <label>Proyecto del investigador (opcional)
            <input v-model.trim="grantProjectID" placeholder="proj_..." autocomplete="off" />
          </label>
          <label>Referencia interna (opcional)
            <input v-model.trim="grantReference" placeholder="Campaña o aprobación" maxlength="128" />
          </label>
        </div>
        <div class="scope-title">Vectores permitidos</div>
        <div class="vector-options">
          <label v-for="v in vectorOptions" :key="v.id"><input v-model="grantVectors" type="checkbox" :value="v.id" />{{ v.label }}</label>
        </div>
        <button class="primary" type="button" :disabled="busy || !grantUserID || !grantTarget || !grantVectors.length" @click="createApproval">
          {{ busy ? 'Procesando…' : 'Aprobar investigador y alcance' }}
        </button>
        <p class="muted">Sin cuotas fijas de cantidad de ejercicios. El alcance aprobado se comprueba en el servidor y los controles técnicos de Ñandutest siguen vigentes.</p>
        <div v-if="approvals.length" class="approvals">
          <h4>Autorizaciones registradas</h4>
          <article v-for="a in approvals.slice(0, 30)" :key="a.id">
            <div><strong>{{ labelUser(a.user_id) }}</strong> · {{ a.target }}
              <small>{{ a.active ? 'Vigente' : 'Revocada' }} · {{ a.vectors.join(', ') }}{{ a.task_id ? ' · tarea #' + a.task_id : '' }}</small></div>
            <button v-if="a.active" class="secondary" type="button" :disabled="busy" @click="revokeApproval(a.id)">Revocar</button>
          </article>
          <button v-if="approvals.length === 100" type="button" class="secondary" @click="loadMoreApprovals">Más autorizaciones</button>
        </div>
      </section>

      <div class="main-grid">
        <section class="panel editor">
          <h3>Nuevo ejercicio</h3>
          <p class="muted">Seleccioná uno de tus objetivos autorizados; no podés cambiar el dominio ni la tarea desde esta pantalla.</p>
          <label for="approved-scope">Autorización asignada</label>
          <select id="approved-scope" v-model="approvalID" :disabled="busy">
            <option value="">Seleccionar alcance aprobado</option>
            <option v-for="a in mine" :key="a.id" :value="a.id">{{ a.target }} · {{ a.vectors.join(', ') }}{{ a.task_id ? ' · tarea #' + a.task_id : '' }}</option>
          </select>
          <p v-if="!mine.length" class="notice">Todavía no tenés alcances aprobados. El administrador debe autorizarlos en esta misma sección.</p>
          <label for="exercise-prompt">Solicitud al modelo de amenazas</label>
          <textarea id="exercise-prompt" v-model="objective" rows="6" maxlength="1200" :disabled="busy" placeholder="Revisar autenticación, API y continuidad del objetivo autorizado."></textarea>
          <small>{{ objective.length }}/1200</small>
          <label class="check"><input type="checkbox" v-model="includeContext" :disabled="busy" />Utilizar contexto disponible de Getangiru (opcional)</label>
          <button type="button" class="primary block" :disabled="busy || !approvalID || objective.trim().length < 10" @click="startCase">
            {{ busy ? 'Ejecutando…' : 'Generar modelo de amenazas' }}
          </button>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <div class="notice">
            **Alcance técnico:** Los escenarios son análisis, no cinco pruebas intrusivas. La comprobación real disponible es HTTPS pasiva, siempre condicionada a la tarea y alcance autorizados en Ñandutest. No se permiten objetivos diferentes a los asignados.
          </div>
          <div v-if="history.length" class="saved">
            <h4>Historial de ejercicios</h4>
            <button v-for="item in history" :key="item.id" type="button" :class="['history-item',{picked:selected?.id===item.id}]" @click="selected=item;error=''">
              <strong>{{ item.target }}</strong><small>{{ item.id }} · {{ item.state }}</small>
            </button>
            <button v-if="moreCases" type="button" class="secondary" :disabled="busy" @click="loadCases(false)">Cargar más</button>
          </div>
        </section>

        <section class="panel results">
          <div class="results-heading">
            <div><div class="eyebrow">RESULTADOS Y EVIDENCIAS</div>
              <h3>{{ selected?.target || 'Esperando ejercicio' }}</h3>
              <p class="muted">La evidencia comprobada y las hipótesis se muestran por separado.</p></div>
            <button v-if="selected" type="button" class="secondary" @click="downloadReport">Exportar informe .md</button>
          </div>
          <div v-if="!selected" class="empty"><span>⛨</span><strong>Modelá amenazas antes de evaluar</strong><p>El informe final reunirá el objetivo, las hipótesis autorizadas y los resultados observados desde Ñandutest.</p></div>
          <template v-else>
            <div class="stats">
              <div><small>Familias evaluadas</small><strong>{{ selected.threat_model.vectors.length }}</strong></div>
              <div><small>Motor</small><strong>{{ selected.threat_model.context.engine.replaceAll('_',' ') }}</strong></div>
              <div><small>Pruebas activas</small><strong>0</strong></div>
              <div><small>Tarea Ñandutest</small><strong>{{ selected.task_id || 'Sin vincular' }}</strong></div>
            </div>
            <h4 class="subheading">Matriz de amenazas · hipótesis</h4>
            <div class="vectors">
              <article v-for="v in selected.threat_model.vectors" :key="v.id">
                <div><strong>{{ v.label }}</strong><span>Por verificar</span></div>
                <p>{{ v.hypothesis }}</p><small>STRIDE: {{ v.stride }} · perspectiva {{ v.perspective }} · sin prueba real</small>
              </article>
            </div>
            <h4 class="subheading">Evidencias reales · Ñandutest</h4>
            <div class="real">
              <p v-if="!selected.task_id">La autorización cubre modelado y análisis. Para ejecutar comprobaciones se necesita una tarea de Ñandutest vinculada por el administrador.</p>
              <template v-else>
                <p>Estado técnico: <strong>{{ selected.ndt_status.authorization_status || 'No consultado' }}</strong></p>
                <p>Comprobaciones observadas: <strong>{{ selected.ndt_status.checks?.length || 0 }}</strong> · Hallazgos confirmados declarados: <strong>{{ selected.ndt_status.confirmed_findings_count ?? 'No consultado' }}</strong></p>
                <p v-if="selected.check_result.outcome">Última comprobación: <strong>{{ selected.check_result.outcome }}</strong></p>
                <div class="actions">
                  <button type="button" class="secondary" :disabled="busy || !capabilities?.nandutest_bridge_configured" @click="refreshEvidence">Consultar evidencias</button>
                  <button type="button" class="primary" :disabled="busy || !selected.ndt_status.approved || !capabilities?.nandutest_bridge_configured" @click="runApprovedCheck">Ejecutar comprobación aprobada</button>
                </div>
                <p v-if="!capabilities?.nandutest_bridge_configured" class="muted">El enlace firmado de Ñandutest aún no está disponible en este servidor.</p>
              </template>
            </div>
            <div class="footer">El mandato del administrador se valida antes de cada comprobación. Una autorización revocada bloquea nuevos ejercicios y pruebas, sin borrar el historial.</div>
          </template>
        </section>
      </div>
    </div>
  </TenonderaShell>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { activeUser } from '../api/auth'
import service from '../api'
import TenonderaShell from '../components/TenonderaShell.vue'

const isAdmin = computed(() => activeUser.value?.role === 'administrator')
const vectorOptions = [
  {id:'auth',label:'Autenticación e IAM'}, {id:'api',label:'APIs'},
  {id:'perimeter',label:'Perímetro'}, {id:'data',label:'Datos y privacidad'},
  {id:'resilience',label:'Continuidad y registros'},
]
const users = ref([])
const approvals = ref([])
const approvalID = ref('')
const mine = computed(() => approvals.value.filter(a => a.active && a.user_id === activeUser.value?.id))
const grantUserID = ref('')
const grantTarget = ref('')
const grantTaskID = ref('')
const grantProjectID = ref('')
const grantReference = ref('')
const grantVectors = ref(vectorOptions.map(v => v.id))
const objective = ref('Realizar una revisión de seguridad del objetivo aprobado, modelar amenazas, revisar los vectores permitidos y generar un informe sustentado en evidencias.')
const includeContext = ref(false)
const capabilities = ref(null)
const error = ref('')
const busy = ref(false)
const selected = ref(null)
const history = ref([])
const historyOffset = ref(0)
const moreCases = ref(false)
let approvalOffset = 0

function roleName(role) {
  return ({administrator:'Administrador',researcher:'Investigador',analyst:'Analista'})[role] || role
}
function labelUser(id) {
  return users.value.find(u => u.id === id)?.name || id
}
async function fetchApprovals(reset=true) {
  if (reset) approvalOffset = 0
  const response = await service.get('/api/security-exercises/approvals?offset=' + approvalOffset)
  const batch = response.data || []
  approvals.value = reset ? batch : [...approvals.value, ...batch]
  approvalOffset += batch.length
  if (!mine.value.some(a => a.id === approvalID.value)) approvalID.value = mine.value[0]?.id || ''
}
async function loadMoreApprovals() {
  try { await fetchApprovals(false) } catch(e) { error.value = e.message || 'Error consultando autorizaciones.' }
}
async function loadCases(reset=true) {
  try {
    if (reset) historyOffset.value = 0
    const response = await service.get('/api/security-exercises/cases?offset=' + historyOffset.value)
    const batch = response.data || []
    history.value = reset ? batch : [...history.value, ...batch]
    historyOffset.value += batch.length
    moreCases.value = batch.length === 100
  } catch(e) { error.value = e.message || 'Error al leer expedientes.' }
}
onMounted(async () => {
  try {
    const cap = await service.get('/api/security-exercises/capabilities')
    capabilities.value = cap.data
    if (isAdmin.value) {
      const result = await service.get('/api/auth/users')
      users.value = result.data || []
      grantUserID.value = activeUser.value?.id || ''
    }
    await fetchApprovals()
    await loadCases()
  } catch(e) { error.value = e.message || 'Módulo no disponible.' }
})
async function createApproval() {
  if (!isAdmin.value || busy.value) return
  busy.value = true; error.value = ''
  try {
    await service.post('/api/security-exercises/approvals', {
      user_id:grantUserID.value, target:grantTarget.value,
      task_id:grantTaskID.value ? Number(grantTaskID.value) : null,
      project_id:grantProjectID.value || null,
      vectors:grantVectors.value, reference:grantReference.value,
    })
    await fetchApprovals()
    grantTarget.value = ''; grantTaskID.value = ''; grantProjectID.value = ''; grantReference.value = ''
  } catch(e) { error.value = e.message || 'No se pudo aprobar.' }
  finally { busy.value = false }
}
async function revokeApproval(id) {
  if (!isAdmin.value || busy.value) return
  busy.value = true; error.value = ''
  try {
    await service.post('/api/security-exercises/approvals/' + encodeURIComponent(id) + '/revoke', {})
    await fetchApprovals()
  } catch(e) { error.value = e.message || 'No se pudo revocar.' }
  finally { busy.value = false }
}
async function startCase() {
  if (!approvalID.value || busy.value) return
  busy.value = true; error.value = ''
  try {
    const result = await service.post('/api/security-exercises/cases', {
      approval_id:approvalID.value,
      objective:objective.value.trim(),
      getangiru_consent:includeContext.value,
    })
    selected.value = result.data
    await loadCases()
  } catch(e) { error.value = e.message || 'No se pudo crear el expediente.' }
  finally { busy.value = false }
}
async function refreshEvidence() {
  if (!selected.value || busy.value) return
  busy.value = true; error.value = ''
  try {
    const result = await service.post('/api/security-exercises/cases/' + encodeURIComponent(selected.value.id) + '/refresh', {})
    selected.value = result.data
    await loadCases()
  } catch(e) { error.value = e.message || 'No se pudo consultar Ñandutest.' }
  finally { busy.value = false }
}
async function runApprovedCheck() {
  if (!selected.value?.ndt_status.approved || busy.value) return
  busy.value = true; error.value = ''
  try {
    // Existing administrator mandate, no repeated Tenonderã approval.
    const result = await service.post('/api/security-exercises/cases/' + encodeURIComponent(selected.value.id) + '/check', {})
    selected.value = result.data
    await loadCases()
  } catch(e) { error.value = e.message || 'Comprobación no disponible en el alcance autorizado.' }
  finally { busy.value = false }
}
function downloadReport() {
  if (selected.value) window.open('/api/security-exercises/cases/' + encodeURIComponent(selected.value.id) + '/report', '_blank', 'noopener,noreferrer')
}
</script>

<style scoped>
.exercise{display:grid;gap:20px;color:#123455}.hero,.panel{background:white;border:1px solid #deebf3;border-radius:17px;box-shadow:0 8px 24px #14375a09}.hero{padding:28px 30px}.eyebrow{color:#0c8fa6;font-size:10px;letter-spacing:.13em;font-weight:800}.hero h2{font-size:clamp(22px,3vw,30px);margin:9px 0;letter-spacing:-.045em}.hero p{max-width:850px;color:#658299;font-size:13px;line-height:1.65}.steps{display:flex;gap:8px;flex-wrap:wrap;margin-top:17px}.steps span{background:#e8f6f8;color:#136780;border-radius:99px;padding:8px 11px;font-size:11px}.panel{padding:24px}.panel-header h3,.panel h3{margin:8px 0;font-size:19px}.panel-header p,.muted{font-size:12px;line-height:1.6;color:#648197}.grant-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:15px 0}.grant-fields label,.editor>label:not(.check){display:block;font-size:12px;font-weight:740;margin:10px 0}.grant-fields input,.grant-fields select,.editor select,.editor textarea{width:100%;border:1px solid #d4e2eb;background:#fbfdff;color:#18435f;border-radius:9px;font:inherit;font-size:12px;padding:11px;min-width:0;margin-top:7px}.editor textarea{resize:vertical;line-height:1.6}.scope-title{font-size:12px;font-weight:800;margin:17px 0 9px}.vector-options{display:flex;flex-wrap:wrap;gap:10px}.vector-options label{font-size:11px;display:flex;gap:6px;align-items:center;background:#f5f9fb;padding:8px;border-radius:8px}.primary,.secondary{border-radius:9px;padding:11px 14px;font-size:12px;font-weight:780;cursor:pointer}.primary{background:#087eae;color:#fff;border:0}.secondary{background:#f5fafc;color:#176d89;border:1px solid #cee2ee}.primary:disabled,.secondary:disabled{opacity:.5;cursor:not-allowed}.grant-panel>.primary{margin-top:17px}.approvals{border-top:1px solid #e2edf2;margin-top:14px;padding-top:10px}.approvals h4{font-size:13px}.approvals article{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #eaf0f4;padding:10px 0;font-size:12px;gap:10px}.approvals small{display:block;color:#6f849b;margin-top:5px}.main-grid{display:grid;grid-template-columns:minmax(300px,.85fr) minmax(350px,1.2fr);gap:20px;align-items:start}.editor{display:grid;gap:8px}.editor small{color:#8ba0b1;font-size:10px;text-align:right}.check{font-size:12px;display:flex;gap:10px;align-items:flex-start;color:#597689}.check input{margin-top:3px}.block{width:100%;margin-top:10px}.notice{background:#f2f7fb;border:1px solid #dfebf3;border-radius:9px;padding:13px;font-size:11px;line-height:1.7;color:#5a7b91}.error{border-radius:9px;background:#fff0f2;color:#aa2740;padding:11px;font-size:12px}.saved{margin-top:15px;border-top:1px solid #e2edf2;padding-top:11px}.saved h4,.subheading{font-size:14px}.history-item{background:#fbfdff;border:1px solid #e1edf3;padding:10px;border-radius:9px;text-align:left;width:100%;display:grid;gap:5px;margin:5px 0;cursor:pointer}.history-item.picked{border-color:#1489a7}.history-item small{font-size:10px;text-align:left}.results{padding:0;overflow:hidden}.results-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;padding:22px;border-bottom:1px solid #e2edf3}.results-heading h3{margin-top:8px}.empty{text-align:center;min-height:350px;display:flex;align-items:center;justify-content:center;flex-direction:column;padding:28px;gap:13px}.empty span{font-size:62px;color:#1297a7}.empty p{font-size:12px;line-height:1.6;color:#6b879d}.stats{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;padding:20px}.stats>div{border:1px solid #e0ebf2;border-radius:10px;padding:11px;background:#f8fbfc;display:grid;gap:6px}.stats small{color:#6d8797;font-size:10px}.stats strong{font-size:13px;overflow-wrap:anywhere}.subheading{padding:0 20px}.vectors{padding:4px 20px;display:grid;gap:8px}.vectors article{border:1px solid #e3edf4;border-radius:10px;padding:12px}.vectors article>div{display:flex;justify-content:space-between;gap:10px}.vectors span{background:#fff3e5;color:#9d6b2d;border-radius:99px;padding:4px 8px;font-size:10px}.vectors p{font-size:11px;color:#627d90;line-height:1.5}.vectors small{font-size:10px;color:#8298a7}.real{padding:10px 20px 20px}.real p{color:#607f96;font-size:12px;line-height:1.6}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:15px}.footer{padding:15px 20px;background:#f2f9fa;border-top:1px solid #e1ecf3;color:#557c91;font-size:11px;line-height:1.6}@media(max-width:1100px){.main-grid{grid-template-columns:1fr}}@media(max-width:650px){.hero,.panel{padding:17px}.grant-fields{grid-template-columns:1fr}.results{padding:0}.results-heading{padding:17px}.actions button{width:100%}}
</style>