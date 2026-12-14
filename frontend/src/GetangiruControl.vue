<script setup>
import { ref, onMounted, watch } from 'vue'
import { activeUser } from './api/auth'
import service from './api/index'
import { useRoute } from 'vue-router'

const route = useRoute()
const dialog = ref(null)
const target = ref('tenondera')
const prompt = ref('')
const message = ref('')
const ticket = ref('')
const busy = ref(false)
const maintenance = ref(false)
const inbox = ref(false)
const items = ref([])
const more = ref(false)
const drafts = ref({ tenondera: '', nandutest: '' })
const states = ['Recibida','En revisión','Planificada','Implementada','Descartada']
async function refresh(append = false) {
  if (busy.value) return
  busy.value = true
  const platform = target.value
  const last = append ? items.value.at(-1)?.id : 0
  try {
    const result = await service.get('/api/getangiru/features/' + platform, {params:{before:last || 0}})
    if (target.value !== platform || !inbox.value) return
    items.value = append ? items.value.concat(result.items) : result.items
    more.value = result.more
  } catch (e) { message.value = e.message }
  finally { busy.value = false }
}
function showInbox(value) {
  reset()
  inbox.value = value
  items.value = []
  more.value = false
  if (value) refresh()
}
async function saveFeature(item, state) {
  if (busy.value) return
  busy.value = true
  message.value = ''
  const platform = target.value
  const url = '/api/getangiru/features/' + platform
  try {
    if (item) {
      await service.patch(url, {id:item.id, version:item.version, state})
      item.state = state
      item.version++
      message.value = 'Solicitud #' + item.id + ' · ' + state
    } else {
      const result = await service.post(url, {description:drafts.value[platform].trim()})
      drafts.value[platform] = ''
      message.value = (result.created ? 'Registrada #' : 'Ya registrada #') + result.id + ' · ' + result.state
    }
  } catch (e) { message.value = e.message }
  finally { busy.value = false }
  if (!item && inbox.value) await refresh()
}
function changeState(item, event) {
  const next = event.target.value
  event.target.value = item.state
  saveFeature(item, next)
}
function reset() { ticket.value = ''; message.value = '' }
function open() {
  showInbox(false)
  target.value = route.query.getangiru === 'nandutest' ? 'nandutest' : 'tenondera'
  dialog.value?.showModal()
}
watch([target, prompt], reset)
watch(() => route.query.getangiru, value => { if (value === 'nandutest') open() }, { flush: 'post' })
watch(activeUser, () => {
  dialog.value?.close()
  showInbox(false)
  prompt.value = ''
  drafts.value = { tenondera: '', nandutest: '' }
})
onMounted(async () => {
  if (route.query.getangiru === 'nandutest') open()
  try {
    const r = await fetch('https://raw.githubusercontent.com/ricard64x/IApmpy/main/getangiru-maintenance.txt', {referrerPolicy:'no-referrer'})
    maintenance.value = r.ok && (await r.text()).trim() === 'on'
  } catch { /* Optional notice */ }
})
async function send(confirm = false) {
  if (busy.value || (confirm && !ticket.value)) return
  busy.value = true
  const body = confirm ? { confirm: ticket.value } : { prompt: prompt.value }
  reset()
  try {
    const result = await service.post('/api/getangiru/control', {target: target.value, ...body})
    message.value = result.message
    ticket.value = result.ticket || ''
  } catch (e) { message.value = e.message }
  finally { busy.value = false }
}
</script>
<template>
  <div v-if="maintenance" class="notice" role="status">Mantenimiento en curso. Algunas funciones pueden demorar.</div>
  <template v-if="activeUser?.role === 'administrator' && !activeUser.must_change_password">
    <button v-if="route.name === 'Dashboard' || route.name === 'Administration'" class="launch" @click="open">Getangiru</button>
    <dialog ref="dialog" aria-label="Getangiru" @close="reset">
      <button class="close" @click="dialog.close()" aria-label="Cerrar">×</button>
      <h2>Getangiru</h2>
      <nav aria-label="Secciones de Getangiru">
        <button :disabled="busy" :aria-pressed="!inbox" @click="showInbox(false)">Control</button>
        <button :disabled="busy" :aria-pressed="inbox" @click="showInbox(true)">Funcionalidades</button>
      </nav>
      <form @submit.prevent="inbox ? saveFeature() : send()">
        <select v-model="target" @change="showInbox(inbox)" aria-label="Plataforma" :disabled="busy">
          <option value="tenondera">Tenonderã</option><option value="nandutest">Ñandutest</option>
        </select>
        <template v-if="inbox">
          <label for="feature-request">Solicitar una funcionalidad</label>
          <textarea id="feature-request" v-model="drafts[target]" required maxlength="3000" :disabled="busy" placeholder="¿Qué querés agregar y para qué? Incluí el resultado que esperás." />
          <small>Solo visible para administradores. El pedido queda pendiente de revisión. Omití credenciales y datos personales.</small>
          <button class="primary" :disabled="busy || !drafts[target].trim()">Registrar solicitud</button>
        </template>
        <template v-else>
        <textarea v-model="prompt" required maxlength="500" :disabled="busy" aria-label="Solicitud" placeholder="Consultá el estado o gestioná el aviso de mantenimiento." />
        <small>Getangiru interpreta el texto en la red privada. Omití datos sensibles.</small>
        <div><button v-for="item in ['Estado','Activar aviso','Retirar aviso']" :key="item" type="button" :disabled="busy" @click="prompt=item">{{ item }}</button></div>
        <button class="primary" :disabled="busy">{{ busy ? 'Consultando…' : 'Enviar' }}</button>
        </template>
      </form>
      <p role="status">{{ message }}</p>
      <button v-if="ticket" class="primary" @click="send(true)">Confirmar cambio</button>
      <section v-if="inbox" :aria-busy="busy">
        <h3>Solicitudes <button :disabled="busy" @click="reset(); refresh()">Actualizar</button></h3>
        <small v-if="busy">Procesando…</small>
        <p v-else-if="!items.length && !message">Todavía no hay solicitudes.</p>
        <article v-for="item in items" :key="item.id">
          <strong>#{{ item.id }}</strong> · {{ item.created }} UTC
          <p>{{ item.description }}</p>
          <select :value="item.state" :disabled="busy" :aria-label="'Estado de solicitud ' + item.id"
            @change="changeState(item, $event)">
            <option v-for="state in states" :key="state">{{ state }}</option>
          </select>
        </article>
        <button v-if="more" :disabled="busy" @click="refresh(true)">Ver anteriores</button>
      </section>
    </dialog>
  </template>
</template>
<style scoped>
nav{display:flex;gap:6px;margin-top:18px}
button[aria-pressed="true"]{background:#e0f5f5;border-color:#095762}
button:disabled{opacity:.6;cursor:default}
article{padding:16px 0;border-top:1px solid #d6e4ec;font-size:13px}
article p{white-space:pre-wrap;overflow-wrap:anywhere;font-size:15px;margin-top:8px}
h3{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}
dialog{max-height:90dvh;overflow-y:auto;margin:auto;border:0;border-radius:18px;padding:24px;width:min(490px,94vw);color:#103454}
dialog::backdrop{background:#05192999}
form{display:grid;gap:12px;margin:18px 0}
textarea,select,button{font:inherit;border:1px solid #c4d8e4;border-radius:9px;padding:10px;background:white;color:inherit}
button{cursor:pointer;font-size:13px}
textarea{min-height:95px;resize:vertical}
.launch,.primary{color:white;background:#095762;border:0}
.launch,.notice{position:fixed;bottom:16px;right:16px;z-index:1000}
.notice{pointer-events:none;bottom:65px;background:#fff3cb;padding:10px;max-width:90vw}
.close{float:right}
p{line-height:1.5;margin-bottom:10px}
</style>

