<script setup lang="ts">
/** Boshqaruv balansi (bugun): nimamiz bor va qancha qarzimiz bor; «Kim kimga qarzdor» ro'yxati. */
import { onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { api } from '@restopos/api'
import { UiChip, UiEmpty, money, toast } from '@restopos/ui'
import { dmy } from '@/utils/dt'

const props = defineProps<{ branchId?: string }>()
const D = ref<any>(null)
async function load() {
  try { D.value = await api.get('/finance/balance', props.branchId ? { branch_id: props.branchId } : {}) }
  catch (e: any) { toast(e.detail ?? "Yuklab bo'lmadi", 'danger') }
}
onMounted(load)
watch(() => props.branchId, load)
const s = (v: number) => money(v).replace(" so'm", '')
const KIND: Record<string, string> = { supplier: "Ta'minotchi", salary: 'Oylik', bonus: 'Bonus', buyer: 'Bozorchi', checks: 'Cheklar' }
</script>

<template>
  <div v-if="D" class="bl">
    <section class="sum">
      <div class="k"><span>Bizda bor</span><b>{{ s(D.assets_total) }}</b><small>naqd, ombor, jihozlar, olinadigan pul</small></div>
      <div class="k"><span>Qarzimiz</span><b class="bad">{{ s(D.liabilities_total) }}</b><small>ta'minotchi, oylik, mijoz bonusi</small></div>
      <div class="k hero"><span>O'z mablag'imiz</span><b>{{ s(D.equity) }}</b><small>{{ dmy(D.as_of) }} holatiga</small></div>
    </section>
    <div class="two">
      <section class="card">
        <h3>Nimamiz bor</h3>
        <RouterLink v-for="a in D.assets" :key="a.key" :to="a.route" class="ln"><span>{{ a.label }}</span><b>{{ s(a.amount) }}</b></RouterLink>
        <div class="ln tot"><span>Jami</span><b>{{ s(D.assets_total) }}</b></div>
        <h3>Qarzimiz</h3>
        <UiEmpty v-if="!D.liabilities.length" title="Qarz yo'q" />
        <RouterLink v-for="x in D.liabilities" :key="x.key" :to="x.route" class="ln"><span>{{ x.label }}</span><b class="bad">{{ s(x.amount) }}</b></RouterLink>
        <div class="ln tot"><span>O'z mablag'imiz = bor − qarz</span><b>{{ s(D.equity) }}</b></div>
      </section>
      <div class="col">
        <section class="card">
          <h3>Biz qarzdormiz <small>{{ s(D.debts.we_owe_total) }}</small></h3>
          <UiEmpty v-if="!D.debts.we_owe.length" title="Hech kimga qarzimiz yo'q" />
          <RouterLink v-for="(x, i) in D.debts.we_owe" :key="i" :to="x.route" class="dr">
            <span class="fm"><b>{{ x.who }}</b><small>{{ x.note }}</small></span>
            <UiChip :tone="x.overdue ? 'danger' : 'neutral'">{{ x.overdue ? 'muddati o\'tgan' : KIND[x.kind] }}</UiChip><b class="am">{{ s(x.amount) }}</b>
          </RouterLink>
        </section>
        <section class="card">
          <h3>Bizga qarzdor <small>{{ s(D.debts.owed_to_us_total) }}</small></h3>
          <UiEmpty v-if="!D.debts.owed_to_us.length" title="Hech kim qarzdor emas" />
          <RouterLink v-for="(x, i) in D.debts.owed_to_us" :key="i" :to="x.route" class="dr">
            <span class="fm"><b>{{ x.who }}</b><small>{{ x.note }}</small></span>
            <UiChip :tone="x.overdue ? 'warn' : 'neutral'">{{ KIND[x.kind] }}</UiChip><b class="am">{{ s(x.amount) }}</b>
          </RouterLink>
        </section>
        <p v-for="n in D.notes" :key="n" class="nt">{{ n }}</p>
        <p class="nt">Soddalashtirilgan boshqaruv balansi: bankdagi pul va soliq qarzlari hisobga olinmagan. Jihozlar narxi eskirish ayirilgan holda.</p>
      </div>
    </div>
  </div>
  <div v-else class="sk" aria-busy="true"><i></i><i></i></div>
</template>

<style scoped>
.bl { display: flex; flex-direction: column; gap: 14px; }
.sum { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k span { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .k small { color: var(--muted); font-size: var(--fs-s); }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero span, .k.hero small { color: rgba(255, 255, 255, .85); }
.bad { color: var(--danger); }
.two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); gap: 14px; align-items: start; } .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 14px 16px; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
h3 { margin: 8px 0 6px; font-size: var(--fs-m); font-weight: 800; } h3:first-child { margin-top: 0; } h3 small { font-size: var(--fs-s); color: var(--muted); font-weight: 700; margin-left: 6px; }
.ln { display: flex; justify-content: space-between; gap: 10px; padding: 8px 0; border-top: 1px solid var(--line-2); color: var(--ink); text-decoration: none; font-size: var(--fs-s); }
.ln b { white-space: nowrap; font-variant-numeric: tabular-nums; } a.ln:hover span { color: var(--accent); }
.ln.tot { font-weight: 800; border-top: 1.5px solid var(--line); }
.dr { display: flex; align-items: center; gap: 10px; padding: 9px 0; border-top: 1px solid var(--line-2); color: var(--ink); text-decoration: none; flex-wrap: wrap; }
.dr:hover b { color: var(--accent); }
.fm { flex: 1 1 12em; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .fm b { font-weight: 700; overflow-wrap: anywhere; } .fm small { font-size: var(--fs-s); color: var(--muted); }
.am { white-space: nowrap; font-variant-numeric: tabular-nums; min-width: 6em; text-align: right; }
.nt { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; }
.sk { display: grid; gap: 12px; } .sk i { display: block; height: 7em; border-radius: var(--radius-l); background: var(--surface-2); }
@media (max-width: 1000px) { .two { grid-template-columns: 1fr; } }
</style>
