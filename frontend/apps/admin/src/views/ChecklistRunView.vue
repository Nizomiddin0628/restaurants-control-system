<script setup lang="ts">
/**
 * Bitta chek-listni bajarish — telefon uchun qilingan: band ustiga bosish = «Bajarildi».
 * Rasm majburiy bandda bosilsa — kamera/galereya ochiladi, rasm yuklangach band o'zi belgilanadi.
 * «Muammo» — izoh yoziladi; rahbar (yoki xodimning o'zi) undan bir tugma bilan vazifa ochadi.
 */
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiIcon, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { uploadWithProgress } from '@/components/training/upload'
import { STATUS, dayLong, type ClStatus } from '@/components/checklists/cl'

const route = useRoute(), router = useRouter(), auth = useAuth()
const R = ref<any>(null)
const busy = ref<number | null>(null)
const prob = ref<number | null>(null)
const probText = ref('')
const inputs: Record<number, HTMLInputElement | null> = {}
const thenDone = new Set<number>()
const hasKb = computed(() => auth.hasModule('training'))

async function load() { R.value = await api.get(`/checklists/runs/${route.params.id}`) }
onMounted(async () => { try { await load() } catch (e: any) { toast(e.detail ?? 'Chek-list topilmadi', 'danger'); router.replace('/checklists') } })

const edit = computed<boolean>(() => !!R.value?.can_edit)
const st = computed(() => STATUS[(R.value?.status ?? 'todo') as ClStatus])
const isToday = computed(() => R.value && R.value.date === new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10))
function apply(run: any) { Object.assign(R.value, run) }

async function mark(i: any, state: string, comment?: string) {
  busy.value = i.id
  try {
    const r = await api.patch<any>(`/checklists/items/${i.id}`, comment === undefined ? { state } : { state, comment })
    Object.assign(i, r.item); apply(r.run)
    if (r.run.status === 'done' || r.run.status === 'late_done') toast('Chek-list to\'liq bajarildi ✓ Rahmat!')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = null }
}
function tap(i: any) {
  if (!edit.value || busy.value) return
  if (i.state === 'done') { mark(i, ''); return }
  if (i.photo_required && !i.photos.length) { thenDone.add(i.id); inputs[i.id]?.click(); return }
  mark(i, 'done')
}
async function upload(i: any, e: Event) {
  const input = e.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  if (!files.length) { thenDone.delete(i.id); return }
  busy.value = i.id
  try {
    for (const f of files) i.photos.push(await uploadWithProgress(`/checklists/items/${i.id}/photos`, f))
    if (thenDone.has(i.id)) { busy.value = null; await mark(i, 'done') }
  } catch (err: any) { toast(err.detail ?? 'Rasm yuklanmadi', 'danger') } finally { thenDone.delete(i.id); busy.value = null; input.value = '' }
}
async function delPhoto(i: any, p: any) {
  try { const r = await api.del<any>(`/checklists/photos/${p.id}`); i.photos = i.photos.filter((x: any) => x.id !== p.id); if (!i.photos.length && i.photo_required && i.state === 'done') i.state = ''; apply(r.run) }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
function openProblem(i: any) { prob.value = i.id; probText.value = i.comment || '' }
async function saveProblem(i: any) {
  if (!probText.value.trim()) { toast('Nima muammo ekanini qisqa yozing', 'danger'); return }
  await mark(i, 'problem', probText.value.trim()); prob.value = null
}
async function makeTask(i: any) {
  try { Object.assign(i, await api.post(`/checklists/items/${i.id}/task`, {})); toast(`Vazifa ochildi — #${i.task.number}`) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const STAMP: Record<string, string> = { done: 'bajarildi', late_done: 'kechikib', overdue: 'kechikdi', progress: 'chala', todo: 'boshlanmagan' }
</script>

<template>
  <div v-if="R" class="cr">
    <RouterLink to="/checklists" class="back"><UiIcon name="chevron" :size="16" style="transform: rotate(90deg)" /> Chek-listlar</RouterLink>
    <header class="hd">
      <span class="ic">{{ R.icon }}</span>
      <div class="ht">
        <h1>{{ R.name }}</h1>
        <p>{{ R.branch?.name }} · {{ isToday ? 'bugun' : dayLong(R.date) }}, {{ R.due }} gacha<template v-if="R.who"> · {{ R.who }}</template></p>
      </div>
      <UiChip :tone="st.tone">{{ st.label }}</UiChip>
    </header>
    <p v-if="R.description" class="desc">{{ R.description }}</p>

    <div class="prog" :class="R.status">
      <div class="bar"><i :style="{ width: (R.total ? (100 * (R.done + R.problems)) / R.total : 0) + '%' }"></i></div>
      <span><b>{{ R.done }}/{{ R.total }}</b> bajarildi · {{ R.percent }}%</span>
      <span v-if="R.problems" class="pb">{{ R.problems }} ta muammo</span>
    </div>
    <div v-if="R.completed" class="fin"><UiIcon name="check" :size="18" /><span><b>Chek-list yakunlandi</b> {{ R.completed }}<template v-if="R.completed_by"> · {{ R.completed_by }}</template>{{ R.status === 'late_done' ? ' — muddatdan keyin' : '' }}</span></div>
    <p v-else-if="!edit" class="note">Bu chek-listni endi belgilab bo'lmaydi — faqat bugungi chek-listlar belgilanadi.</p>
    <p v-else-if="!R.done && !R.problems" class="hint">Bandni bosing — «bajarildi» bo'ladi. 📷 belgili bandlar rasm bilan tasdiqlanadi.</p>

    <section class="list">
      <template v-for="i in R.items" :key="i.id">
        <h2 v-if="i.is_heading">{{ i.text }}</h2>
        <article v-else class="it" :class="[i.state || 'none', { wait: busy === i.id }]">
          <button type="button" class="row" :disabled="!edit" :aria-pressed="i.state === 'done'" @click="tap(i)">
            <span class="ck"><UiIcon v-if="i.state === 'done'" name="check" :size="18" /><b v-else-if="i.state === 'problem'">!</b></span>
            <span class="tx"><span>{{ i.text }}</span>
              <small v-if="i.state && i.at">{{ i.state === 'done' ? '✓' : '⚠' }} {{ i.at }}<template v-if="i.by"> · {{ i.by }}</template></small>
              <small v-else-if="i.photo_required" class="rq">📷 rasm bilan tasdiqlanadi</small></span>
          </button>
          <div v-if="i.photos.length" class="ph">
            <a v-for="p in i.photos" :key="p.id" :href="p.url" target="_blank" rel="noopener" class="pt">
              <video v-if="p.kind === 'video'" :src="p.url" preload="metadata" muted playsinline></video><img v-else :src="p.url" alt="Foto-hisobot" loading="lazy" />
              <button v-if="edit" type="button" aria-label="Rasmni o'chirish" @click.prevent="delPhoto(i, p)"><UiIcon name="x" :size="12" /></button>
            </a>
          </div>
          <p v-if="i.state === 'problem' && prob !== i.id" class="cm">{{ i.comment }}</p>
          <div v-if="prob === i.id" class="pe">
            <textarea v-model="probText" rows="2" placeholder="Nima muammo? Masalan: sovun tugagan" aria-label="Muammo izohi"></textarea>
            <div><UiButton size="s" variant="ghost" @click="prob = null">Bekor</UiButton><UiButton size="s" variant="danger" :loading="busy === i.id" @click="saveProblem(i)">Muammo deb belgilash</UiButton></div>
          </div>
          <div v-if="((edit && i.state !== 'done') || i.task || (i.state === 'problem' && R.can_task) || i.standard_id) && prob !== i.id" class="ac">
            <label v-if="edit" class="ab" :class="{ hid: i.state === 'done' }"><UiIcon name="camera" :size="15" /> Rasm<input :ref="(el) => (inputs[i.id] = el as HTMLInputElement)" type="file" accept="image/*,video/*" hidden @change="upload(i, $event)" /></label>
            <button v-if="edit && i.state !== 'problem'" type="button" class="ab" @click="openProblem(i)"><UiIcon name="alert" :size="15" /> Muammo</button>
            <button v-if="edit && i.state === 'problem'" type="button" class="ab" @click="openProblem(i)"><UiIcon name="edit" :size="14" /> Izoh</button>
            <RouterLink v-if="i.task" :to="`/tasks?open=${i.task.id}`" class="ab ok"><UiIcon name="check" :size="14" /> Vazifa #{{ i.task.number }}</RouterLink>
            <button v-else-if="i.state === 'problem' && R.can_task" type="button" class="ab acc" @click="makeTask(i)"><UiIcon name="plus" :size="14" /> Vazifa ochish</button>
            <RouterLink v-if="i.standard_id && hasKb" :to="`/kb?a=${i.standard_id}`" class="ab"><UiIcon name="doc" :size="14" /> Standart</RouterLink>
          </div>
        </article>
      </template>
    </section>

    <section v-if="R.recent.length" class="rc">
      <b>Oxirgi kunlar</b>
      <div class="dots"><span v-for="x in R.recent" :key="x.date" :class="x.status" :title="`${dayLong(x.date)}: ${STAMP[x.status]}, ${x.percent}%`">{{ x.percent }}</span></div>
      <small>Shu filialdagi shu chek-list, bajarilish foizi: yashil — vaqtida, to'q sariq — kechikib, qizil — chala qolgan.</small>
    </section>
  </div>
</template>

<style scoped>
.cr { display: flex; flex-direction: column; gap: 12px; max-width: 46em; margin: 0 auto; width: 100%; font-size: var(--fs-b); }
.back { display: inline-flex; align-items: center; gap: 4px; color: var(--ink-2); font-weight: 700; font-size: var(--fs-s); text-decoration: none; padding: 4px 0; align-self: flex-start; }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ic { width: 2.2em; height: 2.2em; border-radius: 14px; display: grid; place-items: center; font-size: 1.4em; background: var(--accent-tint); flex-shrink: 0; line-height: 1; }
.ht { flex: 1 1 180px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); line-height: 1.2; letter-spacing: -.02em; overflow-wrap: anywhere; }
.ht p { margin: 3px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.desc { margin: 0; color: var(--ink-2); font-size: var(--fs-s); line-height: 1.5; }
.prog { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); position: sticky; top: 8px; z-index: 2; font-size: var(--fs-s); color: var(--muted); }
.prog .bar { flex: 1 1 160px; height: 10px; border-radius: 5px; background: var(--surface-3); overflow: hidden; }
.prog .bar i { display: block; height: 100%; border-radius: inherit; background: var(--grad); transition: width .45s cubic-bezier(.2, .8, .2, 1); }
.prog.done .bar i, .prog.late_done .bar i { background: var(--ok); } .prog b { color: var(--ink); } .pb { color: var(--danger); font-weight: 800; }
.fin { display: flex; align-items: center; gap: 10px; padding: 12px 14px; border-radius: 14px; background: var(--ok-tint); color: var(--ok); font-size: var(--fs-s); } .fin b { margin-right: 4px; }
.note, .hint { margin: 0; padding: 10px 14px; border-radius: 12px; background: var(--surface-2); color: var(--ink-2); font-size: var(--fs-s); line-height: 1.45; }
.list { display: flex; flex-direction: column; gap: 8px; }
.list h2 { margin: 10px 2px 2px; font-size: var(--fs-l); font-weight: 800; letter-spacing: -.01em; }
.it { display: flex; flex-direction: column; gap: 8px; padding: 4px 12px 10px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); transition: border-color .25s, background-color .25s, opacity .2s; }
.it.done { border-color: color-mix(in srgb, var(--ok) 45%, var(--line)); background: color-mix(in srgb, var(--ok) 6%, var(--surface)); }
.it.problem { border-color: color-mix(in srgb, var(--danger) 50%, var(--line)); background: color-mix(in srgb, var(--danger) 5%, var(--surface)); }
.it.wait { opacity: .6; pointer-events: none; }
.row { display: flex; gap: 12px; align-items: flex-start; width: 100%; padding: 10px 0 2px; border: 0; background: transparent; font: inherit; text-align: left; color: var(--ink); cursor: pointer; min-height: var(--touch); }
.row:disabled { cursor: default; }
.ck { flex-shrink: 0; width: 1.75em; height: 1.75em; border-radius: 50%; border: 2px solid var(--line); display: grid; place-items: center; margin-top: 1px; transition: background-color .2s, border-color .2s, transform .2s; color: #fff; }
.row:not(:disabled):hover .ck { border-color: var(--accent); }
.done .ck { background: var(--ok); border-color: var(--ok); transform: scale(1.04); } .problem .ck { background: var(--danger); border-color: var(--danger); } .problem .ck b { font-size: var(--fs-b); }
.tx { display: flex; flex-direction: column; gap: 3px; min-width: 0; } .tx > span { line-height: 1.45; font-weight: 600; overflow-wrap: anywhere; }
.done .tx > span { color: var(--ink-2); }
.tx small { font-size: var(--fs-s); color: var(--muted); } .tx .rq { color: var(--accent); font-weight: 700; }
.ph { display: flex; gap: 8px; flex-wrap: wrap; padding-left: 2.6em; }
.pt { position: relative; width: 4.6em; height: 4.6em; border-radius: 12px; overflow: hidden; background: var(--surface-3); display: block; }
.pt img, .pt video { width: 100%; height: 100%; object-fit: cover; display: block; }
.pt button { position: absolute; top: 4px; right: 4px; width: 22px; height: 22px; border-radius: 50%; border: 0; background: rgba(0, 0, 0, .65); color: #fff; display: grid; place-items: center; cursor: pointer; }
.cm { margin: 0 0 0 2.6em; color: var(--danger); font-size: var(--fs-s); line-height: 1.45; overflow-wrap: anywhere; }
.pe { display: flex; flex-direction: column; gap: 8px; padding-left: 2.6em; } .pe div { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
textarea { width: 100%; min-height: 3em; resize: vertical; padding: 10px 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; line-height: 1.45; }
textarea:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.ac { display: flex; gap: 6px; flex-wrap: wrap; padding-left: 2.6em; }
.ab { display: inline-flex; align-items: center; gap: 5px; min-height: 34px; padding: 0 11px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface-2); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; text-decoration: none; }
.ab:hover { border-color: var(--accent); color: var(--ink); } .ab.hid { display: none; } .ab.ok { background: var(--ok-tint); color: var(--ok); border-color: transparent; } .ab.acc { background: var(--accent-tint); color: var(--accent); border-color: transparent; }
.rc { display: flex; flex-direction: column; gap: 8px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); } .rc small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.dots { display: flex; gap: 6px; flex-wrap: wrap; }
.dots span { min-width: 2.4em; height: 2em; padding: 0 6px; border-radius: 8px; display: grid; place-items: center; font-size: var(--fs-xs); font-weight: 800; color: #fff; background: var(--muted); }
.dots .done { background: var(--ok); } .dots .late_done { background: var(--warn); } .dots .overdue, .dots .progress { background: var(--danger); }
@media (max-width: 600px) { .ph, .ac, .pe, .cm { padding-left: 0; margin-left: 0; } }
</style>
