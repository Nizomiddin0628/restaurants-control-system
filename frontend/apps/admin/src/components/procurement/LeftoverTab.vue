<script setup lang="ts">
/**
 * Qoldiq yozish (v70). Xodim kun boshida ortib qolgan mahsulotlarni sanab yozadi.
 * Bo'sh qoldirilgani o'zgarmaydi, 0 — «tugagan». Saqlanganda ombordagi qoldiq shu raqamlarga tenglanadi.
 */
import { computed, onMounted, ref } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiCard, UiChip, UiEmpty, toast } from '@restopos/ui'

const emit = defineEmits<{ (e: 'done'): void }>()
const items = ref<any[]>([])
const counts = ref<any[]>([])
const val = ref<Record<number, string>>({})
const q = ref('')
const cat = ref('')
const note = ref('')
const busy = ref(false)
const last = ref<any>(null)

async function load() {
  const r = await api.get('/procurement/leftovers')
  items.value = r.items
  counts.value = r.counts
}
onMounted(load)

const cats = computed(() => [...new Set(items.value.map((i) => i.category))])
const shown = computed(() => {
  const s = q.value.trim().toLowerCase()
  return items.value.filter((i) => (!cat.value || i.category === cat.value) && (!s || i.name.toLowerCase().includes(s)))
})
const groups = computed(() => {
  const g: Record<string, any[]> = {}
  for (const i of shown.value) (g[i.category] ||= []).push(i)
  return Object.entries(g)
})
const filled = computed(() => Object.values(val.value).filter((v) => v !== '' && v != null).length)
const fmt = (n: number) => String(Math.round(n * 1000) / 1000).replace('.', ',')
const step = (u: string) => (u === 'dona' ? 1 : 0.5)
const num = (s: string) => Number(String(s).replace(',', '.'))

function bump(i: any, dir: number) {
  const cur = val.value[i.id] === undefined || val.value[i.id] === '' ? Math.max(0, i.stock) : num(val.value[i.id]) || 0
  val.value[i.id] = String(Math.max(0, Math.round((cur + dir * step(i.unit)) * 1000) / 1000))
}
function useSystem(i: any) { val.value[i.id] = String(Math.max(0, Math.round(i.stock * 1000) / 1000)) }
function clearRow(i: any) { delete val.value[i.id] }

async function save() {
  const lines = Object.entries(val.value)
    .filter(([, v]) => v !== '' && v != null)
    .map(([id, v]) => ({ ingredient_id: Number(id), qty: num(v) }))
  if (lines.some((l) => Number.isNaN(l.qty) || l.qty < 0)) return toast("Miqdorni raqam bilan yozing (masalan 2,5)", 'danger')
  if (!lines.length) return toast("Kamida bitta mahsulot qoldig'ini yozing", 'danger')
  busy.value = true
  try {
    last.value = await api.post('/procurement/leftovers', { lines, note: note.value })
    toast(`Qoldiq saqlandi: ${last.value.items} ta mahsulot`)
    val.value = {}
    note.value = ''
    await load()
  } catch (e: any) {
    toast(e.detail ?? 'Saqlanmadi', 'danger')
  } finally {
    busy.value = false
  }
}
const d = (s?: string | null) => (s ? s.slice(0, 10).split('-').reverse().join('.') : '')
</script>

<template>
  <div class="lo">
    <p class="intro">Ortib qolgan mahsulotni sanab, miqdorini yozing. Bo'sh qoldirilgani o'zgarmaydi, <b>0</b> — tugagan degani. Saqlanganda ombor qoldig'i shu raqamlarga tenglanadi va ertangi ro'yxat shundan hisoblanadi.</p>

    <section v-if="last" class="done">
      <div><b>Qoldiq #{{ last.number }} saqlandi</b><small>{{ last.items }} ta mahsulot, {{ last.changed }} tasida tizimdagidan farq bor</small></div>
      <UiButton size="s" @click="emit('done')">Ertangi ro'yxatni ko'rish</UiButton>
    </section>

    <div class="flt">
      <input v-model="q" class="srch" type="search" placeholder="Mahsulot qidirish" />
      <div class="cats">
        <button type="button" :class="{ on: !cat }" @click="cat = ''">Hammasi</button>
        <button v-for="c in cats" :key="c" type="button" :class="{ on: cat === c }" @click="cat = c">{{ c }}</button>
      </div>
    </div>

    <UiEmpty v-if="!items.length" title="Mahsulot yo'q" text="Avval Ombor bo'limida xomashyolarni qo'shing." />

    <section v-for="[c, list] in groups" :key="c" class="grp">
      <h4>{{ c }} <small>{{ list.length }}</small></h4>
      <div v-for="i in list" :key="i.id" class="row" :class="{ set: val[i.id] !== undefined && val[i.id] !== '' }">
        <span class="nm">
          <b>{{ i.name }}<em v-if="i.is_semi">yarim tayyor</em></b>
          <small>
            <button type="button" class="sys" title="Tizimdagi miqdorni qo'yish" @click="useSystem(i)">tizimda {{ fmt(i.stock) }} {{ i.unit }}</button>
            <template v-if="i.last"> · oxirgi hisob {{ d(i.last.date) }}: {{ fmt(i.last.qty) }} {{ i.unit }}</template>
          </small>
        </span>
        <span class="qt">
          <button type="button" aria-label="Kamaytirish" @click="bump(i, -1)">−</button>
          <input v-model="val[i.id]" inputmode="decimal" :placeholder="'—'" :aria-label="`${i.name} qoldig'i`" />
          <span class="u">{{ i.unit }}</span>
          <button type="button" aria-label="Ko'paytirish" @click="bump(i, 1)">+</button>
        </span>
        <button v-if="val[i.id] !== undefined && val[i.id] !== ''" type="button" class="x" aria-label="Tozalash" @click="clearRow(i)">×</button>
        <span v-else class="x" />
      </div>
    </section>

    <UiCard v-if="counts.length" title="Oxirgi hisoblar" :padded="false">
      <div v-for="c in counts" :key="c.id" class="cr">
        <span><b>#{{ c.number }} · {{ d(c.date) }}</b><small>{{ c.by ?? '—' }}{{ c.note ? ` · ${c.note}` : '' }}</small></span>
        <span class="r">{{ c.items }} ta mahsulot</span>
        <UiChip :tone="c.changed ? 'warn' : 'ok'">{{ c.changed ? `${c.changed} ta farq` : 'Farq yo\'q' }}</UiChip>
      </div>
    </UiCard>

    <div class="bar">
      <input v-model="note" class="note" type="text" maxlength="200" placeholder="Izoh (ixtiyoriy)" />
      <span>{{ filled }} ta yozildi</span>
      <UiButton :loading="busy" :disabled="!filled" @click="save">Qoldiqni saqlash</UiButton>
    </div>
  </div>
</template>

<style scoped>
.lo { display: flex; flex-direction: column; gap: 12px; padding-bottom: 72px; }
.intro { margin: 0; color: var(--muted); font-size: var(--fs-s); }
.done { display: flex; align-items: center; gap: 12px; justify-content: space-between; padding: 12px 14px; border-radius: 12px; background: var(--ok-tint, var(--surface-2)); border: 1px solid var(--line); }
.done div { display: flex; flex-direction: column; } .done small { color: var(--muted); font-size: var(--fs-xs); }
.flt { display: flex; flex-direction: column; gap: 8px; }
.srch, .note { min-height: var(--touch); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); font: inherit; padding: 0 12px; }
.cats { display: flex; gap: 6px; overflow-x: auto; }
.cats button { flex-shrink: 0; border: 1px solid var(--line); background: var(--surface); color: var(--ink); border-radius: 99px; min-height: 32px; padding: 0 12px; font: inherit; font-size: var(--fs-xs); font-weight: 700; cursor: pointer; }
.cats button.on { background: var(--accent); border-color: var(--accent); color: var(--accent-ink, #fff); }
.grp { display: flex; flex-direction: column; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); overflow: hidden; }
.grp h4 { margin: 0; padding: 10px 14px; font-size: var(--fs-s); background: var(--surface-2); display: flex; gap: 6px; }
.grp h4 small { color: var(--muted); font-weight: 600; }
.row { display: grid; grid-template-columns: minmax(0, 1fr) auto 28px; align-items: center; gap: 8px; padding: 8px 10px 8px 14px; border-top: 1px solid var(--line); }
.row.set { background: var(--accent-tint); }
.nm { display: flex; flex-direction: column; min-width: 0; }
.nm b { font-size: var(--fs-s); } .nm em { font-style: normal; font-size: 10px; font-weight: 700; color: var(--muted); margin-left: 6px; }
.nm small { font-size: 11.5px; color: var(--muted); }
.sys { border: 0; background: none; padding: 0; font: inherit; color: var(--accent); cursor: pointer; text-decoration: underline dotted; }
.qt { display: flex; align-items: center; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); min-height: var(--touch); }
.qt:focus-within { border-color: var(--accent); }
.qt button { width: 40px; align-self: stretch; border: 0; background: transparent; font: inherit; font-size: 20px; font-weight: 700; color: var(--ink); cursor: pointer; }
.qt input { width: 64px; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-weight: 700; text-align: right; }
.qt .u { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; margin: 0 2px 0 4px; min-width: 28px; }
.x { border: 0; background: transparent; color: var(--muted); font-size: 18px; cursor: pointer; }
.cr { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: 10px; align-items: center; padding: 10px 14px; border-top: 1px solid var(--line); }
.cr span { display: flex; flex-direction: column; } .cr small { color: var(--muted); font-size: var(--fs-xs); } .cr .r { color: var(--muted); font-size: var(--fs-xs); }
.bar { position: sticky; bottom: 0; display: flex; align-items: center; gap: 10px; padding: 10px 12px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow); }
.bar .note { flex: 1; min-width: 0; }
.bar span { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; white-space: nowrap; }
@media (max-width: 560px) { .bar { flex-wrap: wrap; } .bar .note { flex-basis: 100%; } }
</style>
