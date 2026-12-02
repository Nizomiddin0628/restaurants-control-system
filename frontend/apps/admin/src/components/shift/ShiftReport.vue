<script setup lang="ts">
/** Davomat va intizom (oy bo'yicha): kim necha kun, necha soat ishladi, kechikishlar, kelmagan kunlar, kayfiyat, intizom bali. */
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiEmpty, toast } from '@restopos/ui'
import { MONTHS } from '@/utils/dt'

const props = defineProps<{ branchId: number }>()
const R = ref<any>(null)
const m = ref<Date | null>(null)                 // null — oxirgi 30 kun
const ym = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`
const label = computed(() => (m.value ? `${MONTHS[m.value.getMonth()]} ${m.value.getFullYear()}` : 'Oxirgi 30 kun'))
const isNow = computed(() => m.value === null)
const MOOD = ['', '🙁', '😐', '🙂', '😀']
async function load() { try { R.value = await api.get('/shift/report', { branch_id: props.branchId, ...(m.value ? { month: ym(m.value) } : {}) }) } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } }
onMounted(load)
watch(() => props.branchId, load)
watch(m, load)
function move(n: number) {
  const cur = new Date(new Date().getFullYear(), new Date().getMonth(), 1)
  if (m.value === null) { if (n < 0) m.value = cur; return }
  const d = new Date(m.value); d.setMonth(d.getMonth() + n)
  m.value = d > cur ? null : d
}
const fx = (v: number) => String(v).replace('.', ',')
const tone = (s: number) => (s >= 90 ? 'ok' : s >= 70 ? '' : 'bad')
</script>

<template>
  <div v-if="R" class="rp">
    <div class="bar"><div class="nav"><button type="button" aria-label="Oldingi oy" @click="move(-1)">‹</button><b>{{ label }}</b><button type="button" aria-label="Keyingi oy" :disabled="isNow" @click="move(1)">›</button></div></div>
    <section class="kpi">
      <div class="k hero"><span class="kl">O'z vaqtida kelish</span><b>{{ R.total.on_time_pct }}<small>%</small></b><small>ish kunlarining</small></div>
      <div class="k"><span class="kl">Jami ish soati</span><b>{{ fx(R.total.hours) }}</b><small>{{ R.rows.length }} xodim</small></div>
      <div class="k" :class="{ warn: R.total.late }"><span class="kl">Kechikishlar</span><b>{{ R.total.late }}</b><small>marta</small></div>
      <div class="k" :class="{ bad: R.total.missed }"><span class="kl">Kelmagan kunlar</span><b>{{ R.total.missed }}</b><small>rejada bor edi, kelmadi</small></div>
      <div class="k"><span class="kl">Smena topshirish</span><b>{{ R.total.handovers }}</b><small>{{ R.total.handover_problems ? `${R.total.handover_problems} ta muammo qayd etilgan` : 'muammosiz' }}</small></div>
    </section>
    <UiEmpty v-if="!R.rows.length" title="Bu filialda xodim yo'q" text="Xodimlarni «Xodimlar» bo'limida qo'shing." />
    <section v-else class="card">
      <div class="tr th"><span>Xodim</span><span>Ish kuni</span><span>Soat</span><span>Kechikish</span><span>Kasal / ruxsat</span><span>Kelmagan</span><span>Kayfiyat</span><span>Intizom</span></div>
      <div v-for="r in R.rows" :key="r.id" class="tr">
        <span class="nm"><b>{{ r.name }}</b><small>{{ r.position }}</small></span>
        <span data-l="Ish kuni"><b>{{ r.days }}</b><small> / {{ r.planned }}</small></span>
        <span data-l="Soat">{{ fx(r.hours) }}</span>
        <span data-l="Kechikish" :class="{ red: r.late }">{{ r.late ? `${r.late} marta · ${r.late_min} daq` : '—' }}</span>
        <span data-l="Kasal / ruxsat">{{ r.sick || r.leave ? `${r.sick} / ${r.leave}` : '—' }}</span>
        <span data-l="Kelmagan" :class="{ red: r.missed }">{{ r.missed || '—' }}</span>
        <span data-l="Kayfiyat">{{ r.mood ? `${MOOD[Math.round(r.mood)]} ${fx(r.mood)}` : '—' }}</span>
        <span v-if="r.score != null" data-l="Intizom" class="sc" :class="tone(r.score)"><i><u :style="{ width: r.score + '%' }"></u></i><b>{{ r.score }}</b></span>
        <span v-else data-l="Intizom" class="mt">smena bo'lmagan</span>
      </div>
    </section>
    <p class="hint">Intizom bali: 100 dan har kechikish uchun 4, har kelmagan kun uchun 10 ball ayriladi (uzoq kechikishlar qo'shimcha). Kayfiyat — xodim smenadan keyin Telegram'da qoldirgan baho.</p>
  </div>
</template>

<style scoped>
.rp { display: flex; flex-direction: column; gap: 12px; }
.bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.nav { display: inline-flex; align-items: center; gap: 6px; } .nav b { font-size: var(--fs-b); min-width: 8em; text-align: center; }
.nav button { min-width: 2.4em; height: 2.4em; border-radius: 10px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; font-size: 1.1em; cursor: pointer; } .nav button:disabled { opacity: .4; cursor: default; }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; } .k b small { font-size: .55em; color: var(--muted); }
.k > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero > small, .k.hero b small { color: rgba(255, 255, 255, .85); }
.k.warn b { color: var(--warn-ink); } .k.bad b { color: var(--danger); }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; padding: 4px 0 8px; }
.tr { display: grid; grid-template-columns: minmax(10em, 1.8fr) repeat(6, minmax(0, 1fr)) minmax(7em, 1.2fr); gap: 8px; align-items: center; padding: 9px 16px; border-top: 1px solid var(--line-2); font-size: var(--fs-s); }
.tr.th { border-top: 0; font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .03em; }
.nm { display: flex; flex-direction: column; gap: 1px; min-width: 0; } .nm b { overflow-wrap: anywhere; } .nm small { font-size: var(--fs-xs); color: var(--muted); }
.tr small { color: var(--muted); } .red { color: var(--danger); font-weight: 700; }
.sc { display: flex; align-items: center; gap: 8px; } .sc i { flex: 1; height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; } .sc u { display: block; height: 100%; background: var(--grad); }
.sc.bad u { background: var(--danger); } .sc.bad b { color: var(--danger); } .sc.ok b { color: var(--ok); } .sc b { min-width: 2em; text-align: right; }
.mt { color: var(--muted); font-size: var(--fs-xs); }
.hint { margin: 0; font-size: var(--fs-s); color: var(--muted); line-height: 1.45; }
@media (max-width: 900px) {
  .tr.th { display: none; }
  .tr { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 12px; padding: 12px; } .tr .nm { grid-column: 1 / -1; } .tr .sc { grid-column: 1 / -1; }
  .tr > span[data-l]::before { content: attr(data-l) ': '; color: var(--muted); font-size: var(--fs-xs); font-weight: 700; }
}
</style>
