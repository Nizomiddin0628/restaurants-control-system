<script setup lang="ts">
/**
 * O'zgarishlar tarixi: kim, qachon, nimani o'zgartirdi — odam tushunadigan tilda
 * («Taom «To'y oshi»: narxi 45 000 → 48 000»). Kunlar bo'yicha guruh, bo'lim va xodim bo'yicha filtr, qidiruv.
 */
import { computed, onMounted, ref } from 'vue'
import { api } from '@restopos/api'
import { UiAvatar, UiEmpty, UiIcon } from '@restopos/ui'

type Row = { id: number; at: string; actor: string | null; action: string; action_label: string; model: string; model_label: string; summary: string }
const rows = ref<Row[]>([])
const loaded = ref(false)
const q = ref('')
const model = ref('')
const who = ref('')
onMounted(async () => { rows.value = await api.get('/audit', { limit: 300 }); loaded.value = true })

const TONE: Record<string, string> = { create: 'ok', update: 'info', delete: 'bad', deactivate: 'bad', cancel: 'bad', fire: 'bad', publish: 'acc', new_version: 'acc', modules: 'acc', pay: 'ok', close: 'info', shift_close: 'info', shift_open: 'ok', hire: 'ok' }
const models = computed(() => { const m = new Map<string, number>(); for (const r of rows.value) m.set(r.model_label, (m.get(r.model_label) ?? 0) + 1); return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8) })
const people = computed(() => [...new Set(rows.value.map(r => r.actor ?? 'Tizim'))].sort())
const shown = computed(() => {
  const s = q.value.trim().toLowerCase()
  return rows.value.filter(r => (!model.value || r.model_label === model.value) && (!who.value || (r.actor ?? 'Tizim') === who.value) &&
    (!s || r.summary.toLowerCase().includes(s) || (r.actor ?? '').toLowerCase().includes(s)))
})
const p2 = (n: number) => String(n).padStart(2, '0')
const MON = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentabr', 'oktabr', 'noyabr', 'dekabr']
function dayKey(s: string) { const d = new Date(s); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}` }
function dayLabel(k: string) {
  const t = new Date(), y = new Date(Date.now() - 86400000), f = (d: Date) => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`
  if (k === f(t)) return 'Bugun'; if (k === f(y)) return 'Kecha'
  const [, m, d] = k.split('-'); return `${Number(d)}-${MON[Number(m) - 1]}`
}
const groups = computed(() => { const g: { key: string; items: Row[] }[] = []; for (const r of shown.value) { const k = dayKey(r.at); const last = g[g.length - 1]; if (last && last.key === k) last.items.push(r); else g.push({ key: k, items: [r] }) } return g })
const time = (s: string) => { const d = new Date(s); return `${p2(d.getHours())}:${p2(d.getMinutes())}` }
</script>

<template>
  <div class="au">
    <header class="hd">
      <div><h2>O'zgarishlar tarixi</h2><p>Kim, qachon, nimani o'zgartirdi — har bir o'zgarish avtomatik yoziladi. Narx, xodim, sozlama — hammasi shu yerda.</p></div>
      <span class="cnt"><b>{{ rows.length }}</b> yozuv</span>
    </header>

    <div class="tool">
      <label class="srch"><UiIcon name="search" :size="16" /><input v-model="q" type="search" placeholder="Qidirish: taom, xodim, summa…" /></label>
      <select v-model="who" class="sel" aria-label="Xodim"><option value="">Barcha xodimlar</option><option v-for="p in people" :key="p" :value="p">{{ p }}</option></select>
    </div>
    <div class="chips">
      <button type="button" :class="{ on: !model }" @click="model = ''">Hammasi</button>
      <button v-for="[m, n] in models" :key="m" type="button" :class="{ on: model === m }" @click="model = model === m ? '' : m">{{ m }} <em>{{ n }}</em></button>
    </div>

    <section v-for="g in groups" :key="g.key" class="day">
      <h3>{{ dayLabel(g.key) }} <small>{{ g.items.length }}</small></h3>
      <div class="list">
        <div v-for="r in g.items" :key="r.id" class="r">
          <span class="t">{{ time(r.at) }}</span>
          <span class="dot" :class="TONE[r.action] ?? 'info'"></span>
          <UiAvatar :name="r.actor ?? 'Tizim'" :size="30" />
          <span class="tx"><b>{{ r.actor ?? 'Tizim' }}</b> <span class="ac" :class="TONE[r.action] ?? 'info'">{{ r.action_label }}</span><span class="sm">{{ r.summary }}</span></span>
        </div>
      </div>
    </section>
    <UiEmpty v-if="loaded && !rows.length" title="Hali o'zgarish yo'q" text="Taom, narx, xodim yoki sozlama o'zgartirilganda shu yerda ko'rinadi." />
    <UiEmpty v-else-if="loaded && !shown.length" title="Topilmadi" text="Filtrni o'zgartiring." />
  </div>
</template>

<style scoped>
.au { display: flex; flex-direction: column; gap: 14px; max-width: 1100px; width: 100%; margin: 0 auto; }
.hd { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.hd h2 { margin: 0 0 4px; font: 600 clamp(22px, 2vw, 28px)/1.1 var(--font-brand); letter-spacing: -.02em; }
.hd p { margin: 0; color: var(--muted); font-size: var(--fs-s); max-width: 640px; }
.cnt { font-size: var(--fs-s); color: var(--muted); } .cnt b { color: var(--ink); font-size: var(--fs-l); }
.tool { display: flex; gap: 8px; flex-wrap: wrap; }
.srch { display: flex; align-items: center; gap: 8px; flex: 1 1 280px; min-height: var(--touch); padding: 0 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--muted); }
.srch:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.srch input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-size: var(--fs-s); }
.sel { flex: 0 1 220px; min-height: var(--touch); border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); padding: 0 10px; font: inherit; font-size: var(--fs-s); }
.chips { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; } .chips::-webkit-scrollbar { display: none; }
.chips button { flex-shrink: 0; min-height: 32px; padding: 0 12px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; }
.chips button em { font-style: normal; font-size: 11px; color: var(--muted); } .chips button.on { background: var(--accent-tint); border-color: color-mix(in srgb, var(--accent) 45%, var(--line)); color: var(--ink); }
.day h3 { margin: 6px 0 8px; font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); display: flex; gap: 8px; align-items: center; }
.day h3 small { font-size: 11px; padding: 1px 7px; border-radius: 99px; background: var(--surface-2); }
.list { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); overflow: hidden; box-shadow: var(--shadow-s); }
.r { display: grid; grid-template-columns: 46px 10px 30px minmax(0, 1fr); gap: 10px; align-items: center; padding: 10px 14px; border-top: 1px solid var(--line-2); }
.r:first-child { border-top: 0; } .r:hover { background: var(--surface-2); }
.t { color: var(--muted); font: 600 12px var(--font-mono); }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }
.dot.ok, .ac.ok { --c: var(--ok); } .dot.bad, .ac.bad { --c: var(--danger); } .dot.acc, .ac.acc { --c: var(--accent-2); } .dot.info, .ac.info { --c: var(--accent); }
.dot { background: var(--c, var(--accent)); }
.tx { min-width: 0; font-size: var(--fs-s); line-height: 1.4; }
.ac { color: var(--c, var(--accent)); font-weight: 700; margin-right: 6px; }
.sm { color: var(--ink-2); }
@media (max-width: 600px) { .r { grid-template-columns: 30px minmax(0, 1fr); padding: 10px 12px; } .t { grid-column: 2; grid-row: 2; } .dot { display: none; } .r :deep(.av), .r > :nth-child(3) { grid-row: 1 / span 2; } .sel { flex: 1 1 100%; } }
</style>
