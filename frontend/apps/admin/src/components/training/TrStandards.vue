<script setup lang="ts">
/**
 * Standartlar (komplayens) — rahbar ko'rinishi.
 *   • Tepada: nechta standart, o'rtacha tanishish, nechta xodim hali tanishmagan.
 *   • Qidiruv + bo'lim bo'yicha filtr; har standart — karta (bo'lim, qadamlar soni, tanishish chizig'i, mas'ul).
 *   • Kartani bosish → «Qoida» (qadamma-qadam) va «Kim tanishdi» (tanishmaganlar tepada, bitta tugma bilan eslatma).
 *   • Tahrirlash: qoida qadamlarga bo'lib yoziladi (har qadam — alohida qator), rasm/video/PDF, kim tanishishi kerak.
 */
import { computed, onMounted, ref } from 'vue'
import { api } from '@restopos/api'
import { UiAvatar, UiButton, UiDrawer, UiDropzone, UiEmpty, UiIcon, UiInput, UiSelect, toast } from '@restopos/ui'
import AudiencePicker from './AudiencePicker.vue'
import MediaView from './MediaView.vue'
import { fmtDate, isUrl, uploadWithProgress } from './upload'
import { catColor, fromSteps, toSteps } from './steps'

const props = defineProps<{ meta: any }>()
const list = ref<any[]>([])
const loaded = ref(false)
const q = ref('')
const cat = ref('')

async function load() { list.value = await api.get('/training/standards'); loaded.value = true }
onMounted(load)

const active = computed(() => list.value.filter(s => s.is_active))
const cats = computed(() => [...new Set(active.value.map(s => s.category || "Bo'limsiz"))].sort())
const shown = computed(() => {
  const s = q.value.trim().toLowerCase()
  return active.value.filter(x => (!cat.value || (x.category || "Bo'limsiz") === cat.value) &&
    (!s || x.title.toLowerCase().includes(s) || (x.body || '').toLowerCase().includes(s) || (x.category || '').toLowerCase().includes(s)))
})
const pct = (s: any) => (s.audience ? Math.round((100 * s.acked) / s.audience) : 0)
const sum = computed(() => {
  const a = active.value, aud = a.reduce((t, s) => t + s.audience, 0), ok = a.reduce((t, s) => t + s.acked, 0)
  return { n: a.length, pct: aud ? Math.round((100 * ok) / aud) : 0, pending: aud - ok, full: a.filter(s => s.audience && s.acked >= s.audience).length, cats: cats.value.length }
})
const tone = (p: number) => (p >= 90 ? 'ok' : p >= 50 ? 'mid' : 'low')
const audText = (s: any) => {
  if (s.everyone) return 'Barcha xodimlar'
  const r = (props.meta.roles ?? []).filter((x: any) => s.roles?.includes(x.code)).map((x: any) => x.name)
  const p = (props.meta.positions ?? []).filter((x: any) => s.positions?.includes(x.id)).map((x: any) => x.name)
  const parts = [...r, ...p]; if (s.user_ids?.length) parts.push(`${s.user_ids.length} ta xodim`)
  return parts.join(', ') || '—'
}

// ---------- ko'rish (qoida + kim tanishdi)
const view = ref<any>(null)
const vtab = ref<'rule' | 'who'>('rule')
const rows = ref<any[] | null>(null)
const whoQ = ref('')
async function openView(s: any, t: 'rule' | 'who' = 'rule') {
  view.value = s; vtab.value = t; rows.value = null; whoQ.value = ''
  rows.value = await api.get(`/training/standards/${s.id}/acks`)
}
const pend = computed(() => (rows.value ?? []).filter(r => !r.acked_at))
const whoShown = computed(() => {
  const s = whoQ.value.trim().toLowerCase()
  return (rows.value ?? []).filter(r => !s || r.user.full_name.toLowerCase().includes(s) || (r.user.position || '').toLowerCase().includes(s))
})
const reminding = ref(false)
async function remind(s: any) {
  reminding.value = true
  try {
    const r = await api.post<{ pending: number; sent: number }>(`/training/standards/${s.id}/remind`)
    toast(r.sent ? `${r.sent} kishiga Telegram eslatma yuborildi` : r.pending ? `${r.pending} kishi tanishmagan — ularda Telegram ulanmagan, og'zaki ayting` : 'Hamma tanishgan ✓', r.sent || !r.pending ? 'ok' : 'info')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { reminding.value = false }
}
async function newVersion(s: any) {
  if (!confirm(`«${s.title}» o'zgardimi? Yangi versiya (v${s.version + 1}) chiqadi va hamma qaytadan tanishib chiqishi kerak bo'ladi.`)) return
  try { await api.post(`/training/standards/${s.id}/new-version`); toast(`v${s.version + 1} chiqdi — xodimlarga xabar yuborildi`); await load(); const n = list.value.find(x => x.id === s.id); if (n && view.value) openView(n, vtab.value) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}

// ---------- tahrirlash
const form = ref<any>(null)
const pending = ref<File | null>(null)
const upPct = ref<number | null>(null)
const saving = ref(false)
function openForm(s?: any) {
  pending.value = null
  const st = toSteps(s?.body)
  form.value = s ? { ...s, steps: st.length ? st : [''] } : { title: '', category: cat.value || '', steps: ['', ''], file_url: '', responsible_id: null, is_active: true, roles: [], positions: [], user_ids: [], everyone: true }
}
const aud = computed({ get: () => form.value, set: (v) => Object.assign(form.value, v) })
const allCats = computed(() => [...new Set([...(props.meta.categories ?? []), ...cats.value.filter(c => c !== "Bo'limsiz")])].sort())
function addStep(i?: number) { form.value.steps.splice(i === undefined ? form.value.steps.length : i + 1, 0, '') }
function moveStep(i: number, d: number) { const a = form.value.steps, j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]] }
function pasteSteps(i: number, e: ClipboardEvent) {
  const t = e.clipboardData?.getData('text') ?? ''
  if (!t.includes('\n')) return
  e.preventDefault(); form.value.steps.splice(i, 1, ...toSteps(t))     // bir nechta qatorli matn → har qator alohida qadam
}
async function save() {
  const f = form.value
  if (!f.title.trim()) { toast('Standart nomini yozing', 'danger'); return }
  if (!fromSteps(f.steps)) { toast('Kamida bitta qadam yozing', 'danger'); return }
  if (f.file_url && !isUrl(f.file_url)) { toast('Havola https:// bilan boshlanishi kerak', 'danger'); return }
  const body = { title: f.title.trim(), category: (f.category || '').trim(), body: fromSteps(f.steps), file_url: (f.file_url || '').trim(), responsible_id: f.responsible_id || null,
    is_active: f.is_active, roles: f.roles, positions: f.positions, user_ids: f.user_ids, everyone: f.everyone }
  saving.value = true
  try {
    const r = f.id ? await api.put(`/training/standards/${f.id}`, body) : await api.post('/training/standards', body)
    if (pending.value) { upPct.value = 0; await uploadWithProgress(`/training/standards/${r.id}/file`, pending.value, p => (upPct.value = p)) }
    toast(f.id ? 'Saqlandi' : 'Standart qo\'shildi — xodimlar «Mening o\'qishim»da ko\'radi'); form.value = null; await load()
    if (view.value) { const n = list.value.find(x => x.id === r.id); view.value = n ?? null }
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { upPct.value = null; saving.value = false }
}
async function remove(s: any) {
  if (!confirm(`«${s.title}» o'chirilsinmi? Tanishganlar tarixi saqlanadi.`)) return
  await api.del(`/training/standards/${s.id}`); form.value = null; view.value = null; await load(); toast("O'chirildi")
}
const userOpts = computed(() => [{ value: '', label: '— tanlanmagan —' }, ...props.meta.users.map((u: any) => ({ value: u.id, label: u.full_name }))])
</script>

<template>
  <div class="ts">
    <!-- umumiy holat -->
    <section class="sum">
      <div class="k"><span class="ki"><UiIcon name="shield" :size="18" /></span><div><b>{{ sum.n }}</b><small>standart · {{ sum.cats }} bo'lim</small></div></div>
      <div class="k"><span class="ring" :class="tone(sum.pct)" :style="{ '--p': sum.pct / 100 }"><i>{{ sum.pct }}%</i></span><div><b>{{ sum.pct }}%</b><small>o'rtacha tanishish</small></div></div>
      <div class="k" :class="{ warn: sum.pending }"><span class="ki"><UiIcon name="users" :size="18" /></span><div><b>{{ sum.pending }}</b><small>tanishish kutilmoqda</small></div></div>
      <div class="k"><span class="ki ok"><UiIcon name="check" :size="18" /></span><div><b>{{ sum.full }}</b><small>hamma tanishgan</small></div></div>
    </section>

    <div class="tool">
      <label class="srch"><UiIcon name="search" :size="16" /><input v-model="q" type="search" placeholder="Standartni qidirish" aria-label="Standartni qidirish" /></label>
      <div class="chips">
        <button type="button" :class="{ on: !cat }" @click="cat = ''">Hammasi <em>{{ active.length }}</em></button>
        <button v-for="c in cats" :key="c" type="button" :class="{ on: cat === c }" :style="{ '--cc': catColor(c === 'Bo\'limsiz' ? '' : c) }" @click="cat = cat === c ? '' : c">
          <i></i>{{ c }} <em>{{ active.filter(s => (s.category || 'Bo\'limsiz') === c).length }}</em></button>
      </div>
      <UiButton variant="brand" @click="openForm()"><UiIcon name="plus" :size="15" /> Yangi standart</UiButton>
    </div>

    <div class="grid">
      <article v-for="(s, i) in shown" :key="s.id" class="card" :style="{ '--cc': catColor(s.category), '--i': i }" tabindex="0" @click="openView(s)" @keydown.enter="openView(s)">
        <header>
          <span class="cat"><i></i>{{ s.category || "Bo'limsiz" }}</span>
          <span class="ver">v{{ s.version }}</span>
          <span v-if="s.file_view" class="att" :title="'Biriktirilgan material'"><UiIcon :name="s.file_kind === 'video' ? 'play' : s.file_kind === 'image' ? 'image' : 'paperclip'" :size="13" /></span>
        </header>
        <h3>{{ s.title }}</h3>
        <p class="pv"><template v-if="toSteps(s.body).length > 1"><b>{{ toSteps(s.body).length }} qadam:</b> {{ toSteps(s.body)[0] }}</template><template v-else>{{ s.body || 'Matn yozilmagan' }}</template></p>
        <div class="pr" :class="tone(pct(s))">
          <div class="bar"><i :style="{ width: pct(s) + '%' }"></i></div>
          <span><b>{{ s.acked }}</b>/{{ s.audience }} tanishgan</span>
          <button v-if="s.audience - s.acked > 0" type="button" class="lnk" @click.stop="openView(s, 'who')">{{ s.audience - s.acked }} kishi kutilmoqda →</button>
          <span v-else-if="s.audience" class="okt">✓ hammasi</span>
        </div>
        <footer>
          <span class="who"><UiAvatar v-if="s.responsible" :name="s.responsible.full_name" :src="s.responsible.avatar" :size="22" /><small>{{ s.responsible ? s.responsible.full_name : "Mas'ul tanlanmagan" }}</small></span>
          <small class="mut">{{ fmtDate(s.updated_at) }}</small>
        </footer>
      </article>
    </div>
    <UiEmpty v-if="loaded && !active.length" title="Hali standart yo'q" text="Qo'l yuvish, forma, harorat nazorati, kassa yopish kabi qoidalarni qadamma-qadam yozing — xodim o'qib «Tanishdim» deb tasdiqlaydi.">
      <UiButton variant="brand" @click="openForm()"><UiIcon name="plus" :size="15" /> Birinchi standart</UiButton></UiEmpty>
    <UiEmpty v-else-if="loaded && !shown.length" title="Topilmadi" text="Boshqa so'z bilan qidiring yoki filtrni olib tashlang." />

    <!-- KO'RISH -->
    <UiDrawer :open="!!view" :title="view?.title ?? ''" width="640px" @close="view = null">
      <template v-if="view">
        <div class="vh" :style="{ '--cc': catColor(view.category) }">
          <span class="cat"><i></i>{{ view.category || "Bo'limsiz" }}</span><span class="ver">v{{ view.version }}</span>
          <small>yangilangan {{ fmtDate(view.updated_at) }}</small>
        </div>
        <div class="meta">
          <span><small>Mas'ul</small><b>{{ view.responsible?.full_name ?? '—' }}</b></span>
          <span><small>Kim uchun</small><b>{{ audText(view) }}</b></span>
          <span><small>Tanishgan</small><b>{{ view.acked }} / {{ view.audience }}</b></span>
        </div>
        <nav class="vt">
          <button type="button" :class="{ on: vtab === 'rule' }" @click="vtab = 'rule'">Qoida</button>
          <button type="button" :class="{ on: vtab === 'who' }" @click="vtab = 'who'">Kim tanishdi <em :class="{ bad: view.audience - view.acked }">{{ view.acked }}/{{ view.audience }}</em></button>
        </nav>

        <template v-if="vtab === 'rule'">
          <ol v-if="toSteps(view.body).length > 1" class="steps"><li v-for="(st, k) in toSteps(view.body)" :key="k"><span>{{ k + 1 }}</span><p>{{ st }}</p></li></ol>
          <p v-else class="para">{{ view.body || 'Matn yozilmagan' }}</p>
          <MediaView v-if="view.file_view" :media="view.file_view" label="Materialni ochish" />
        </template>

        <template v-else>
          <div class="pr big" :class="tone(pct(view))"><div class="bar"><i :style="{ width: pct(view) + '%' }"></i></div><span><b>{{ pct(view) }}%</b> tanishgan</span></div>
          <div class="who-t">
            <label class="srch sm"><UiIcon name="search" :size="15" /><input v-model="whoQ" type="search" placeholder="Xodim yoki lavozim" /></label>
            <UiButton v-if="pend.length" size="s" variant="brand" :loading="reminding" @click="remind(view)"><UiIcon name="bell" :size="14" /> {{ pend.length }} kishiga eslatish</UiButton>
          </div>
          <p v-if="rows === null" class="mut">Yuklanmoqda…</p>
          <div v-for="r in whoShown" :key="r.user.id" class="wr" :class="{ ok: r.acked_at }">
            <UiAvatar :name="r.user.full_name" :src="r.user.avatar" :size="34" />
            <span class="wn"><b>{{ r.user.full_name }}</b><small>{{ [r.user.position, r.user.branch].filter(Boolean).join(' · ') || r.user.phone }}</small></span>
            <span v-if="r.acked_at" class="st ok">✓ {{ fmtDate(r.acked_at) }}</span><span v-else class="st no">Tanishmagan</span>
          </div>
          <UiEmpty v-if="rows && !rows.length" title="Bu standart hech kimga biriktirilmagan" text="«Tahrirlash» → «Kim tanishishi kerak»." />
        </template>
      </template>
      <template #footer>
        <UiButton variant="ghost" @click="newVersion(view)">Yangi versiya</UiButton><span style="flex: 1"></span>
        <UiButton variant="secondary" @click="openForm(view)"><UiIcon name="edit" :size="14" /> Tahrirlash</UiButton>
      </template>
    </UiDrawer>

    <!-- TAHRIRLASH -->
    <UiDrawer :open="!!form" :title="form?.id ? 'Standartni tahrirlash' : 'Yangi standart'" width="640px" @close="form = null">
      <template v-if="form">
        <UiInput v-model="form.title" label="Nomi" placeholder="Masalan: Qo'l yuvish qoidasi" />
        <div class="g2">
          <UiSelect :model-value="form.responsible_id ?? ''" label="Mas'ul (tekshiradi)" :options="userOpts" @update:model-value="(v) => (form.responsible_id = v || null)" />
          <label class="fld"><span>Bo'lim</span><input v-model="form.category" list="tr-cats2" placeholder="Gigiyena, Oshxona, Kassa…" /><datalist id="tr-cats2"><option v-for="c in allCats" :key="c" :value="c" /></datalist></label>
        </div>
        <div class="cq"><button v-for="c in allCats" :key="c" type="button" :class="{ on: form.category === c }" :style="{ '--cc': catColor(c) }" @click="form.category = c"><i></i>{{ c }}</button></div>

        <div class="sh"><b>Qadamlar</b><small>Har qadam — bitta aniq harakat. Bir nechta qatorli matnni qo'ysangiz, o'zi qadamlarga bo'linadi.</small></div>
        <ol class="ed">
          <li v-for="(st, k) in form.steps" :key="k">
            <span class="n">{{ k + 1 }}</span>
            <textarea v-model="form.steps[k]" rows="1" :placeholder="k === 0 ? 'Masalan: Ishni boshlashdan oldin qo\'lni 20 soniya sovun bilan yuving' : 'Keyingi qadam'" @paste="pasteSteps(k, $event)" @keydown.enter.exact.prevent="addStep(k)"></textarea>
            <span class="ea">
              <button type="button" :disabled="k === 0" aria-label="Yuqoriga" @click="moveStep(k, -1)">↑</button>
              <button type="button" :disabled="k === form.steps.length - 1" aria-label="Pastga" @click="moveStep(k, 1)">↓</button>
              <button type="button" :disabled="form.steps.length === 1" aria-label="O'chirish" @click="form.steps.splice(k, 1)"><UiIcon name="x" :size="14" /></button>
            </span>
          </li>
        </ol>
        <UiButton variant="ghost" size="s" @click="addStep()"><UiIcon name="plus" :size="14" /> Qadam qo'shish</UiButton>

        <div class="sh"><b>Rasm, video yoki PDF</b><small>ixtiyoriy — masalan to'g'ri bajarish videosi</small></div>
        <MediaView v-if="form.file_view && !pending" :media="form.file_view" label="Joriy materialni ochish" />
        <UiDropzone accept="image/*,video/*,application/pdf" :label="pending ? '✓ ' + pending.name : 'Fayl yuklash'" @files="(f) => (pending = f[0])" />
        <UiInput v-model="form.file_url" placeholder="yoki havola: Google Drive, YouTube, PDF manzili" />
        <div v-if="upPct !== null" class="upb"><i :style="{ width: upPct + '%' }"></i></div>

        <div class="sh"><b>Kim tanishishi kerak</b></div>
        <AudiencePicker v-model="aud" :meta="meta" />
        <p v-if="form.id" class="hint">💡 Qoidaning mazmuni o'zgargan bo'lsa, saqlagach «Yangi versiya» tugmasini bosing — hamma qaytadan tanishib chiqadi.</p>
      </template>
      <template #footer>
        <UiButton v-if="form?.id" variant="danger" aria-label="O'chirish" @click="remove(form)"><UiIcon name="trash" :size="14" /></UiButton><span style="flex: 1"></span>
        <UiButton variant="ghost" @click="form = null">Bekor</UiButton><UiButton variant="brand" :loading="saving" @click="save">Saqlash</UiButton>
      </template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.ts { display: flex; flex-direction: column; gap: 14px; }
/* umumiy holat */
.sum { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.k { display: flex; align-items: center; gap: 12px; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k div { display: flex; flex-direction: column; min-width: 0; } .k b { font: 600 22px/1.1 var(--font-brand); letter-spacing: -.02em; } .k small { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.k.warn b { color: var(--warn); }
.ki { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; flex-shrink: 0; color: var(--accent); background: color-mix(in srgb, var(--accent) 13%, transparent); }
.ki.ok { color: var(--ok); background: color-mix(in srgb, var(--ok) 14%, transparent); } .k.warn .ki { color: var(--warn); background: color-mix(in srgb, var(--warn) 14%, transparent); }
.ring { --c: var(--accent); width: 40px; height: 40px; border-radius: 50%; flex-shrink: 0; position: relative; background: conic-gradient(var(--c) calc(var(--p) * 360deg), var(--surface-3) 0); }
.ring::after { content: ''; position: absolute; inset: 5px; border-radius: 50%; background: var(--surface); }
.ring i { display: none; } .ring.ok { --c: var(--ok); } .ring.low { --c: var(--danger); }
/* asboblar */
.tool { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.srch { display: flex; align-items: center; gap: 8px; min-height: var(--touch); padding: 0 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--muted); flex: 0 1 260px; min-width: 180px; }
.srch:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.srch input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-size: var(--fs-s); }
.srch.sm { flex: 1 1 200px; min-height: 36px; }
.chips { display: flex; gap: 6px; flex: 1; min-width: 0; overflow-x: auto; scrollbar-width: none; padding: 2px 0; } .chips::-webkit-scrollbar { display: none; }
.chips button, .cq button { --cc: var(--accent); flex-shrink: 0; display: inline-flex; align-items: center; gap: 6px; min-height: 34px; padding: 0 12px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; transition: background-color .2s, border-color .2s, color .2s; }
.chips button i, .cq button i { width: 8px; height: 8px; border-radius: 50%; background: var(--cc); }
.chips button em { font-style: normal; font-size: 11px; color: var(--muted); }
.chips button.on, .cq button.on { background: color-mix(in srgb, var(--cc) 14%, var(--surface)); border-color: color-mix(in srgb, var(--cc) 45%, var(--line)); color: var(--ink); }
/* kartalar */
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); gap: 12px; }
.card { --cc: var(--accent); position: relative; display: flex; flex-direction: column; gap: 8px; padding: 14px 16px 12px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); cursor: pointer; overflow: hidden; outline: 0;
  transition: transform .3s cubic-bezier(.2,.8,.2,1), border-color .3s, box-shadow .3s; animation: up .55s calc(var(--i) * 40ms) cubic-bezier(.2,.8,.2,1) both; }
.card::before { content: ''; position: absolute; inset: 0 auto 0 0; width: 3px; background: var(--cc); opacity: .8; }
.card:hover, .card:focus-visible { transform: translateY(-2px); border-color: color-mix(in srgb, var(--cc) 45%, var(--line)); box-shadow: var(--shadow); }
@keyframes up { from { opacity: 0; transform: translateY(10px); } }
.card header, .vh { display: flex; align-items: center; gap: 6px; }
.cat { --cc2: var(--cc); display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 99px; font-size: 12px; font-weight: 700; color: var(--cc2); background: color-mix(in srgb, var(--cc2) 13%, transparent); }
.cat i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.ver { font: 700 11px var(--font-mono); color: var(--muted); border: 1px solid var(--line); border-radius: 6px; padding: 1px 6px; }
.att { margin-left: auto; color: var(--muted); display: grid; place-items: center; width: 24px; height: 24px; border-radius: 7px; background: var(--surface-2); }
.card h3 { margin: 2px 0 0; font-size: var(--fs-m); font-weight: 750; line-height: 1.3; letter-spacing: -.01em; }
.pv { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; min-height: 2.9em; }
.pv b { color: var(--ink); }
.pr { --bc: var(--accent); display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: var(--fs-xs); color: var(--muted); }
.pr.ok { --bc: var(--ok); } .pr.low { --bc: var(--danger); }
.pr .bar { flex: 1 1 100%; height: 6px; border-radius: 4px; background: var(--surface-3); overflow: hidden; }
.pr .bar i { display: block; height: 100%; border-radius: inherit; background: var(--bc); transition: width .8s cubic-bezier(.2,.8,.2,1); }
.pr b { color: var(--ink); font-size: var(--fs-s); }
.lnk { margin-left: auto; border: 0; background: transparent; color: var(--danger); font: inherit; font-weight: 700; cursor: pointer; padding: 0; }
.okt { margin-left: auto; color: var(--ok); font-weight: 700; }
.card footer { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-top: 8px; border-top: 1px solid var(--line-2); margin-top: auto; }
.who { display: flex; align-items: center; gap: 6px; min-width: 0; } .who small { font-size: 12px; color: var(--ink-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mut { color: var(--muted); font-size: 12px; }
/* ko'rish */
.vh { --cc: var(--accent); margin-top: -4px; } .vh small { color: var(--muted); font-size: 12px; margin-left: auto; }
.meta { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.meta span { display: flex; flex-direction: column; gap: 2px; padding: 9px 11px; border-radius: 12px; background: var(--surface-2); min-width: 0; }
.meta small { font-size: 11px; color: var(--muted); font-weight: 700; } .meta b { font-size: var(--fs-s); overflow: hidden; text-overflow: ellipsis; }
.vt { display: flex; gap: 4px; border-bottom: 1px solid var(--line); }
.vt button { position: relative; border: 0; background: transparent; padding: 10px 12px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; display: inline-flex; gap: 6px; align-items: center; }
.vt button::after { content: ''; position: absolute; left: 8px; right: 8px; bottom: -1px; height: 2.5px; border-radius: 2px; background: var(--grad); transform: scaleX(0); transition: transform .3s cubic-bezier(.2,.8,.2,1); }
.vt button.on { color: var(--ink); } .vt button.on::after { transform: scaleX(1); }
.vt em { font-style: normal; font-size: 11px; padding: 1px 7px; border-radius: 99px; background: color-mix(in srgb, var(--ok) 15%, transparent); color: var(--ok); } .vt em.bad { background: color-mix(in srgb, var(--danger) 13%, transparent); color: var(--danger); }
.steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; counter-reset: s; }
.steps li { display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: 14px; background: var(--surface-2); border: 1px solid var(--line-2); }
.steps li span { flex-shrink: 0; width: 28px; height: 28px; border-radius: 9px; display: grid; place-items: center; font-weight: 800; font-size: 13px; color: #fff; background: var(--grad); }
.steps li p { margin: 3px 0 0; line-height: 1.5; color: var(--ink); font-size: var(--fs-b); }
.para { margin: 0; line-height: 1.6; white-space: pre-line; }
.pr.big { font-size: var(--fs-s); } .pr.big .bar { height: 8px; }
.who-t { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.wr { display: flex; align-items: center; gap: 10px; padding: 9px 2px; border-bottom: 1px solid var(--line-2); }
.wn { flex: 1; min-width: 0; display: flex; flex-direction: column; } .wn b { font-size: var(--fs-s); } .wn small { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.st { flex-shrink: 0; font-size: 12px; font-weight: 800; padding: 3px 10px; border-radius: 99px; }
.st.ok { color: var(--ok); background: color-mix(in srgb, var(--ok) 13%, transparent); } .st.no { color: var(--danger); background: color-mix(in srgb, var(--danger) 12%, transparent); }
/* tahrirlash */
.g2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; align-items: end; }
.fld { display: flex; flex-direction: column; gap: 6px; } .fld span { font-size: 13px; font-weight: 700; color: var(--ink-2); }
.fld input { width: 100%; box-sizing: border-box; border: 1px solid var(--line); border-radius: var(--radius); padding: 0 12px; font: inherit; background: var(--surface); color: var(--ink); min-height: var(--touch); }
.cq { display: flex; gap: 6px; flex-wrap: wrap; margin-top: -2px; } .cq button { min-height: 30px; font-size: 12px; }
.sh { display: flex; flex-direction: column; gap: 2px; margin-top: 6px; } .sh b { font-size: 13px; color: var(--ink-2); } .sh small { font-size: 12px; color: var(--muted); }
.ed { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ed li { display: flex; align-items: flex-start; gap: 8px; }
.ed .n { flex-shrink: 0; width: 28px; height: 28px; margin-top: 6px; border-radius: 9px; display: grid; place-items: center; font-weight: 800; font-size: 12px; color: var(--accent); background: var(--accent-tint); }
.ed textarea { flex: 1; min-width: 0; resize: vertical; min-height: 40px; field-sizing: content; border: 1px solid var(--line); border-radius: var(--radius); padding: 9px 12px; font: inherit; line-height: 1.45; background: var(--surface); color: var(--ink); }
.ed textarea:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.ea { display: flex; gap: 2px; margin-top: 4px; }
.ea button { width: 30px; height: 32px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); cursor: pointer; display: grid; place-items: center; font-weight: 800; }
.ea button:disabled { opacity: .35; cursor: default; }
.upb { height: 6px; border-radius: 4px; background: var(--surface-3); overflow: hidden; } .upb i { display: block; height: 100%; background: var(--grad); }
.hint { margin: 4px 0 0; font-size: 12px; color: var(--muted); line-height: 1.5; }
@media (max-width: 1100px) { .sum { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 600px) {
  .tool { gap: 8px; } .srch { flex: 1 1 100%; } .tool > :last-child { flex: 1 1 100%; }
  .chips { flex: 1 1 100%; }
  .k { padding: 10px 12px; gap: 10px; } .k b { font-size: 19px; } .k small { white-space: normal; line-height: 1.25; } .ki, .ring { width: 34px; height: 34px; }
  .meta { grid-template-columns: 1fr 1fr; } .meta span:last-child { grid-column: 1 / -1; }
  .g2 { grid-template-columns: 1fr; }
  .ea { flex-direction: column; } .ea button { height: 26px; width: 28px; }
}
@media (prefers-reduced-motion: reduce) { .card { animation: none; } }
</style>
