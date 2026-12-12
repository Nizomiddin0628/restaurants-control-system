<script setup lang="ts">
/**
 * Chek-list shabloni: nomi va turi, bandlar (sarlavha, 📷 rasm majburiy, standartga havola), jadval va muddat,
 * qaysi filiallarda, kim bajaradi, kim nazorat qiladi. Saqlangach bugungi boshlanmagan chek-listlar darhol yangilanadi.
 */
import { computed, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiIcon, UiInput, UiSelect, toast } from '@restopos/ui'
import AudiencePicker from '@/components/training/AudiencePicker.vue'
import '@/components/training/tr.css'
import { WD_SHORT } from './cl'

/** value: null — yopiq; {} — yangi; { id } — tahrirlash */
const props = defineProps<{ value: any | null; meta: any; standards: { id: number; title: string }[] }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved'): void }>()

type Row = { text: string; is_heading: boolean; photo_required: boolean; standard_id: number | null; std?: boolean }
const f = ref<any>(null)
const saving = ref(false)
watch(() => props.value, async (v) => {
  if (!v) { f.value = null; return }
  const d = v.id ? await api.get<any>(`/checklists/templates/${v.id}`) : null
  f.value = d
    ? { ...d, everyone: !d.roles.length && !d.positions.length && !d.user_ids.length, items: d.items.map((i: any) => ({ ...i, std: !!i.standard_id })) }
    : { name: '', kind: 'other', description: '', branch_ids: [], roles: [], positions: [], user_ids: [], everyone: false, responsible_id: null, freq: 'daily', weekdays: [0],
        day_of_month: 1, due_time: '10:00', items: [{ text: '', is_heading: false, photo_required: false, standard_id: null }, { text: '', is_heading: false, photo_required: false, standard_id: null }] }
}, { immediate: true })

const aud = computed({
  get: () => ({ everyone: f.value.everyone, roles: f.value.roles, positions: f.value.positions, user_ids: f.value.user_ids }),
  set: (v: any) => Object.assign(f.value, { everyone: v.everyone, roles: v.roles, positions: v.positions, user_ids: v.user_ids }),
})
const userOpts = computed(() => [{ value: '', label: '— tanlanmagan —' }, ...(props.meta?.users ?? []).map((u: any) => ({ value: u.id, label: u.full_name }))])
const stdOpts = computed(() => [{ value: '', label: '— bog\'lanmagan —' }, ...props.standards.map(s => ({ value: s.id, label: s.title }))])
const stepNo = (k: number) => f.value.items.slice(0, k + 1).reduce((n: number, r: Row) => (r.is_heading ? 0 : n + 1), 0)
const toggle = <T,>(arr: T[], x: T) => (arr.includes(x) ? arr.filter(a => a !== x) : [...arr, x])

function addRow(i?: number, h = false) { f.value.items.splice(i === undefined ? f.value.items.length : i + 1, 0, { text: '', is_heading: h, photo_required: false, standard_id: null }) }
function move(i: number, d: number) { const a = f.value.items, j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]] }
function paste(i: number, e: ClipboardEvent) {
  const t = e.clipboardData?.getData('text') ?? ''
  if (!t.includes('\n')) return
  e.preventDefault()                         // ko'p qatorli matn → har qator alohida band («# » bilan — sarlavha)
  const rows = t.split(/\r?\n/).map(l => l.trim()).filter(Boolean).map(l => {
    const h = l.startsWith('#'); const text = l.replace(/^#+\s*/, '').replace(/^\s*(\d+\s*[.)]|[-•*–—])\s*/, '')
    return { text, is_heading: h, photo_required: false, standard_id: null }
  })
  f.value.items.splice(i, 1, ...rows)
}
async function save() {
  const v = f.value
  if (!v.name.trim()) { toast('Chek-list nomini yozing', 'danger'); return }
  if (!v.items.some((r: Row) => !r.is_heading && r.text.trim())) { toast('Kamida bitta band yozing', 'danger'); return }
  if (v.freq === 'weekly' && !v.weekdays.length) { toast('Haftaning kamida bitta kunini tanlang', 'danger'); return }
  if (!v.everyone && !v.roles.length && !v.positions.length && !v.user_ids.length) { toast('Kim bajarishini tanlang yoki «Barcha xodimlar»ni yoqing', 'danger'); return }
  // «Barcha xodimlar» — ro'yxatlar bo'sh saqlanadi (filialdagi har bir xodim)
  const who = v.everyone ? { roles: [], positions: [], user_ids: [] } : { roles: v.roles, positions: v.positions, user_ids: v.user_ids }
  const data = { name: v.name, kind: v.kind, description: v.description, branch_ids: v.branch_ids, ...who,
    responsible_id: v.responsible_id || null, freq: v.freq, weekdays: v.weekdays, day_of_month: Number(v.day_of_month) || 1, due_time: v.due_time,
    items: v.items.filter((r: Row) => r.text.trim()).map((r: Row) => ({ text: r.text, is_heading: r.is_heading, photo_required: r.photo_required, standard_id: r.standard_id ? Number(r.standard_id) : null })) }
  saving.value = true
  try {
    if (v.id) await api.put(`/checklists/templates/${v.id}`, data); else await api.post('/checklists/templates', data)
    toast(v.id ? 'Saqlandi — bugungi boshlanmagan chek-listlar yangilandi' : 'Chek-list qo\'shildi — filiallarda bugundan boshlab chiqadi')
    emit('saved')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { saving.value = false }
}
async function remove() {
  if (!confirm(`«${f.value.name}» o'chirilsinmi? Bajarilgan chek-listlar tarixi saqlanadi, bugungi boshlanmaganlari olib tashlanadi.`)) return
  try { await api.del(`/checklists/templates/${f.value.id}`); toast("O'chirildi"); emit('saved') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
</script>

<template>
  <UiDrawer :open="!!f" :title="f?.id ? 'Chek-listni tahrirlash' : 'Yangi chek-list'" width="760px" @close="emit('close')">
    <template v-if="f && meta">
      <UiInput v-model="f.name" label="Nomi" placeholder="Masalan: Smena ochilish chek-listi" />
      <div class="grp"><span class="lb">Turi</span>
        <div class="chips"><button v-for="k in meta.kinds" :key="k.value" type="button" class="ch" :class="{ on: f.kind === k.value }" @click="f.kind = k.value">{{ k.icon }} {{ k.label }}</button></div></div>
      <UiInput v-model="f.description" label="Qisqa tavsif (ixtiyoriy)" placeholder="Nima uchun va qachon bajariladi" />

      <div class="sh"><b>Bandlar</b><small>Har band — bitta aniq ish. «H» — sarlavha, — rasm bilan tasdiqlanadi. Ko'p qatorli matnni qo'ysangiz, o'zi bandlarga bo'linadi.</small></div>
      <ol class="ed">
        <li v-for="(r, k) in f.items" :key="k" :class="{ h: r.is_heading }">
          <div class="r1">
            <button type="button" class="n" :title="r.is_heading ? 'Bandga aylantirish' : 'Sarlavhaga aylantirish'" :aria-label="r.is_heading ? 'Bandga aylantirish' : 'Sarlavhaga aylantirish'" @click="r.is_heading = !r.is_heading">{{ r.is_heading ? 'H' : stepNo(k) }}</button>
            <textarea v-model="r.text" rows="1" maxlength="300" :placeholder="r.is_heading ? 'Sarlavha, masalan: Oshxona' : 'Masalan: Sovutgich harorati yozildi'" :aria-label="`Band ${k + 1}`" @paste="paste(k, $event)" @keydown.enter.exact.prevent="addRow(k)"></textarea>
            <span class="ea">
              <button v-if="!r.is_heading" type="button" class="ph" :class="{ on: r.photo_required }" :aria-pressed="r.photo_required" title="Rasm bilan tasdiqlansin" @click="r.photo_required = !r.photo_required"><UiIcon name="camera" :size="16" /></button>
              <button v-if="!r.is_heading && standards.length" type="button" class="ph" :class="{ on: r.std || r.standard_id }" title="Standartga bog'lash" @click="r.std = !r.std"><UiIcon name="book" :size="16" /></button>
              <button type="button" :disabled="k === 0" aria-label="Yuqoriga" @click="move(k, -1)">↑</button>
              <button type="button" :disabled="k === f.items.length - 1" aria-label="Pastga" @click="move(k, 1)">↓</button>
              <button type="button" :disabled="f.items.length === 1" aria-label="Bandni o'chirish" @click="f.items.splice(k, 1)"><UiIcon name="x" :size="14" /></button>
            </span>
          </div>
          <UiSelect v-if="(r.std || r.standard_id) && !r.is_heading" :model-value="r.standard_id ?? ''" :options="stdOpts" class="std" @update:model-value="(v) => (r.standard_id = v ? Number(v) : null)" />
        </li>
      </ol>
      <div class="addr"><UiButton variant="ghost" size="s" @click="addRow()"><UiIcon name="plus" :size="14" /> Band</UiButton><UiButton variant="ghost" size="s" @click="addRow(undefined, true)"><UiIcon name="plus" :size="14" /> Sarlavha</UiButton></div>

      <div class="sh"><b>Jadval</b></div>
      <div class="seg">
        <button type="button" :class="{ on: f.freq === 'daily' }" @click="f.freq = 'daily'">Har kuni</button>
        <button type="button" :class="{ on: f.freq === 'weekly' }" @click="f.freq = 'weekly'">Hafta kunlari</button>
        <button type="button" :class="{ on: f.freq === 'monthly' }" @click="f.freq = 'monthly'">Oyda bir</button>
      </div>
      <div v-if="f.freq === 'weekly'" class="chips"><button v-for="(d, i) in WD_SHORT" :key="i" type="button" class="ch day" :class="{ on: f.weekdays.includes(i) }" @click="f.weekdays = toggle(f.weekdays, i)">{{ d }}</button></div>
      <div class="g2">
        <UiInput v-if="f.freq === 'monthly'" v-model="f.day_of_month" type="number" min="1" max="28" label="Oyning nechanchi kuni (1–28)" />
        <UiInput v-model="f.due_time" type="time" label="Qachongacha bajarilsin" />
      </div>

      <div class="sh"><b>Qaysi filiallarda</b></div>
      <div class="chips">
        <button type="button" class="ch" :class="{ on: !f.branch_ids.length }" @click="f.branch_ids = []">Barcha filiallar</button>
        <button v-for="b in meta.branches" :key="b.id" type="button" class="ch" :class="{ on: f.branch_ids.includes(b.id) }" @click="f.branch_ids = toggle(f.branch_ids, b.id)">{{ b.name }}</button>
      </div>

      <div class="sh"><b>Kim bajaradi</b><small>«Barcha xodimlar» — filialdagi har bir xodim bajara oladi. Odatda rol yoki lavozim tanlanadi: smena menejeri, oshpaz…</small></div>
      <AudiencePicker v-model="aud" :meta="meta" />
      <UiSelect :model-value="f.responsible_id ?? ''" label="Kim nazorat qiladi (kechiksa unga Telegram xabar)" :options="userOpts" @update:model-value="(v) => (f.responsible_id = v || null)" />
    </template>
    <template #footer>
      <UiButton v-if="f?.id" variant="danger" aria-label="Chek-listni o'chirish" @click="remove"><UiIcon name="trash" :size="14" /></UiButton><span style="flex: 1"></span>
      <UiButton variant="ghost" @click="emit('close')">Bekor</UiButton><UiButton variant="brand" :loading="saving" @click="save">Saqlash</UiButton>
    </template>
  </UiDrawer>
</template>

<style scoped>
.grp { display: flex; flex-direction: column; gap: 8px; } .lb { font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.ch { min-height: 36px; padding: 0 12px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface); font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); cursor: pointer; }
.ch.on { background: var(--accent-tint); border-color: var(--accent); color: var(--ink); } .ch.day { min-width: 3em; }
.sh { display: flex; flex-direction: column; gap: 2px; margin-top: 6px; } .sh b { font-size: var(--fs-b); } .sh small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.ed { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ed li { display: flex; flex-direction: column; gap: 6px; }
.r1 { display: flex; gap: 8px; align-items: flex-start; flex-wrap: wrap; }
.n { flex-shrink: 0; width: 2.1em; height: 2.1em; border-radius: 9px; border: 0; display: grid; place-items: center; font: inherit; font-weight: 800; font-size: var(--fs-s); color: #fff; background: var(--grad); cursor: pointer; }
.ed li.h .n { background: var(--surface-3); color: var(--ink); border: 1px solid var(--line); }
.r1 textarea { flex: 1 1 12em; min-width: 0; min-height: 40px; padding: 9px 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; line-height: 1.4; resize: none; field-sizing: content; }
.ed li.h textarea { font-weight: 800; background: var(--surface-2); }
.r1 .n, .ea { margin-top: 4px; }
.r1 textarea:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.ea { display: flex; gap: 2px; flex-shrink: 0; }
.ea button { width: 32px; height: 32px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); cursor: pointer; display: grid; place-items: center; font: inherit; }
.ea button:disabled { opacity: .35; cursor: default; }
.ea .ph { filter: grayscale(1); opacity: .55; } .ea .ph.on { filter: none; opacity: 1; background: var(--accent-tint); border-color: var(--accent); }
.std { margin-left: 2.6em; }
.addr { display: flex; gap: 8px; flex-wrap: wrap; }
.seg { display: flex; gap: 4px; padding: 4px; background: var(--surface-3); border-radius: 12px; align-self: flex-start; max-width: 100%; overflow-x: auto; }
.seg button { min-height: 38px; padding: 0 14px; border: 0; border-radius: 9px; background: transparent; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; white-space: nowrap; }
.seg button.on { background: var(--surface); color: var(--ink); box-shadow: 0 1px 3px rgba(0, 0, 0, .12); }
.g2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12em), 1fr)); gap: 12px; }
@media (max-width: 600px) { .r1 textarea { flex-basis: calc(100% - 3em); } .ea { margin: 0 0 0 2.7em; } .ea button { width: 34px; height: 34px; } .std { margin-left: 0; } }
</style>
