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
function reset() { ticket.value = ''; message.value = '' }
function open() {
  reset()
  target.value = route.query.getangiru === 'nandutest' ? 'nandutest' : 'tenondera'
  dialog.value?.showModal()
}
watch([target, prompt], reset)
watch(() => route.query.getangiru, value => { if (value === 'nandutest') open() }, { flush: 'post' })
watch(activeUser, () => { dialog.value?.close(); reset(); prompt.value = '' })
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
      <form @submit.prevent="send()">
        <select v-model="target" aria-label="Plataforma" :disabled="busy">
          <option value="tenondera">Tenonderã</option><option value="nandutest">Ñandutest</option>
        </select>
        <textarea v-model="prompt" required maxlength="500" :disabled="busy" aria-label="Solicitud" placeholder="Consultá el estado o gestioná el aviso de mantenimiento." />
        <small>Getangiru interpreta el texto en la red privada. Omití datos sensibles.</small>
        <div><button v-for="item in ['Estado','Activar aviso','Retirar aviso']" :key="item" type="button" :disabled="busy" @click="prompt=item">{{ item }}</button></div>
        <button class="primary" :disabled="busy">{{ busy ? 'Consultando…' : 'Enviar' }}</button>
      </form>
      <p role="status">{{ message }}</p>
      <button v-if="ticket" class="primary" @click="send(true)">Confirmar cambio</button>
    </dialog>
  </template>
</template>
<style scoped>
dialog{margin:auto;border:0;border-radius:18px;padding:24px;width:min(420px,94vw);color:#103454}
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
