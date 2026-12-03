<script setup lang="ts">
/** Pul oqimi (Cash Flow): davrda qancha pul kirdi (to'lov usullari) va qayerga chiqdi; kunlik kirim/chiqim va jamg'arma chizig'i. */
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiEmpty, money, toast } from '@restopos/ui'
import AreaChart from '@/hq/charts/AreaChart.vue'

const props = defineProps<{ start: string; end: string; branchId?: string }>()
const D = ref<any>(null)
async function load() {
  try { D.value = await api.get('/finance/cashflow', { start: props.start, end: props.end, ...(props.branchId ? { branch_id: props.branchId } : {}) }) }
  catch (e: any) { toast(e.detail ?? "Yuklab bo'lmadi", 'danger') }
}
onMounted(load)
watch(() => [props.start, props.end, props.branchId], load)
const s = (v: number) => money(v).replace(" so'm", '')
const maxIn = computed(() => Math.max(1, ...(D.value?.inflow.rows ?? []).map((r: any) => r.amount)))
const maxOut = computed(() => Math.max(1, ...(D.value?.outflow.rows ?? []).map((r: any) => r.amount)))
const cum = computed(() => (D.value?.series ?? []).map((r: any) => ({ label: r.date.slice(8, 10) + '.' + r.date.slice(5, 7), value: r.cum })))
const outPts = computed(() => (D.value?.series ?? []).map((r: any) => ({ label: r.date.slice(8, 10) + '.' + r.date.slice(5, 7), value: r.out })))
</script>

<template>
  <div v-if="D" class="cf">
    <section class="sum">
      <div class="k in"><span>Kirdi</span><b>{{ s(D.inflow.total) }}</b><small>to'langan cheklar</small></div>
      <div class="k out"><span>Chiqdi</span><b>{{ s(D.outflow.total) }}</b><small>xarajat, xomashyo, oylik, investitsiya</small></div>
      <div class="k" :class="D.net >= 0 ? 'good' : 'bad'"><span>Qoldi (sof pul oqimi)</span><b>{{ D.net >= 0 ? '+' : '' }}{{ s(D.net) }}</b><small>so'm</small></div>
    </section>
    <div class="two">
      <section class="card">
        <h3>Pul qayerdan keldi</h3>
        <UiEmpty v-if="!D.inflow.rows.length" title="Bu davrda savdo yo'q" />
        <div v-for="r in D.inflow.rows" :key="r.key" class="br"><span class="nm"><b>{{ r.label }}</b><small>{{ r.note }}</small></span>
          <span class="track"><span class="fill" :style="{ width: 100 * r.amount / maxIn + '%' }"></span></span><b class="v">{{ s(r.amount) }}</b></div>
        <h3>Pul qayerga ketdi</h3>
        <UiEmpty v-if="!D.outflow.rows.length" title="Chiqim yozilmagan" />
        <div v-for="(r, i) in D.outflow.rows" :key="i" class="br"><span class="nm"><b>{{ r.label }}</b><small>{{ r.group }}<template v-if="r.note"> · {{ r.note }}</template></small></span>
          <span class="track"><span class="fill o" :style="{ width: 100 * r.amount / maxOut + '%' }"></span></span><b class="v">{{ s(r.amount) }}</b></div>
      </section>
      <div class="col">
        <section class="card">
          <h3>Jamg'arilgan pul oqimi <small>kirim − chiqim, kunma-kun</small></h3>
          <AreaChart v-if="cum.length > 1" :points="cum" :height="200" color="var(--chart-bar)" :every="Math.ceil(cum.length / 8)" />
        </section>
        <section class="card">
          <h3>Kunlik chiqim</h3>
          <AreaChart v-if="outPts.length > 1" :points="outPts" bars :height="160" color="var(--chart-bar)" :every="Math.ceil(outPts.length / 8)" />
        </section>
        <section v-if="D.groups.length" class="card">
          <h3>Chiqim guruhlari</h3>
          <div v-for="g in D.groups" :key="g.label" class="gr"><span>{{ g.label }}</span><b>{{ s(g.amount) }}</b><small>{{ D.outflow.total ? Math.round(100 * g.amount / D.outflow.total) : 0 }}%</small></div>
        </section>
        <p v-for="n in D.notes" :key="n" class="nt">{{ n }}</p>
        <p class="nt">Ombor kirimi avtomatik chiqim sifatida yozilgan bo'lsa, u bu yerda ikki marta sanalmaydi — xomashyo puli ta'minotchiga to'lov va bozorlik qatorlarida.</p>
      </div>
    </div>
  </div>
  <div v-else class="sk" aria-busy="true"><i></i><i></i></div>
</template>

<style scoped>
.cf { display: flex; flex-direction: column; gap: 14px; }
.sum { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k span { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .k small { color: var(--muted); font-size: var(--fs-s); }
.k.good b { color: var(--ok); } .k.bad b { color: var(--danger); }
.two { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); gap: 14px; align-items: start; } .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 14px 16px; display: flex; flex-direction: column; gap: 8px; min-width: 0; }
h3 { margin: 6px 0 2px; font-size: var(--fs-m); font-weight: 800; } h3 small { font-size: var(--fs-s); font-weight: 600; color: var(--muted); margin-left: 6px; }
.br { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(4em, 1fr) auto; align-items: center; gap: 10px; padding: 5px 0; }
.nm { display: flex; flex-direction: column; min-width: 0; } .nm b { font-weight: 700; font-size: var(--fs-s); overflow-wrap: anywhere; } .nm small { color: var(--muted); font-size: var(--fs-xs); }
.track { height: .5em; background: var(--surface-3); border-radius: 4px; overflow: hidden; } .fill { display: block; height: 100%; background: var(--grad); border-radius: 4px; } .fill.o { background: var(--series-4, var(--accent)); }
.v { white-space: nowrap; font-variant-numeric: tabular-nums; }
.gr { display: grid; grid-template-columns: 1fr auto 3em; gap: 10px; padding: 6px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); } .gr small { color: var(--muted); text-align: right; }
.nt { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; }
.sk { display: grid; gap: 12px; } .sk i { display: block; height: 7em; border-radius: var(--radius-l); background: var(--surface-2); }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
@media (max-width: 520px) { .br { grid-template-columns: 1fr auto; } .br .track { grid-column: 1 / -1; grid-row: 2; } }
</style>
