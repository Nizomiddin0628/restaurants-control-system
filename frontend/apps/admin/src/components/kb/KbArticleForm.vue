<script setup lang="ts">
/**
 * Standartni yozish/tahrirlash: bo'lim va mavzu, matn (sarlavha + qadamlar), material, kim tanishishi kerak, qoralama.
 * Matn bazada oddiy matn bo'lib saqlanadi: har qator — qadam, «# » bilan boshlansa — sarlavha.
 */
import { computed, ref, watch } from 'vue'
import { KINDS, type KbKind } from '@/components/kb/kinds'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiDropzone, UiIcon, UiInput, UiSelect, UiToggle, toast } from '@restopos/ui'
import AudiencePicker from '@/components/training/AudiencePicker.vue'
import MediaView from '@/components/training/MediaView.vue'
import { isUrl, uploadWithProgress } from '@/components/training/upload'
import { catColor, fromRows, toBlocks, toRows, type Row } from '@/components/training/steps'

/** value: null — yopiq; { id? … } — tahrirlanayotgan standart (id yo'q bo'lsa yangi) */
const props = withDefaults(defineProps<{ value: any | null; meta: any; spaces: any[]; kind?: KbKind }>(), { kind: 'standards' })
const W = computed(() => KINDS[props.kind])
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved', id: number): void; (e: 'removed'): void }>()

const f = ref<any>(null)
const pending = ref<File | null>(null)
const upPct = ref<number | null>(null)
const saving = ref(false)
watch(() => props.value, (v) => {
  pending.value = null
  if (!v) { f.value = null; return }
  const rows = toRows(v.body)
  f.value = { id: v.id, title: v.title ?? '', space_id: v.space_id ?? '', category: v.category ?? '', rows: rows.length ? rows : [{ h: false, text: '' }, { h: false, text: '' }],
    file_url: v.file_url ?? '', file_view: v.file_view ?? null, responsible_id: v.responsible_id ?? null, is_draft: !!v.is_draft,
    roles: v.roles ?? [], positions: v.positions ?? [], user_ids: v.user_ids ?? [], everyone: v.everyone ?? true }
}, { immediate: true })

const aud = computed({ get: () => f.value, set: (v) => Object.assign(f.value, v) })
const spaceOpts = computed(() => [...(W.value.orphan ? [{ value: '', label: "— Bo'limsiz —" }] : []), ...props.spaces.map(s => ({ value: s.id, label: `${s.icon ? s.icon + ' ' : ''}${s.name}` }))])
const userOpts = computed(() => [{ value: '', label: '— tanlanmagan —' }, ...(props.meta?.users ?? []).map((u: any) => ({ value: u.id, label: u.full_name }))])
const topics = computed<string[]>(() => props.spaces.find(s => s.id === Number(f.value?.space_id))?.topics ?? [])
const stepNo = (k: number) => f.value.rows.slice(0, k + 1).reduce((n: number, r: Row) => (r.h ? 0 : r.img ? n : n + 1), 0)

/** v66: rasm qo'shish — telefonda kamera ham ochiladi. Ketma-ket rasmlar standartda katakchada yonma-yon turadi. */
const imgBusy = ref(false)
async function addImages(e: Event, at?: number) {
  const input = e.target as HTMLInputElement
  const files = [...(input.files ?? [])].slice(0, 12)
  if (!files.length) return
  imgBusy.value = true
  try {
    const rows: Row[] = []
    for (const file of files) {
      const r = await uploadWithProgress<{ url: string }>(`/training/kb/image`, file, undefined, { kind: props.kind })
      rows.push({ h: false, text: '', img: { src: r.url, title: '', cap: '' } })
    }
    const empty = f.value.rows.length === 1 && !f.value.rows[0].text.trim() && !f.value.rows[0].img
    if (empty) f.value.rows = rows
    else f.value.rows.splice(at === undefined ? f.value.rows.length : at + 1, 0, ...rows)
    toast(rows.length > 1 ? `${rows.length} ta rasm qo'shildi — sarlavha va izoh yozing` : "Rasm qo'shildi — sarlavha va izoh yozing")
  } catch (err: any) { toast(err.detail ?? 'Rasm yuklanmadi', 'danger') } finally { imgBusy.value = false; input.value = '' }
}

function addRow(i?: number, h = false) { f.value.rows.splice(i === undefined ? f.value.rows.length : i + 1, 0, { h, text: '' }) }
function moveRow(i: number, d: number) { const a = f.value.rows, j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]] }
function pasteRows(i: number, e: ClipboardEvent) {
  const t = e.clipboardData?.getData('text') ?? ''
  if (!t.includes('\n')) return
  e.preventDefault()                       // bir nechta qatorli matn → har qator alohida qadam (yoki sarlavha)
  f.value.rows.splice(i, 1, ...toBlocks(t).map(b => ({ h: b.h, text: b.text })))
}

/** Tayyor hujjatdan (Word .docx yoki .txt) matnni olish: nomi va qadamlar muharrirga tushadi, saqlashdan oldin ko'rib chiqiladi */
const importing = ref(false)
async function importFile(e: Event) {
  const input = e.target as HTMLInputElement, file = input.files?.[0]
  if (!file) return
  importing.value = true
  try {
    const r = await uploadWithProgress<{ title: string; body: string; lines: number }>('/training/standards/parse-file', file)
    const rows = toRows(r.body)
    const cur = f.value.rows.filter((x: Row) => x.text.trim())
    // nomi bo'sh bo'lsa — fayl nomi standart nomi bo'ladi; aks holda fayl nomi sarlavha bo'lib, matn oxiriga qo'shiladi
    const asHead = !!f.value.title.trim() && f.value.title.trim() !== r.title
    if (!f.value.title.trim()) f.value.title = r.title
    f.value.rows = [...cur, ...(asHead ? [{ h: true, text: r.title }] : []), ...rows]
    if (!f.value.rows.length) f.value.rows = [{ h: false, text: '' }]
    toast(`Fayldan ${rows.length} qator olindi — ko'rib chiqib, saqlang`)
  } catch (err: any) { toast(err.detail ?? 'Faylni o\'qib bo\'lmadi', 'danger') } finally { importing.value = false; input.value = '' }
}

async function save() {
  const v = f.value
  if (!v.title.trim()) { toast(`${W.value.One} nomini yozing`, 'danger'); return }
  if (!W.value.orphan && !v.space_id) { toast("Bo'limni tanlang", 'danger'); return }
  const body = fromRows(v.rows)
  if (!body.replace(/^# .*$/gm, '').trim()) { toast('Kamida bitta qadam yozing', 'danger'); return }
  if (v.file_url && !isUrl(v.file_url)) { toast('Havola https:// bilan boshlanishi kerak', 'danger'); return }
  const data = { title: v.title.trim(), space_id: v.space_id ? Number(v.space_id) : null, category: (v.category || '').trim(), body, file_url: (v.file_url || '').trim(),
    responsible_id: v.responsible_id || null, is_active: true, is_draft: v.is_draft, roles: v.roles, positions: v.positions, user_ids: v.user_ids, everyone: v.everyone }
  saving.value = true
  try {
    const r = v.id ? await api.put<any>(`/training/standards/${v.id}`, data) : await api.post<any>('/training/standards', data)
    if (pending.value) { upPct.value = 0; await uploadWithProgress(`/training/standards/${r.id}/file`, pending.value, p => (upPct.value = p)) }
    toast(v.id ? 'Saqlandi' : v.is_draft ? 'Qoralama saqlandi' : `${W.value.One} qo'shildi — xodimlar ko'radi`)
    emit('saved', r.id)
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { upPct.value = null; saving.value = false }
}
async function remove() {
  if (!confirm(`«${f.value.title}» o'chirilsinmi? Tanishganlar tarixi saqlanadi.`)) return
  try { await api.del(`/training/standards/${f.value.id}`); toast("O'chirildi"); emit('removed') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
</script>

<template>
  <UiDrawer :open="!!f" :title="f?.id ? `${W.One}ni tahrirlash` : `Yangi ${W.one}`" width="680px" @close="emit('close')">
    <template v-if="f">
      <UiInput v-model="f.title" label="Nomi" :placeholder="W.ph" />
      <div class="g2">
        <UiSelect :model-value="f.space_id" label="Bo'lim" :options="spaceOpts" @update:model-value="(v) => (f.space_id = v)" />
        <label class="fld"><span>Mavzu</span><input v-model="f.category" list="kb-topics" maxlength="60" :placeholder="W.topicPh" /><datalist id="kb-topics"><option v-for="c in topics" :key="c" :value="c" /></datalist></label>
      </div>
      <div v-if="topics.length" class="cq"><button v-for="c in topics" :key="c" type="button" :class="{ on: f.category === c }" :style="{ '--cc': catColor(c) }" @click="f.category = c"><i></i>{{ c }}</button></div>
      <UiSelect :model-value="f.responsible_id ?? ''" label="Mas'ul" :options="userOpts" @update:model-value="(v) => (f.responsible_id = v || null)" />

      <div class="sh"><b>Matn</b><small>{{ W.stepsHint }} Rasmlar (telefon kamerasidan ham) qadamlar orasiga qo'yiladi — ketma-ket rasmlar yonma-yon turadi. Havola uchun qadamga https://… yozing.</small></div>
      <ol class="ed">
        <li v-for="(r, k) in f.rows" :key="k" :class="{ h: r.h, im: r.img }">
          <template v-if="r.img">
            <img class="ti" :src="r.img.src" alt="" referrerpolicy="no-referrer" />
            <span class="tf">
              <input v-model="r.img.title" maxlength="80" placeholder="Sarlavha, masalan: Ikki hissa espresso" aria-label="Rasm sarlavhasi" />
              <input v-model="r.img.cap" maxlength="200" placeholder="Izoh, masalan: Ko'pik: yupqa, bir tekis qatlam" aria-label="Rasm izohi" />
            </span>
          </template>
          <template v-else>
            <button type="button" class="n" :title="r.h ? 'Qadamga aylantirish' : 'Sarlavhaga aylantirish'" :aria-label="r.h ? 'Qadamga aylantirish' : 'Sarlavhaga aylantirish'" @click="r.h = !r.h">{{ r.h ? 'H' : stepNo(k) }}</button>
            <textarea v-model="r.text" rows="1" :placeholder="r.h ? W.headPh : k === 0 ? W.stepPh : 'Keyingi qator'" @paste="pasteRows(k, $event)" @keydown.enter.exact.prevent="addRow(k)"></textarea>
          </template>
          <span class="ea">
            <button type="button" :disabled="k === 0" aria-label="Yuqoriga" @click="moveRow(k, -1)">↑</button>
            <button type="button" :disabled="k === f.rows.length - 1" aria-label="Pastga" @click="moveRow(k, 1)">↓</button>
            <button type="button" :disabled="f.rows.length === 1" aria-label="O'chirish" @click="f.rows.splice(k, 1)"><UiIcon name="x" :size="14" /></button>
          </span>
        </li>
      </ol>
      <div class="addr">
        <UiButton variant="ghost" size="s" @click="addRow()"><UiIcon name="plus" :size="14" /> Qadam</UiButton>
        <UiButton variant="ghost" size="s" @click="addRow(undefined, true)"><UiIcon name="plus" :size="14" /> Sarlavha</UiButton>
        <label class="imp ph" :class="{ wait: imgBusy }"><UiIcon name="camera" :size="14" /> {{ imgBusy ? 'Yuklanmoqda…' : 'Rasm' }}
          <input type="file" accept="image/*" multiple hidden @change="addImages($event)" /></label>
        <label class="imp" :class="{ wait: importing }"><UiIcon name="upload" :size="14" /> {{ importing ? 'O\'qilmoqda…' : 'Word fayldan olish' }}
          <input type="file" accept=".docx,.txt" hidden @change="importFile" /></label>
      </div>

      <div class="sh"><b>Rasm, video yoki PDF</b><small>ixtiyoriy — masalan to'g'ri bajarish videosi</small></div>
      <MediaView v-if="f.file_view && !pending" :media="f.file_view" label="Joriy materialni ochish" />
      <UiDropzone accept="image/*,video/*,application/pdf" :label="pending ? '✓ ' + pending.name : 'Fayl yuklash'" @files="(x) => (pending = x[0])" />
      <UiInput v-model="f.file_url" placeholder="yoki havola: Google Drive, YouTube, PDF manzili" />
      <div v-if="upPct !== null" class="upb"><i :style="{ width: upPct + '%' }"></i></div>

      <div class="sh"><b>Kim tanishishi kerak</b></div>
      <AudiencePicker v-model="aud" :meta="meta" />

      <div class="dft"><UiToggle v-model="f.is_draft" label="Qoralama — xodimlar hali ko'rmaydi" /></div>
      <p v-if="f.id && !f.is_draft" class="hint">Qoidaning mazmuni o'zgargan bo'lsa, saqlagach «Yangi versiya» tugmasini bosing — hamma qaytadan tanishib chiqadi.</p>
    </template>
    <template #footer>
      <UiButton v-if="f?.id" variant="danger" aria-label="O'chirish" @click="remove"><UiIcon name="trash" :size="14" /></UiButton><span style="flex: 1"></span>
      <UiButton variant="ghost" @click="emit('close')">Bekor</UiButton><UiButton variant="brand" :loading="saving" @click="save">Saqlash</UiButton>
    </template>
  </UiDrawer>
</template>

<style scoped>
.g2 { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 12px; }
.fld { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-s); font-weight: 600; color: var(--ink-2); min-width: 0; }
.fld input { min-height: var(--touch); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); padding: 0 12px; font: inherit; min-width: 0; }
.fld input:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.cq { display: flex; gap: 6px; flex-wrap: wrap; margin-top: -4px; }
.cq button { --cc: var(--accent); display: inline-flex; align-items: center; gap: 6px; min-height: 30px; padding: 0 11px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; }
.cq button i { width: 7px; height: 7px; border-radius: 50%; background: var(--cc); }
.cq button.on { background: color-mix(in srgb, var(--cc) 14%, var(--surface)); border-color: color-mix(in srgb, var(--cc) 45%, var(--line)); color: var(--ink); }
.sh { display: flex; flex-direction: column; gap: 2px; margin-top: 6px; } .sh b { font-size: var(--fs-b); } .sh small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.ed { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ed li { display: flex; gap: 8px; align-items: flex-start; }
.ed .n { flex-shrink: 0; width: 30px; height: 30px; margin-top: 5px; border-radius: 9px; border: 0; display: grid; place-items: center; font: inherit; font-weight: 800; font-size: var(--fs-m); color: #fff; background: var(--grad); cursor: pointer; }
.ed li.h .n { background: var(--surface-3); color: var(--ink); border: 1px solid var(--line); }
.ed textarea { flex: 1; min-width: 0; min-height: 40px; field-sizing: content; resize: vertical; padding: 9px 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; line-height: 1.45; }
.ed li.h textarea { font-weight: 800; background: var(--surface-2); }
.ed textarea:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.ea { display: flex; gap: 2px; margin-top: 5px; flex-shrink: 0; }
.ea button { width: 30px; height: 30px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); cursor: pointer; display: grid; place-items: center; font: inherit; }
.ea button:disabled { opacity: .35; cursor: default; }
.addr { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.ed li.im { align-items: center; padding: 6px; border-radius: 12px; border: 1px dashed var(--line); background: var(--surface-2); }
.ti { width: 84px; height: 64px; object-fit: cover; border-radius: 9px; flex-shrink: 0; background: var(--surface-3); }
.tf { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.tf input { min-height: 34px; border: 1px solid var(--line); border-radius: 9px; background: var(--surface); color: var(--ink); padding: 0 10px; font: inherit; font-size: var(--fs-s); min-width: 0; }
.tf input:first-child { font-weight: 700; } .tf input:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.imp.ph { margin-left: 0; }
.imp { margin-left: auto; display: inline-flex; align-items: center; gap: 6px; min-height: 34px; padding: 0 12px; border-radius: 10px; border: 1px dashed color-mix(in srgb, var(--accent) 55%, var(--line)); color: var(--accent); font-size: var(--fs-s); font-weight: 700; cursor: pointer; }
.imp.wait { opacity: .6; pointer-events: none; }
.upb { height: 6px; border-radius: 4px; background: var(--surface-3); overflow: hidden; } .upb i { display: block; height: 100%; background: var(--accent); transition: width .2s; }
.dft { padding: 10px 12px; border-radius: 12px; background: var(--surface-2); border: 1px solid var(--line-2); }
.hint { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.45; }
@media (max-width: 600px) { .g2 { grid-template-columns: minmax(0, 1fr); } .ea button { width: 28px; } }
</style>
