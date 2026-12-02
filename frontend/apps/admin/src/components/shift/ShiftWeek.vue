<script setup lang="ts">
/**
 * Hafta jadvali: xodimlar × 7 kun. Katakni bosing — smena turi (ertalabki, kunduzgi, kechki, to'liq), o'z vaqtingiz yoki dam.
 * Pastda har kun: necha kishi, necha soat va qaysi joyda odam yetmaydi. Tor ekranda — kun tanlanadi, ro'yxat ko'rinadi.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiEmpty, UiIcon, UiInput, toast } from '@restopos/ui'
import { KIND, TONE_LABEL, WD, WD_FULL, addDays, iso, monday, parseDay, tone } from './sh'

const props = defineProps<{ branchId: number; meta: any }>()
const emit = defineEmits<{ (e: 'settings'): void }>()
const W = ref<any>(null), start = ref(monday(new Date())), cell = ref<any>(null), busy = ref(false)
const narrow = ref(false), dayIdx = ref((new Date().getDay() + 6) % 7)
const can = computed(() => props.meta?.can?.manage)
const today = iso(new Date())
const label = computed(() => { if (!W.value) return ''; const a = parseDay(W.value.days[0]), b = parseDay(W.value.days[6]); return `${a.getDate()}.${String(a.getMonth() + 1).padStart(2, '0')} — ${b.getDate()}.${String(b.getMonth() + 1).padStart(2, '0')}.${b.getFullYear()}` })
const groups = computed(() => {
  const g: { kind: string; rows: any[] }[] = []
  for (const r of W.value?.rows ?? []) { const last = g[g.length - 1]; last && last.kind === r.kind ? last.rows.push(r) : g.push({ kind: r.kind, rows: [r] }) }
  return g
})
async function load() { try { W.value = await api.get('/shift/week', { branch_id: props.branchId, start: iso(start.value) }) } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } }
let mq: MediaQueryList | null = null
const onMq = () => { narrow.value = !!mq?.matches }
onMounted(() => { mq = globalThis.matchMedia('(max-width: 900px)'); onMq(); mq.addEventListener('change', onMq); load() })
onBeforeUnmount(() => mq?.removeEventListener('change', onMq))
watch(() => props.branchId, load)
watch(start, load)
const move = (n: number) => { start.value = addDays(start.value, 7 * n) }
async function copyPrev() {
  try { const r = await api.post<any>('/shift/week/copy', { branch_id: props.branchId, from_start: iso(addDays(start.value, -7)), to_start: iso(start.value) }); toast(r.copied ? `${r.copied} ta smena nusxalandi` : 'Nusxalanadigan bo\'sh kun yo\'q', r.copied ? 'ok' : 'info'); load() }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
function edit(r: any, i: number) {
  const c = r.cells[i]
  if (!can.value || c.date < iso(addDays(new Date(), -1))) return
  cell.value = { row: r, date: c.date, start: c.start ?? '09:00', end: c.end ?? '18:00', had: !!c.start }
}
async function save(s: string | null, e: string | null) {
  busy.value = true
  try { await api.put('/shift/week/cell', { employee_id: cell.value.row.id, date: cell.value.date, start: s, end: e }); cell.value = null; await load() }
  catch (x: any) { toast(x.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
const dayName = (d: string) => { const x = parseDay(d); return `${WD_FULL[(x.getDay() + 6) % 7]}, ${x.getDate()}.${String(x.getMonth() + 1).padStart(2, '0')}` }
const fx = (v: number) => String(v).replace('.', ',')
defineExpose({ load })
</script>

<template>
  <div v-if="W" class="wk">
    <div class="bar">
      <div class="nav"><button type="button" aria-label="Oldingi hafta" @click="move(-1)">‹</button><b>{{ label }}</b><button type="button" aria-label="Keyingi hafta" @click="move(1)">›</button>
        <button v-if="iso(start) !== iso(monday(new Date()))" type="button" class="td" @click="start = monday(new Date())">Shu hafta</button></div>
      <span class="sp"></span>
      <UiButton v-if="can" size="s" variant="secondary" @click="copyPrev"><UiIcon name="repeat" :size="14" /> O'tgan haftadan nusxa</UiButton>
      <UiButton v-if="can" size="s" variant="ghost" @click="emit('settings')"><UiIcon name="sliders" :size="14" /> Joylar va smena turlari</UiButton>
    </div>
    <div class="lgd"><span v-for="(l, t) in TONE_LABEL" :key="t"><i :class="t"></i>{{ l }}</span></div>
    <UiEmpty v-if="!W.rows.length" title="Bu filialda xodim yo'q" text="Xodimlarni «Xodimlar» bo'limida qo'shing va filialini belgilang." />

    <!-- keng ekran: to'liq hafta -->
    <section v-else-if="!narrow" class="card gr">
      <div class="g hd"><span>Xodim</span><span v-for="d in W.days" :key="d" :class="{ now: d === today }">{{ WD[(parseDay(d).getDay() + 6) % 7] }} <small>{{ parseDay(d).getDate() }}</small></span><span>Soat</span></div>
      <template v-for="g in groups" :key="g.kind">
        <div class="gk">{{ KIND[g.kind]?.icon }} {{ KIND[g.kind]?.label }}</div>
        <div v-for="r in g.rows" :key="r.id" class="g">
          <span class="nm"><b>{{ r.name }}</b><small>{{ r.position }}</small></span>
          <button v-for="(c, i) in r.cells" :key="c.date" type="button" class="c" :class="[tone(c.start, c.end), { now: c.date === today, off: !c.start, ro: !can }]" :aria-label="`${r.name}, ${dayName(c.date)}: ${c.start ? c.start + '–' + c.end : 'dam'}`" @click="edit(r, i)">
            <template v-if="c.start">{{ c.start }}–{{ c.end }}</template><template v-else>dam</template></button>
          <span class="h">{{ fx(r.hours) }}</span>
        </div>
      </template>
      <div class="g ft"><span>Jami</span><span v-for="t in W.totals" :key="t.date"><b>{{ t.people }}</b> kishi<br />{{ fx(t.hours) }} soat</span><span></span></div>
      <div class="g wr"><span>Odam yetmaydi</span><span v-for="(w, i) in W.warnings" :key="i"><template v-if="w.length"><em v-for="x in w" :key="x">{{ x }}</em></template><template v-else><i class="okk">✓</i></template></span><span></span></div>
    </section>

    <!-- tor ekran: bitta kun -->
    <template v-else>
      <div class="dsel" role="tablist"><button v-for="(d, i) in W.days" :key="d" type="button" role="tab" :aria-selected="dayIdx === i" :class="{ on: dayIdx === i, now: d === today }" @click="dayIdx = i">{{ WD[i] }}<small>{{ parseDay(d).getDate() }}</small></button></div>
      <p class="sum"><b>{{ dayName(W.days[dayIdx]) }}</b> · {{ W.totals[dayIdx].people }} kishi · {{ fx(W.totals[dayIdx].hours) }} soat</p>
      <p v-for="x in W.warnings[dayIdx]" :key="x" class="wl">⚠ {{ x }}</p>
      <section class="card ls">
        <template v-for="g in groups" :key="g.kind">
          <div class="gk">{{ KIND[g.kind]?.icon }} {{ KIND[g.kind]?.label }}</div>
          <button v-for="r in g.rows" :key="r.id" type="button" class="lr" @click="edit(r, dayIdx)">
            <span class="nm"><b>{{ r.name }}</b><small>{{ r.position }} · haftada {{ fx(r.hours) }} soat</small></span>
            <span class="c" :class="[tone(r.cells[dayIdx].start, r.cells[dayIdx].end), { off: !r.cells[dayIdx].start }]">{{ r.cells[dayIdx].start ? `${r.cells[dayIdx].start}–${r.cells[dayIdx].end}` : 'dam' }}</span>
          </button>
        </template>
      </section>
    </template>
    <p v-if="can" class="hint">Katakni bosing — smena qo'yiladi yoki dam beriladi. Bugungi va keyingi kunlar o'zgaradi; xodim Telegram'da «Keldim» bosganda kechikish shu jadval bo'yicha hisoblanadi.</p>

    <UiDrawer :open="!!cell" :title="cell ? cell.row.name : ''" width="440px" no-guard @close="cell = null">
      <div v-if="cell" class="dw">
        <p class="mt">{{ dayName(cell.date) }} · {{ cell.row.position }}</p>
        <div class="tpl"><button v-for="t in W.templates" :key="t.code" type="button" :class="tone(t.start, t.end)" :disabled="busy" @click="save(t.start, t.end)"><b>{{ t.name }}</b><small>{{ t.start }}–{{ t.end }}</small></button></div>
        <div class="lb">Yoki o'z vaqtingiz</div>
        <div class="two"><UiInput v-model="cell.start" type="time" label="Boshlanadi" /><UiInput v-model="cell.end" type="time" label="Tugaydi" /></div>
        <div class="acts"><UiButton variant="brand" :disabled="busy" @click="save(cell.start, cell.end)">Saqlash</UiButton>
          <UiButton v-if="cell.had" variant="ghost" :disabled="busy" @click="save(null, null)">Dam olish kuni</UiButton></div>
      </div>
    </UiDrawer>
  </div>
</template>

<style scoped>
.wk { display: flex; flex-direction: column; gap: 12px; }
.bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; } .sp { flex: 1; }
.nav { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; } .nav b { font-size: var(--fs-b); min-width: 9em; text-align: center; }
.nav button { min-width: 2.4em; height: 2.4em; border-radius: 10px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; font-size: 1.1em; cursor: pointer; }
.nav .td { font-size: var(--fs-s); font-weight: 700; padding: 0 12px; }
.lgd { display: flex; gap: 12px; flex-wrap: wrap; font-size: var(--fs-xs); font-weight: 700; color: var(--muted); } .lgd span { display: inline-flex; align-items: center; gap: 5px; }
.lgd i { width: 1.4em; height: .8em; border-radius: 4px; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; }
.gr { padding: 4px 0 8px; }
.g { display: grid; grid-template-columns: minmax(9em, 1.6fr) repeat(7, minmax(0, 1fr)) 3.6em; gap: 4px; align-items: center; padding: 3px 12px; }
.g.hd { position: sticky; top: 0; z-index: 1; background: var(--surface); padding-top: 10px; padding-bottom: 6px; font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; border-bottom: 1px solid var(--line); }
.g.hd span { text-align: center; } .g.hd span:first-child { text-align: left; } .g.hd small { font-size: var(--fs-s); color: var(--ink); letter-spacing: 0; }
.g.hd .now { color: var(--accent); } .g.hd .now small { color: var(--accent); }
.gk { padding: 10px 12px 2px; font-size: var(--fs-s); font-weight: 800; color: var(--ink-2); }
.nm { display: flex; flex-direction: column; gap: 1px; min-width: 0; } .nm b { font-weight: 700; font-size: var(--fs-s); overflow-wrap: anywhere; line-height: 1.25; } .nm small { font-size: var(--fs-xs); color: var(--muted); }
.c { min-height: 2.5em; border-radius: 9px; border: 0; font: inherit; font-size: var(--fs-xs); font-weight: 800; cursor: pointer; color: var(--ink); background: var(--surface-2); display: grid; place-items: center; padding: 2px; text-align: center; min-width: 0; white-space: nowrap; overflow: hidden; }
.c.ro { cursor: default; } .c.off { color: var(--muted); font-weight: 600; background: transparent; border: 1px dashed var(--line); }
.c.now { box-shadow: inset 0 0 0 2px var(--accent); }
.morning, .lgd i.morning { background: color-mix(in srgb, var(--info) 22%, var(--surface)); }
.day, .lgd i.day { background: color-mix(in srgb, var(--accent) 22%, var(--surface)); }
.evening, .lgd i.evening { background: color-mix(in srgb, #6366F1 26%, var(--surface)); }
.full, .lgd i.full { background: color-mix(in srgb, #8B5CF6 26%, var(--surface)); }
.h { text-align: right; font-weight: 800; font-size: var(--fs-s); }
.g.ft { border-top: 1px solid var(--line); margin-top: 6px; padding-top: 8px; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .g.ft span { text-align: center; line-height: 1.35; } .g.ft span:first-child { text-align: left; } .g.ft b { color: var(--ink); font-size: var(--fs-s); }
.g.wr { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; align-items: start; } .g.wr span { display: flex; flex-direction: column; gap: 2px; text-align: center; } .g.wr span:first-child { text-align: left; }
.g.wr em { font-style: normal; color: var(--danger); line-height: 1.25; } .okk { font-style: normal; color: var(--ok); }
.dsel { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; }
.dsel button { border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-xs); font-weight: 800; border-radius: 10px; padding: 6px 0; display: flex; flex-direction: column; align-items: center; cursor: pointer; }
.dsel button small { font-size: var(--fs-b); } .dsel button.on { background: var(--accent); border-color: var(--accent); color: #fff; } .dsel button.now:not(.on) { border-color: var(--accent); color: var(--accent); }
.sum { margin: 0; font-size: var(--fs-s); color: var(--ink-2); } .wl { margin: 0; font-size: var(--fs-s); font-weight: 700; color: var(--danger); }
.ls { padding: 2px 0 8px; }
.lr { display: flex; align-items: center; gap: 10px; width: 100%; padding: 8px 12px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; color: var(--ink); text-align: left; cursor: pointer; }
.lr .c { min-width: 7.5em; padding: 0 10px; }
.hint { margin: 0; font-size: var(--fs-s); color: var(--muted); line-height: 1.45; }
.dw { display: flex; flex-direction: column; gap: 12px; } .mt { margin: 0; color: var(--muted); font-size: var(--fs-s); }
.tpl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.tpl button { border: 0; border-radius: 12px; padding: 12px; font: inherit; color: var(--ink); cursor: pointer; display: flex; flex-direction: column; align-items: flex-start; gap: 2px; text-align: left; }
.tpl small { font-size: var(--fs-s); color: var(--ink-2); font-weight: 700; } .tpl button:hover { outline: 2px solid var(--accent); }
.lb { font-size: var(--fs-s); font-weight: 800; color: var(--ink-2); }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.acts { display: flex; gap: 8px; flex-wrap: wrap; }
</style>
