<script setup lang="ts">
/**
 * v71 Buxgalteriya: kunlik kassa kitobi (har bir so'm qayerdan kelib, qayerga ketgani), oylik va avans to'lovlari,
 * soliq va buxgalter uchun oylik hisobot (Excel). Ma'lumot mavjud modullardan yig'iladi — qo'lda ikkinchi marta yozilmaydi.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, auth as apiAuth } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, money, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'

type Tab = 'cash' | 'payroll' | 'tax'
const a = useAuth(), route = useRoute(), router = useRouter()
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const today = new Date()
const s = (v: number) => money(v).replace(" so'm", '')
const dmy = (v: string) => `${v.slice(8, 10)}.${v.slice(5, 7)}.${v.slice(0, 4)}`
const WEEK = ['Yakshanba', 'Dushanba', 'Seshanba', 'Chorshanba', 'Payshanba', 'Juma', 'Shanba']
const dayName = (v: string) => WEEK[new Date(v + 'T12:00:00').getDay()]
const MONTHS = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentabr', 'oktabr', 'noyabr', 'dekabr']
const monthName = (v: string) => `${MONTHS[Number(v.slice(5, 7)) - 1]} ${v.slice(0, 4)}`

const tab = ref<Tab>((['cash', 'payroll', 'tax'] as Tab[]).includes(route.query.tab as Tab) ? route.query.tab as Tab : 'cash')
watch(tab, (v) => router.replace({ query: { ...route.query, tab: v === 'cash' ? undefined : v } }))
watch(() => route.query.tab, (q) => { if (q && ['cash', 'payroll', 'tax'].includes(q as string)) tab.value = q as Tab })

// ---- filial
const branches = ref<any[]>([])
const branch = ref('')
const scoped = computed(() => (a.me as any)?.branch_all === false)
const bq = () => (branch.value ? { branch_id: branch.value } : {})

// ---- umumiy
const S = ref<any>(null)
async function loadSummary() {
  try { S.value = await api.get('/finance/accounting/summary', bq()) } catch (e: any) { toast(e.detail ?? "Yuklab bo'lmadi", 'danger') }
}

// ---- kassa kitobi
const preset = ref<'7' | 'month' | 'prev' | 'custom'>('7')
const range = ref({ start: iso(new Date(today.getTime() - 6 * 86400000)), end: iso(today) })
function setPreset(p: typeof preset.value) {
  preset.value = p
  if (p === '7') range.value = { start: iso(new Date(today.getTime() - 6 * 86400000)), end: iso(today) }
  if (p === 'month') range.value = { start: iso(new Date(today.getFullYear(), today.getMonth(), 1)), end: iso(today) }
  if (p === 'prev') range.value = { start: iso(new Date(today.getFullYear(), today.getMonth() - 1, 1)), end: iso(new Date(today.getFullYear(), today.getMonth(), 0)) }
}
const CB = ref<any>(null)
const cbLoading = ref(false)
const group = ref('')
async function loadCash() {
  cbLoading.value = true
  try { CB.value = await api.get('/finance/accounting/cashbook', { ...range.value, ...bq() }) }
  catch (e: any) { toast(e.detail ?? "Kassa kitobi yuklanmadi", 'danger') } finally { cbLoading.value = false }
}
const days = computed(() => (CB.value?.days ?? []).map((d: any) => ({ ...d, rows: group.value ? d.rows.filter((r: any) => r.group === group.value) : d.rows }))
  .filter((d: any) => d.rows.length))
const groupNames = computed(() => (CB.value?.groups ?? []).map((g: any) => g.label))

// ---- oylik va avans
const period = ref(iso(today).slice(0, 7))
const P = ref<any>(null)
async function loadPayroll() {
  if (!S.value?.can_payroll) return
  try { P.value = await api.get('/finance/accounting/payroll', { period: period.value + '-01', ...bq() }) }
  catch (e: any) { toast(e.detail ?? "Oyliklar yuklanmadi", 'danger') }
}
const STATUS: Record<string, { l: string; tone: any }> = {
  draft: { l: 'Hisoblangan', tone: 'info' }, approved: { l: 'Tasdiqlangan', tone: 'warn' }, paid: { l: "To'langan", tone: 'ok' },
}
const METHODS = [{ value: 'cash', label: 'Naqd' }, { value: 'card', label: 'Karta' }, { value: 'transfer', label: "Bank o'tkazmasi" }]
const adv = ref<any>(null)
function newAdvance(row?: any) {
  adv.value = { employee_id: String(row?.employee_id ?? P.value?.rows?.[0]?.employee_id ?? ''), amount: '', date: iso(today), method: 'cash', note: '' }
}
const advBusy = ref(false)
async function saveAdvance() {
  const amount = Number(adv.value.amount)
  if (!adv.value.employee_id || !(amount > 0)) { toast('Xodim va summani kiriting', 'danger'); return }
  advBusy.value = true
  try {
    await api.post('/finance/accounting/advances', { ...adv.value, employee_id: Number(adv.value.employee_id), amount })
    toast('Avans yozildi', 'ok'); adv.value = null
    await Promise.all([loadPayroll(), loadSummary()]); if (CB.value) loadCash()
  } catch (e: any) { toast(e.detail ?? "Saqlab bo'lmadi", 'danger') } finally { advBusy.value = false }
}
async function delAdvance(x: any) {
  if (!confirm(`${dmy(x.date)} dagi ${s(x.amount)} so'm avansni o'chirasizmi?`)) return
  try { await api.del(`/finance/accounting/advances/${x.id}`); toast("O'chirildi", 'ok'); await Promise.all([loadPayroll(), loadSummary()]) }
  catch (e: any) { toast(e.detail ?? "O'chirib bo'lmadi", 'danger') }
}
async function markPaid(r: any) {
  if (!confirm(`${r.name}ga ${s(r.due)} so'm oylik berildimi? «To'langan» deb belgilanadi.`)) return
  try { await api.post(`/hr/payroll/${r.payslip_id}/status?status=paid`); toast("Oylik to'langan deb belgilandi", 'ok'); await Promise.all([loadPayroll(), loadSummary()]) }
  catch (e: any) { toast(e.detail ?? "Belgilab bo'lmadi", 'danger') }
}
const empOpts = computed(() => (P.value?.rows ?? []).filter((r: any) => r.status !== 'paid').map((r: any) => ({ value: String(r.employee_id), label: `${r.name} · ${r.position}` })))

// ---- soliq
const taxMonth = ref(iso(today).slice(0, 7))
const T = ref<any>(null)
async function loadTax() {
  try { T.value = await api.get('/finance/accounting/tax', { month: taxMonth.value + '-01', ...bq() }) }
  catch (e: any) { toast(e.detail ?? "Hisobot yuklanmadi", 'danger') }
}
const METHOD_L: Record<string, string> = { cash: 'Naqd', card: 'Karta', click: 'Click', payme: 'Payme', uzum: 'Uzum', transfer: "O'tkazma", aggregator: 'Yetkazib berish servislari' }
const xlsBusy = ref(false)
async function downloadTax() {
  xlsBusy.value = true
  const url = `/api/v1/finance/accounting/tax.xlsx?month=${taxMonth.value}-01${branch.value ? '&branch_id=' + branch.value : ''}`
  try {
    const r = await fetch(url, { headers: { Authorization: `Bearer ${apiAuth.token}` } })
    if (!r.ok) throw new Error((await r.json().catch(() => ({})))?.detail ?? 'Excel tayyorlanmadi')
    const u = URL.createObjectURL(await r.blob()); const el = document.createElement('a')
    el.href = u; el.download = `buxgalteriya_${taxMonth.value}.xlsx`; el.click(); setTimeout(() => URL.revokeObjectURL(u), 2000)
  } catch (e: any) { toast(e.message, 'danger') } finally { xlsBusy.value = false }
}

function loadTab() {
  if (tab.value === 'cash') loadCash()
  if (tab.value === 'payroll') loadPayroll()
  if (tab.value === 'tax') loadTax()
}
onMounted(async () => {
  try {
    const all: any[] = (await api.get('/branches')) ?? []
    const mine = scoped.value ? new Set(((a.me as any)?.branches ?? []).map((b: any) => b.id)) : null
    branches.value = mine ? all.filter((b: any) => mine.has(b.id)) : all
  } catch { /* filiallar ro'yxati bo'lmasa ham ishlaydi */ }
  await loadSummary(); loadTab()
})
watch(tab, loadTab)
watch(range, loadCash, { deep: true })
watch(period, loadPayroll)
watch(taxMonth, loadTax)
watch(branch, async () => { await loadSummary(); loadTab() })
</script>

<template>
  <div class="acc">
    <header class="hd">
      <div><h1>Buxgalteriya</h1><p>Kassa kitobi, oylik va avanslar, soliq uchun oylik hisobot</p></div>
      <UiSelect v-if="!scoped || branches.length > 1" v-model="branch" :options="[...(scoped ? [] : [{ value: '', label: 'Barcha filiallar' }]), ...branches.map((b: any) => ({ value: String(b.id), label: b.name }))]" />
    </header>

    <section v-if="S" class="sum">
      <div class="k"><span>Bugun</span><b :class="S.today.net >= 0 ? 'good' : 'bad'">{{ S.today.net >= 0 ? '+' : '' }}{{ s(S.today.net) }}</b><small>kirdi {{ s(S.today.total_in) }} · chiqdi {{ s(S.today.total_out) }}</small></div>
      <div class="k"><span>Shu oy</span><b :class="S.month.net >= 0 ? 'good' : 'bad'">{{ S.month.net >= 0 ? '+' : '' }}{{ s(S.month.net) }}</b><small>kirdi {{ s(S.month.total_in) }} · chiqdi {{ s(S.month.total_out) }}</small></div>
      <div class="k"><span>Kassalarda naqd</span><b>{{ s(S.cash.total) }}</b><small>{{ S.cash.rows.length ? S.cash.rows.map((r: any) => r.label).join(', ') : "ochiq smena yo'q" }}</small></div>
      <div v-if="S.payroll" class="k" :class="{ warn: S.payroll.due > 0 }"><span>Oylik qarzi</span><b>{{ s(S.payroll.due) }}</b><small>{{ S.payroll.not_computed ? `${S.payroll.not_computed} xodimga hali hisoblanmagan` : `avans ${s(S.payroll.advances)} berilgan` }}</small></div>
      <div v-else class="k"><span>Biz qarzmiz</span><b>{{ s(S.debts.we_owe_total) }}</b><small>bizga qarz: {{ s(S.debts.owed_to_us_total) }}</small></div>
    </section>
    <div v-else class="sk"><i></i></div>

    <nav class="tabs">
      <button :class="{ on: tab === 'cash' }" @click="tab = 'cash'">Kassa kitobi</button>
      <button v-if="S?.can_payroll" :class="{ on: tab === 'payroll' }" @click="tab = 'payroll'">Oylik va avans</button>
      <button :class="{ on: tab === 'tax' }" @click="tab = 'tax'">Soliq hisoboti</button>
    </nav>

    <!-- KASSA KITOBI -->
    <template v-if="tab === 'cash'">
      <div class="bar">
        <div class="seg">
          <button :class="{ on: preset === '7' }" @click="setPreset('7')">7 kun</button>
          <button :class="{ on: preset === 'month' }" @click="setPreset('month')">Shu oy</button>
          <button :class="{ on: preset === 'prev' }" @click="setPreset('prev')">O'tgan oy</button>
        </div>
        <input v-model="range.start" type="date" class="dt" @change="preset = 'custom'" /><span class="dash">—</span><input v-model="range.end" type="date" class="dt" @change="preset = 'custom'" />
        <UiSelect v-if="groupNames.length > 1" v-model="group" :options="[{ value: '', label: 'Hammasi' }, ...groupNames.map((g: string) => ({ value: g, label: g }))]" />
      </div>
      <template v-if="CB">
        <section class="tot">
          <div><small>Kirdi</small><b class="good">+{{ s(CB.total_in) }}</b></div>
          <div><small>Chiqdi</small><b class="bad">−{{ s(CB.total_out) }}</b></div>
          <div><small>Qoldi</small><b>{{ CB.net >= 0 ? '+' : '' }}{{ s(CB.net) }}</b></div>
          <div v-if="CB.transfer"><small>Kassadan topshirildi</small><b>{{ s(CB.transfer) }}</b></div>
        </section>
        <div class="two">
          <div class="book">
            <UiEmpty v-if="!days.length" title="Bu davrda pul harakati yo'q" />
            <section v-for="d in days" :key="d.date" class="day">
              <header><b>{{ dmy(d.date) }}</b><small>{{ dayName(d.date) }}</small><span class="sp"></span>
                <span class="good">+{{ s(d.in) }}</span><span class="bad">−{{ s(d.out) }}</span></header>
              <div v-for="(r, i) in d.rows" :key="i" class="row" :class="r.kind">
                <span class="tm">{{ r.time }}</span>
                <span class="nm"><RouterLink v-if="r.route" :to="r.route">{{ r.label }}</RouterLink><b v-else>{{ r.label }}</b>
                  <small>{{ r.group }} · {{ r.method_label }}<template v-if="r.note"> · {{ r.note }}</template></small></span>
                <b class="am">{{ r.kind === 'in' ? '+' : r.kind === 'out' ? '−' : '⇄ ' }}{{ s(r.amount) }}</b>
              </div>
            </section>
          </div>
          <aside class="col">
            <section class="card">
              <h3>Guruhlar bo'yicha</h3>
              <div v-for="g in CB.groups" :key="g.label" class="gr"><span>{{ g.label }}</span><b class="good">{{ g.in ? '+' + s(g.in) : '' }}</b><b class="bad">{{ g.out ? '−' + s(g.out) : '' }}</b></div>
            </section>
            <section class="card">
              <h3>To'lov usuli bo'yicha</h3>
              <div v-for="m in CB.methods" :key="m.label" class="gr"><span>{{ m.label }}</span><b class="good">{{ m.in ? '+' + s(m.in) : '' }}</b><b class="bad">{{ m.out ? '−' + s(m.out) : '' }}</b></div>
            </section>
            <p v-for="n in CB.notes" :key="n" class="nt">{{ n }}</p>
            <p class="nt">Savdo kun oxirida to'lov usuli bo'yicha bitta qator bo'lib yoziladi. Ombor kirimi pul sifatida ikki marta sanalmaydi: xomashyo puli bozorlik va ta'minotchiga to'lov qatorlarida.</p>
          </aside>
        </div>
      </template>
      <div v-else-if="cbLoading" class="sk"><i></i><i></i></div>
    </template>

    <!-- OYLIK VA AVANS -->
    <template v-if="tab === 'payroll' && S?.can_payroll">
      <div class="bar">
        <input v-model="period" type="month" class="dt" />
        <span class="sp"></span>
        <RouterLink to="/hr?tab=payroll" class="lnk"><UiIcon name="repeat" :size="14" /> Oylikni hisoblash</RouterLink>
        <UiButton variant="brand" size="s" @click="newAdvance()"><UiIcon name="plus" :size="14" /> Avans berish</UiButton>
      </div>
      <template v-if="P">
        <section class="tot">
          <div><small>Hisoblangan oylik</small><b>{{ s(P.totals.gross) }}</b></div>
          <div><small>Avans berildi</small><b>{{ s(P.totals.advances) }}</b></div>
          <div><small>To'landi</small><b class="good">{{ s(P.totals.paid) }}</b></div>
          <div><small>Berish kerak</small><b :class="{ bad: P.totals.due > 0 }">{{ s(P.totals.due) }}</b></div>
        </section>
        <p v-if="P.totals.not_computed" class="nt warnline">{{ P.totals.not_computed }} xodimga {{ monthName(period + '-01') }} oyligi hali hisoblanmagan. Avansni hisoblashdan oldin ham berish mumkin — hisoblanganda o'zi ayriladi.</p>
        <div class="card list">
          <UiEmpty v-if="!P.rows.length" title="Xodimlar yo'q" />
          <div v-for="r in P.rows" :key="r.employee_id" class="pr" :class="{ done: r.status === 'paid' }">
            <span class="nm"><b>{{ r.name }}</b><small>{{ r.position }}<template v-if="r.branch"> · {{ r.branch }}</template></small></span>
            <span class="nums">
              <span><small>Oylik</small><b>{{ r.gross == null ? '—' : s(r.gross) }}</b></span>
              <span><small>Avans</small><b>{{ r.advance_total ? s(r.advance_total) : '—' }}</b></span>
              <span><small>{{ r.status === 'paid' ? "To'landi" : 'Qoldi' }}</small><b>{{ r.status === 'paid' ? s(r.paid) : r.gross == null ? '—' : s(r.due) }}</b></span>
            </span>
            <span class="st"><UiChip v-if="r.status" :tone="STATUS[r.status]?.tone">{{ STATUS[r.status]?.l ?? r.status }}</UiChip><UiChip v-else tone="neutral">Hisoblanmagan</UiChip></span>
            <span class="act">
              <UiButton v-if="r.status !== 'paid'" size="s" variant="ghost" @click="newAdvance(r)">Avans</UiButton>
              <UiButton v-if="P.can_pay && r.payslip_id && r.status !== 'paid' && r.due > 0" size="s" variant="secondary" @click="markPaid(r)">To'landi</UiButton>
            </span>
            <div v-if="r.advances.length" class="advs">
              <span v-for="x in r.advances" :key="x.id" class="adv">{{ dmy(x.date) }} · {{ s(x.amount) }}<template v-if="x.note"> · {{ x.note }}</template>
                <button v-if="r.status !== 'paid'" type="button" title="O'chirish" @click="delAdvance(x)">×</button></span>
            </div>
          </div>
        </div>
      </template>
      <div v-else class="sk"><i></i><i></i></div>
    </template>

    <!-- SOLIQ -->
    <template v-if="tab === 'tax'">
      <div class="bar">
        <input v-model="taxMonth" type="month" class="dt" />
        <span class="sp"></span>
        <UiButton v-if="S?.can_edit || S?.can_payroll" variant="brand" size="s" :disabled="xlsBusy" @click="downloadTax"><UiIcon name="doc" :size="14" /> {{ xlsBusy ? 'Tayyorlanmoqda…' : 'Excel yuklab olish' }}</UiButton>
      </div>
      <template v-if="T">
        <section class="tot">
          <div><small>Tushum ({{ monthName(T.period.start) }})</small><b>{{ s(T.revenue) }}</b></div>
          <div><small>Cheklar</small><b>{{ T.orders }}</b></div>
          <div><small>Xarajatlar</small><b>{{ s(T.expenses_total) }}</b></div>
          <div><small>Aylanma solig'i (taxminan, {{ T.tax_percent }}%)</small><b class="bad">{{ s(T.tax_estimate) }}</b></div>
        </section>
        <div class="two">
          <section class="card">
            <h3>Tushum to'lov usuli bo'yicha</h3>
            <template v-for="(v, k) in T.sales" :key="k"><div v-if="v" class="gr2"><span>{{ METHOD_L[k] ?? k }}</span><b>{{ s(v as number) }}</b></div></template>
            <div class="gr2 sm"><span>Chegirmalar</span><b>{{ s(T.discount) }}</b></div>
            <div class="gr2 sm"><span>Qaytarilgan cheklar</span><b>{{ s(T.refunded) }}</b></div>
          </section>
          <div class="col">
            <section class="card">
              <h3>Xarajatlar</h3>
              <UiEmpty v-if="!T.expenses.length" title="Xarajat yozilmagan" />
              <div v-for="x in T.expenses" :key="x.category" class="gr2"><span>{{ x.category }}</span><b>{{ s(x.amount) }}</b></div>
            </section>
            <section v-if="T.payroll" class="card">
              <h3>Oylik fondi</h3>
              <div class="gr2"><span>Hisoblangan</span><b>{{ s(T.payroll.gross) }}</b></div>
              <div class="gr2"><span>To'langan</span><b>{{ s(T.payroll.paid) }}</b></div>
            </section>
            <p class="nt">Soliq summasi taxminiy: tushumdan {{ T.tax_percent }}% olinadi. Foizni <RouterLink to="/module-settings?m=finance" class="lnk">Modul sozlamalari → Moliya</RouterLink> sahifasida o'zgartirasiz. Rasmiy hisobotni buxgalteringiz bilan tekshiring. Excel faylda kunlik savdo, xarajatlar, oyliklar va kassa kitobi alohida varaqlarda.</p>
          </div>
        </div>
      </template>
      <div v-else class="sk"><i></i><i></i></div>
    </template>

    <UiDrawer :open="!!adv" title="Avans berish" width="440px" no-guard @close="adv = null">
      <template v-if="adv">
        <UiSelect v-model="adv.employee_id" label="Xodim" :options="empOpts" />
        <UiInput v-model="adv.amount" type="number" label="Summa" suffix="so'm" />
        <UiInput v-model="adv.date" type="date" label="Sana" />
        <UiSelect v-model="adv.method" label="Qanday berildi" :options="METHODS" />
        <UiInput v-model="adv.note" label="Izoh" placeholder="ixtiyoriy" />
        <p class="nt">Avans shu oyning oyligidan ayriladi. Oylik hali hisoblanmagan bo'lsa, hisoblanganda o'zi ayriladi.</p>
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="adv = null">Bekor</UiButton><UiButton variant="brand" :disabled="advBusy" @click="saveAdvance">Saqlash</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.acc { display: flex; flex-direction: column; gap: 14px; }
.hd { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.hd h1 { margin: 0; font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; } .hd p { margin: 2px 0 0; color: var(--muted); font-size: var(--fs-s); }
.sum { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k span { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-xl)/1.15 var(--font-display); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .k small { color: var(--muted); font-size: var(--fs-s); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.k.warn { border-color: var(--warn, var(--accent)); }
.good { color: var(--ok); } .bad { color: var(--danger); }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; }
.tabs button { flex-shrink: 0; border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2px solid transparent; white-space: nowrap; }
.tabs button.on { color: var(--accent); border-bottom-color: var(--accent); }
.bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; } .sp { flex: 1; } .dash { color: var(--muted); }
.seg { display: inline-flex; background: var(--surface-2); border-radius: var(--radius-m, 10px); padding: 3px; }
.seg button { border: 0; background: transparent; padding: 6px 12px; border-radius: 8px; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); cursor: pointer; }
.seg button.on { background: var(--surface); color: var(--text); box-shadow: var(--shadow-s); }
.dt { font: inherit; font-size: var(--fs-s); padding: 7px 10px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); color: var(--text); }
.lnk { display: inline-flex; align-items: center; gap: 4px; font-size: var(--fs-s); font-weight: 700; color: var(--accent); text-decoration: none; }
.tot { display: flex; gap: 22px; flex-wrap: wrap; padding: 4px 2px; }
.tot div { display: flex; flex-direction: column; } .tot small { color: var(--muted); font-size: var(--fs-xs); font-weight: 700; } .tot b { font-size: var(--fs-l); font-variant-numeric: tabular-nums; }
.two { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr); gap: 14px; align-items: start; } .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 14px 16px; display: flex; flex-direction: column; gap: 6px; min-width: 0; }
h3 { margin: 2px 0 4px; font-size: var(--fs-m); font-weight: 800; }
.book { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.day { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); overflow: hidden; }
.day header { display: flex; align-items: baseline; gap: 8px; padding: 10px 14px; background: var(--surface-2); font-size: var(--fs-s); }
.day header small { color: var(--muted); } .day header span { font-weight: 800; font-variant-numeric: tabular-nums; }
.row { display: grid; grid-template-columns: 3.2em minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 8px 14px; border-top: 1px solid var(--line-2); }
.tm { color: var(--muted); font-size: var(--fs-xs); font-variant-numeric: tabular-nums; }
.nm { display: flex; flex-direction: column; min-width: 0; } .nm b, .nm a { font-weight: 700; font-size: var(--fs-s); overflow-wrap: anywhere; color: var(--text); text-decoration: none; } .nm a:hover { color: var(--accent); }
.nm small { color: var(--muted); font-size: var(--fs-xs); }
.am { white-space: nowrap; font-variant-numeric: tabular-nums; } .row.in .am { color: var(--ok); } .row.out .am { color: var(--danger); } .row.transfer .am { color: var(--muted); }
.gr { display: grid; grid-template-columns: 1fr auto auto; gap: 10px; padding: 6px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); font-variant-numeric: tabular-nums; }
.gr2 { display: flex; justify-content: space-between; gap: 10px; padding: 6px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); font-variant-numeric: tabular-nums; } .gr2.sm { color: var(--muted); }
.nt { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; } .warnline { color: var(--text); }
.list { padding: 4px 16px; gap: 0; }
.pr { display: grid; grid-template-columns: minmax(10em, 1.2fr) minmax(0, 2fr) auto auto; gap: 12px; align-items: center; padding: 10px 0; border-top: 1px solid var(--line-2); }
.pr:first-child { border-top: 0; } .pr.done { opacity: .7; }
.nums { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; } .nums span { display: flex; flex-direction: column; } .nums small { color: var(--muted); font-size: var(--fs-xs); } .nums b { font-variant-numeric: tabular-nums; font-size: var(--fs-s); }
.act { display: flex; gap: 6px; justify-content: flex-end; }
.advs { grid-column: 1 / -1; display: flex; gap: 6px; flex-wrap: wrap; }
.adv { display: inline-flex; align-items: center; gap: 4px; background: var(--surface-2); border-radius: 999px; padding: 3px 4px 3px 10px; font-size: var(--fs-xs); font-weight: 600; }
.adv button { border: 0; background: transparent; color: var(--muted); cursor: pointer; font-size: 15px; line-height: 1; padding: 0 6px; }
.sk { display: grid; gap: 12px; } .sk i { display: block; height: 6em; border-radius: var(--radius-l); background: var(--surface-2); }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
@media (max-width: 760px) { .pr { grid-template-columns: 1fr auto; } .nums { grid-column: 1 / -1; grid-row: 2; } .act { grid-column: 1 / -1; justify-content: flex-start; } }
</style>
