<template>
  <section class="approval-panel" aria-label="Autorizaciones del administrador">
    <header>
      <div>
        <span class="eyebrow">CONTROL DEL ADMINISTRADOR</span>
        <h3>Investigadores autorizados</h3>
        <p>Una aprobación por investigador, dominio y tarea habilita el trabajo delegado sin pedir confirmaciones en cada etapa.</p>
      </div>
      <button type="button" class="refresh" @click="load" :disabled="busy">Actualizar</button>
    </header>
    <div class="form-grid">
      <div>
        <label for="grant-user">Investigador</label>
        <select id="grant-user" v-model="researcherID" :disabled="busy">
          <option value="">Seleccioná un investigador</option>
          <option v-for="person in researchers" :key="person.id" :value="person.id">{{ person.name }} ({{ person.username }})</option>
        </select>
      </div>
      <div>
        <label for="grant-domain">Dominio exacto autorizado</label>
        <input id="grant-domain" v-model.trim="domain" :disabled="busy" placeholder="objetivo-autorizado.com" />
      </div>
      <div class="auto-task">
        <strong>Ñandutest · Aprovisionamiento automático</strong>
        <p>Al aprobar, Tenonderã creará la tarea técnica y su registro de auditoría. No necesitás ingresar a Ñandutest ni copiar ningún ID.</p>
      </div>
      <div>
        <label for="grant-expiry">Vigencia</label>
        <select id="grant-expiry" v-model.number="days" :disabled="busy">
          <option :value="1">1 día</option><option :value="7">7 días</option>
          <option :value="30">30 días</option><option :value="90">90 días</option>
        </select>
      </div>
      <div>
        <label for="grant-project">Proyecto Tenonderã (opcional)</label>
        <select id="grant-project" v-model="projectID" :disabled="busy">
          <option value="">Sin proyecto — solo autorizar el objetivo</option>
          <option v-for="project in projects" :key="project.project_id" :value="project.project_id">
            {{ project.name || 'Proyecto sin nombre' }} ({{ project.project_id }})
          </option>
        </select>
        <small class="project-help">Seleccioná un proyecto existente. No escribas el nombre, un dominio ni la URL. Para autorizar un pentest sin vincular una simulación, dejá «Sin proyecto».</small>
        <small v-if="projectsUnavailable" class="project-help">No se pudo cargar la lista de proyectos; podés continuar con «Sin proyecto».</small>
      </div>
      <div>
        <label for="grant-note">Motivo / mandato (opcional)</label>
        <input id="grant-note" v-model="note" :disabled="busy" maxlength="256" placeholder="Evaluación autorizada del servicio" />
      </div>
    </div>
    <label class="grant-check"><input type="checkbox" v-model="allowPassive" :disabled="busy" /> Activar revisiones HTTPS pasivas automáticas, limitadas al dominio exacto aprobado</label>
    <p class="project-help">Las comprobaciones pasivas tienen un intervalo técnico mínimo de 60 minutos y un período inicial de hasta 7 días. No se ejecutan pruebas intrusivas ni se desactivan controles de protección.</p>
    <div class="actions">
      <button type="button" class="approve" :disabled="busy || !researcherID || !domain" @click="approve">
        {{ busy ? 'Procesando…' : 'Aprobar investigador para este objetivo' }}
      </button>
      <span>La aprobación es revocable y queda registrada.</span>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="success" class="success" role="status">{{ success }}</p>
    <div v-if="grants.length" class="grant-list">
      <strong>Mandatos emitidos</strong>
      <div v-for="grant in grants.slice(0, 20)" :key="grant.id" class="grant-row">
        <div>
          <span>{{ displayResearcher(grant.researcher_id) }} · <b>{{ grant.target }}</b> · tarea #{{ grant.task_id }}</span>
          <small>{{ grant.active ? 'Vigente' : 'Revocado o vencido' }} · {{ grant.allow_passive ? 'Consulta y comprobación pasiva' : 'Solo modelado y consulta' }} · vence {{ formatDate(grant.expires_at) }}</small>
        </div>
        <button v-if="grant.active" type="button" class="revoke" :disabled="busy" @click="revoke(grant.id)">Revocar</button>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import service from '../api'

const emit = defineEmits(['changed'])
const users = ref([])
const grants = ref([])
const projects = ref([])
const projectsUnavailable = ref(false)
const researcherID = ref('')
const domain = ref('')
const projectID = ref('')
const days = ref(7)
const note = ref('')
const allowPassive = ref(true)
const busy = ref(false)
const error = ref('')
const success = ref('')
const researchers = computed(() => users.value.filter(u => u.role === 'researcher' && u.active))
const displayResearcher = id => users.value.find(u => u.id === id)?.name || id
const formatDate = timestamp => new Date(timestamp * 1000).toLocaleDateString('es-PY')

async function load() {
  try {
    const [u, g, p] = await Promise.all([
      service.get('/api/auth/users'),
      service.get('/api/security-exercises/approvals'),
      service.get('/api/graph/project/list?limit=500').catch(() => {
        projectsUnavailable.value = true
        return { data: [] }
      }),
    ])
    users.value = u.data || []
    grants.value = g.data || []
    projects.value = (p.data || []).filter(item => typeof item.project_id === 'string' && /^proj_[a-f0-9]{12}$/.test(item.project_id))
    if (projectID.value && !projects.value.some(item => item.project_id === projectID.value)) projectID.value = ''
  } catch (err) {
    error.value = err.message || 'No se pudieron consultar las autorizaciones.'
  }
}
onMounted(load)

async function approve() {
  if (busy.value || !researcherID.value || !domain.value) return
  busy.value = true
  error.value = ''
  success.value = ''
  try {
    const response = await service.post('/api/security-exercises/approvals', {
      researcher_id: researcherID.value,
      target: domain.value.trim(),
      project_id: projectID.value.trim() || null,
      expires_days: days.value,
      allow_passive: allowPassive.value,
      note: note.value.trim(),
    })
    success.value = 'Investigador aprobado para ' + response.data.target +
      '. Ñandutest creó automáticamente la tarea interna #' + response.data.task_id +
      '. Las comprobaciones pasivas quedan sujetas a su alcance y frecuencia.'
    projectID.value = ''
    await load()
    emit('changed')
  } catch (err) {
    error.value = err.message || 'No se pudo emitir la aprobación.'
  } finally {
    busy.value = false
  }
}
async function revoke(id) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  success.value = ''
  try {
    await service.post('/api/security-exercises/approvals/' + encodeURIComponent(id) + '/revoke', {})
    success.value = 'Autorización revocada. Nuevas comprobaciones quedan bloqueadas.'
    await load()
    emit('changed')
  } catch (err) {
    error.value = err.message || 'No se pudo revocar.'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.approval-panel{background:#fff;border:1px solid #e1eaf3;border-radius:17px;padding:24px;box-shadow:0 8px 24px #15395a0a}
header{display:flex;justify-content:space-between;align-items:start;gap:12px}
.eyebrow{color:#088b9c;letter-spacing:.12em;font-size:10px;font-weight:850}
h3{font-size:19px;color:#173a59;margin:8px 0}
p{font-size:12px;line-height:1.6;color:#59788e;margin:0 0 15px}
.form-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:15px 0}
label:not(.grant-check){display:block;font-size:11px;font-weight:750;color:#31536b;margin:0 0 6px}
input:not([type=checkbox]),select{width:100%;min-width:0;border:1px solid #d2e0e9;border-radius:9px;background:#fbfdff;padding:10px;color:#163c58;font-size:12px}
.project-help{display:block;font-size:10px;color:#69899d;margin-top:6px;line-height:1.55}
.auto-task{background:#f0f8fb;border:1px solid #cee7ef;border-radius:10px;padding:12px 13px}
.auto-task strong{font-size:12px;color:#155776}.auto-task p{margin:7px 0 0;font-size:11px}
.grant-check{display:flex;align-items:start;gap:9px;font-size:11px;color:#426b80}
.grant-check input{accent-color:#067fa7;margin-top:2px}
.actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-top:16px}
.actions span{font-size:11px;color:#6a8498}
.approve{background:#0679a3;color:white;border:none;border-radius:9px;padding:12px 14px;font-size:12px;font-weight:750;cursor:pointer}
.refresh,.revoke{background:#f7fbfc;color:#14617a;border:1px solid #cee2ea;border-radius:8px;padding:9px;font-size:11px;cursor:pointer}
.revoke{color:#a32f47;border-color:#e8c5cd}
button:disabled{opacity:.5;cursor:not-allowed}
.error{background:#fff2f3;color:#b33b4d;padding:10px;border-radius:8px;margin-top:12px}
.success{background:#effaf3;color:#267347;padding:10px;border-radius:8px;margin-top:12px}
.grant-list{display:grid;gap:8px;margin-top:20px;border-top:1px solid #e2eaf1;padding-top:17px}
.grant-list>strong{font-size:12px}
.grant-row{display:flex;justify-content:space-between;align-items:center;gap:12px;border:1px solid #e3ebf1;border-radius:9px;padding:10px}
.grant-row div{display:grid;gap:4px;min-width:0;overflow-wrap:anywhere}
.grant-row span{font-size:12px;color:#234b65}
.grant-row small{font-size:10px;color:#7b94a7}
@media(max-width:1000px){.form-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:580px){.approval-panel{padding:16px}.form-grid{grid-template-columns:1fr}.grant-row{align-items:start}}
</style>
