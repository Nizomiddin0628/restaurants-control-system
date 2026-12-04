<script setup lang="ts">
/** Filiallar foydasi: savdo − tannarx − mehnat − o'z xarajati − umumiy xarajat ulushi = sof foyda; yo'qotishlar. */
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiEmpty, money, toast } from '@restopos/ui'

const props = defineProps<{ start: string; end: string }>()
const D = ref<any>(null)
async function load() {
  try { D.value = await api.get('/finance/branches', { start: props.start, end: props.end }) }
  catch (e: any) { toast(e.detail ?? "Yuklab bo'lmadi", 'danger') }
}
onMounted(load)
watch(() => [props.start, props.end], load)
const s = (v: number) => money(v).replace(" so'm", '')
const best = computed(() => Math.max(1, ...(D.value?.rows ?? []).map((r: any) => Math.abs(r.net))))
</script>

<template>
  <div v-if="D" class="bt">
    <UiEmpty v-if="!D.rows.length" title="Filial yo'q" />
    <section v-else class="grid">
      <article v-for="(r, i) in D.rows" :key="r.branch_id" class="card" :class="{ top: i === 0 && r.net > 0, neg: r.net < 0 }">
        <header><span class="no">{{ i + 1 }}</span><h3>{{ r.name }}</h3><span class="sh">savdoning {{ r.share_percent }}%</span></header>
        <div class="net"><span>Sof foyda</span><b :class="r.net >= 0 ? 'good' : 'bad'">{{ s(r.net) }}</b><small>marja {{ r.net_percent }}%</small></div>
        <span class="track"><span class="fill" :class="{ n: r.net < 0 }" :style="{ width: 100 * Math.abs(r.net) / best + '%' }"></span></span>
        <dl>
          <dt>Savdo</dt><dd>{{ s(r.revenue) }} <small>{{ r.orders }} chek · o'rtacha {{ s(r.avg_check) }}</small></dd>
          <dt>Tannarx</dt><dd>−{{ s(r.cogs) }} <small>food cost {{ r.food_cost_percent }}%</small></dd>
          <dt>Mehnat</dt><dd>−{{ s(r.labor) }} <small>{{ r.labor_percent }}%</small></dd>
          <dt>O'z xarajati</dt><dd>{{ r.expenses ? '−' + s(r.expenses) : '0' }}</dd>
          <dt>Umumiy xarajat ulushi</dt><dd>{{ r.shared ? '−' + s(r.shared) : '0' }}</dd>
          <dt>Yo'qotishlar</dt><dd :class="{ bad: r.losses_percent >= 2 }">{{ s(r.losses) }} <small>{{ r.losses_percent }}%</small></dd>
        </dl>
      </article>
    </section>
    <p v-if="D.common_expenses !== null" class="nt">Filialga bog'lanmagan xarajat va oyliklar ({{ s(D.common_expenses) }} so'm) filiallarga savdosiga mutanosib bo'lingan. Jami sof foyda: <b>{{ s(D.total.net) }}</b> so'm.</p>
    <p v-else class="nt">Faqat sizning filialingiz. Umumiy xarajatlarning filialga tushgan ulushi hisobga olingan. Sof foyda: <b>{{ s(D.total.net) }}</b> so'm.</p>
  </div>
  <div v-else class="sk" aria-busy="true"><i></i><i></i></div>
</template>

<style scoped>
.bt { display: flex; flex-direction: column; gap: 14px; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19em), 1fr)); gap: 14px; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 16px 18px; display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.card.top { border-color: var(--accent); } .card.neg { border-color: var(--danger); }
header { display: flex; align-items: center; gap: 10px; min-width: 0; } header h3 { margin: 0; font-size: var(--fs-m); font-weight: 800; flex: 1; min-width: 0; overflow-wrap: anywhere; }
.no { width: 1.9em; height: 1.9em; border-radius: 50%; display: grid; place-items: center; background: var(--surface-3); font-weight: 800; font-size: var(--fs-s); flex-shrink: 0; }
.card.top .no { background: var(--grad); color: #fff; }
.sh { color: var(--muted); font-size: var(--fs-s); white-space: nowrap; }
.net { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; } .net span { color: var(--muted); font-size: var(--fs-s); font-weight: 700; }
.net b { font: 700 var(--fs-2xl)/1.1 var(--font-display); letter-spacing: -.02em; } .net small { color: var(--muted); font-size: var(--fs-s); }
.good { color: var(--ok); } .bad { color: var(--danger); }
.track { height: .5em; background: var(--surface-3); border-radius: 4px; overflow: hidden; } .fill { display: block; height: 100%; background: var(--grad); border-radius: 4px; } .fill.n { background: var(--danger); }
dl { display: grid; grid-template-columns: auto 1fr; gap: 6px 12px; margin: 0; font-size: var(--fs-s); }
dt { color: var(--muted); } dd { margin: 0; text-align: right; font-weight: 700; font-variant-numeric: tabular-nums; } dd small { display: block; color: var(--muted); font-weight: 600; font-size: var(--fs-xs); }
.nt { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; }
.sk { display: grid; gap: 12px; } .sk i { display: block; height: 7em; border-radius: var(--radius-l); background: var(--surface-2); }
</style>
