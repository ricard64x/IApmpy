<script setup>
import { ref, onMounted, watch, computed, nextTick, onUnmounted } from 'vue'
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
  stopLive()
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
watch(target, () => { prompt.value = ''; stopLive(); reset() })
watch(prompt, reset)
watch(() => route.query.getangiru, value => { if (value === 'nandutest') open() }, { flush: 'post' })
watch(activeUser, () => {
  dialog.value?.close()
  threads.value = { tenondera: [], nandutest: [] }
  session++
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
const threads = ref({ tenondera: [], nandutest: [] })
const thread = computed(() => threads.value[target.value])
const log = ref(null)
const progress = ref('')
const live = ref(false)
const snapshot = ref('')
let timer, generation = 0, session = 0
function scroll() { nextTick(() => { if (log.value) log.value.scrollTop = log.value.scrollHeight }) }
function stopLive() {
  clearTimeout(timer)
  generation++
  live.value = false
  snapshot.value = ''
}
function startLive() {
  stopLive()
  live.value = true
  const id = generation
  const platform = target.value
  async function update() {
    if (generation !== id || !dialog.value?.open) return
    if (!document.hidden) {
      try {
        const r = await service.post('/api/getangiru/control', {target: platform, prompt:'Estado', live:true})
        if (generation !== id) return
        snapshot.value = (r.partial ? 'Parcial · ' : '') + new Date().toLocaleTimeString() + ' · ' + r.message
      } catch {
        if (generation !== id) return
        snapshot.value = 'Sin conexión. Se reintentará en 30 s.'
      }
    }
    timer = setTimeout(update, 30000)
  }
  update()
}
onUnmounted(stopLive)
function clearChat() {
  reset()
  stopLive()
  threads.value[target.value] = []
  prompt.value = ''
}
async function send(confirm = false, command = '') {
  if (busy.value || (confirm && !ticket.value)) return
  const text = confirm ? 'Confirmar cambio' : (command || prompt.value).trim()
  if (!text) return
  const platform = target.value
  const current = session
  const entries = thread.value
  const prior = entries.filter(m => m.context).slice(-8).map(m => ({role:m.role, content:m.content.slice(0,2000)}))
  const normalized = text.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[¿?¡!.,]/g,'').trim()
  const token = ticket.value
  reset()
  if (!command) prompt.value = ''
  const user = { role:'user', content:text, context:false }
  entries.push(user)
  busy.value = true
  scroll()
  const answer = (content,label,context=false) => {
    if (session !== current) return
    user.context = context
    entries.push({role:'assistant',content,label,context})
    if (entries.length > 60) entries.splice(0,2)
    scroll()
  }
  try {
    const other = platform === 'tenondera' ? 'nandutest' : 'tenondera'
    const monitor = /^(?:en vivo|monitorear|ver en vivo|estado en vivo|activar monitoreo|monitoreo en vivo)$/.test(normalized)
    const status = /^(?:\/?estado|status|salud|como (?:esta|anda|funciona|va)|(?:que|cual es el) estado|(?:dame|mostra|mostrame|ver|consultar|revisar) (?:el )?estado)(?: (?:actual|de|del|la|el|plataforma|funcionando|en|produccion|sistema|servidor|fly|flyio|github|tenondera|nandutest|ahora|hoy|aplicacion|app))*$/.test(normalized)
    const notice = /\b(aviso|cartel|banner)\b/.test(normalized) && /\b(activar|activa|publica|publicar|mostrar|mostra|retira|retirar|desactivar|desactiva|quitar|quita|sacar|saca|ocultar|oculta)\b/.test(normalized)
    if ((status || notice) && normalized.includes(other)) return answer('Elegí la plataforma que mencionaste en el selector antes de continuar.', 'Destino diferente')
    if (monitor) {
      startLive()
      return answer('Actualización cada 30 segundos mientras el panel esté visible.', 'En vivo')
    }
    if (/^(pausar|detener monitoreo|pausar monitoreo|detener en vivo)$/.test(normalized)) {
      stopLive()
      return answer('Monitoreo detenido.', 'Control')
    }
    if (/^\/solicitar\s+/i.test(text)) {
      const description = text.replace(/^\/solicitar\s+/i,'').trim()
      progress.value = 'Registrando solicitud…'
      const r = await service.post('/api/getangiru/features/'+platform,{description})
      return answer((r.created ? 'Registrada #' : 'Ya registrada #')+r.id+' · '+r.state, 'Funcionalidades')
    }
    if (confirm || status || notice) {
      progress.value = confirm ? 'Aplicando el cambio en GitHub…' : status ? 'Consultando GitHub y Fly.io…' : 'Verificando el aviso…'
      const body = confirm ? {confirm:token} : status ? {prompt:'Estado',live:true} : {prompt:text}
      const r = await service.post('/api/getangiru/control',{target:platform,...body})
      if (session !== current) return
      if (dialog.value?.open && platform === target.value) ticket.value = r.ticket || ''
      return answer(r.message, r.ticket ? 'Pendiente de confirmación' : confirm ? 'Guardado en GitHub' : (r.partial ? 'Datos parciales' : 'Estado')+' · '+new Date().toLocaleTimeString())
    }
    progress.value = 'Preparando respuesta…'
    const r = await service.post('/api/getangiru/chat',{target:platform,prompt:text,history:prior})
    answer(r.message,'Getangiru · IA',true)
  } catch (e) {
    answer(e.message || 'No se pudo verificar la operación.', 'Error')
    if (current === session && !command && !confirm && target.value === platform) prompt.value = text
  } finally {
    progress.value = ''
    busy.value = false
    scroll()
  }
}
</script>
<template>
  <div v-if="maintenance" class="notice" role="status">Mantenimiento en curso. Algunas funciones pueden demorar.</div>
  <template v-if="activeUser?.role === 'administrator' && !activeUser.must_change_password">
    <button v-if="route.name === 'Dashboard' || route.name === 'Administration'" class="launch" @click="open">Getangiru</button>
    <dialog ref="dialog" aria-label="Getangiru" @close="reset(); stopLive()">
      <button class="close" @click="dialog.close()" aria-label="Cerrar">×</button>
      <h2>Getangiru</h2>
      <nav aria-label="Secciones de Getangiru">
        <button :disabled="busy" :aria-pressed="!inbox" @click="showInbox(false)">Chat</button>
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
          <div class="actions">
            <button type="button" :disabled="busy" @click="send(false,'Estado')">Estado</button>
            <button type="button" :aria-pressed="live" @click="live ? stopLive() : startLive()">{{live ? 'Pausar' : 'En vivo'}}</button>
            <button type="button" :disabled="busy" @click="clearChat">Borrar chat</button>
          </div>
          <div v-if="live" class="snapshot" role="status">En vivo · 30 s · {{snapshot || 'Consultando…'}}</div>
          <div class="thread" role="log" ref="log" aria-label="Conversación">
            <p v-if="!thread.length">¿En qué te ayudo? Podés conversar, consultar el estado o escribir «Activar aviso», «Retirar aviso» o «/solicitar» seguido de tu idea.</p>
            <div v-for="(m,i) in thread" :key="i" :class="m.role">
              <strong>{{m.role === 'user' ? 'Vos' : m.label}}</strong>
              <div>{{m.content}}</div>
            </div>
          </div>
          <small v-if="progress" role="status">{{progress}}</small>
          <button v-if="ticket" type="button" :disabled="busy" class="primary" @click="send(true)">Confirmar cambio</button>
          <textarea v-model="prompt" maxlength="4000" :disabled="busy" aria-label="Mensaje" placeholder="Escribí tu mensaje…"
            @keydown.enter.exact="!$event.isComposing && ($event.preventDefault(), send())" />
          <small>Las preguntas generales y hasta 8 mensajes previos se envían a OpenAI. Omití secretos. El chat se borra al recargar.</small>
          <button class="primary" :disabled="busy || !prompt.trim()">Enviar</button>
        </template>
      </form>
      <p role="status">{{ message }}</p>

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
.thread{display:flex;flex-direction:column;gap:10px;overflow:auto;min-height:90px;max-height:32dvh;padding:4px 2px;font-size:14px;line-height:1.45}
.thread>div,.snapshot{background:#eef4fa;color:#12365c;padding:10px 13px;border-radius:12px;white-space:pre-wrap;overflow-wrap:anywhere}
.thread .user{align-self:flex-end;background:#095762;color:white;max-width:90%}
.thread strong{font-size:12px}
.snapshot{background:#e0f5ee;font-size:13px}
.actions{display:flex;gap:5px;flex-wrap:wrap}
form{grid-template-columns:minmax(0,1fr)}
textarea[aria-label="Mensaje"]{min-height:60px}
nav{display:flex;gap:6px;margin-top:18px}
button[aria-pressed="true"]{background:#e0f5f5;border-color:#095762}
button:disabled{opacity:.6;cursor:default}
article{padding:16px 0;border-top:1px solid #d6e4ec;font-size:13px}
article p{white-space:pre-wrap;overflow-wrap:anywhere;font-size:15px;margin-top:8px}
h3{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}
dialog{max-height:90dvh;overflow-y:auto;margin:auto;border:0;border-radius:18px;padding:24px;width:min(580px,94vw);color:#103454}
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


