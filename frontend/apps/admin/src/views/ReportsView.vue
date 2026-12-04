<script setup lang="ts">
/**
 * Hisobotlar: P&L (daromad − tannarx − mehnat − chiqimlar), kunlik savdo, soatlar, top taomlar,
 * menyu muhandisligi (Yulduz/Ot/Jumboq/It), to'lov usullari, filiallar; chiqimlar; to'lov sozlamalari; Excel.
 * Grafiklar: bitta o'lchov = bitta rang (--chart-bar); sinflar rang + yozuv bilan.
 * v52: bosh sahifa (v50) uslubi — sarlavha + siljuvchi davr tanlovi, sanab chiqadigan raqamlar,
 * o'tgan davr bilan solishtiruvchi asosiy grafik (punktir), «Xulosalar» (faqat ma'lumotdan), rangli KPI kartalar.
 */
import { num } from '@/utils/dt'
import AreaChart from '@/hq/charts/AreaChart.vue'
import BalanceTab from '@/components/finance/BalanceTab.vue'
import BranchesTab from '@/components/finance/BranchesTab.vue'
import CashFlowTab from '@/components/finance/CashFlowTab.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, auth as apiAuth } from '@restopos/api'
import { UiButton, UiCard, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, money, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { useRoute, useRouter } from 'vue-router'

const a = useAuth(), router = useRouter(), route = useRoute()
type Tab = 'pnl' | 'sales' | 'menu' | 'cash' | 'balance' | 'branches' | 'expenses' | 'payments'
const TABS_ALL: Tab[] = ['pnl', 'sales', 'menu', 'cash', 'balance', 'branches', 'expenses', 'payments']
const tab = ref<Tab>(TABS_ALL.includes(route.query.tab as Tab) ? route.query.tab as Tab : 'pnl')
const tabsEl = ref<HTMLElement | null>(null)
/** KPI kartasi → tegishli tab (daromad → savdo, food cost → menyu tahlili, sof foyda → chiqimlar) */
function kpiGo(t: Tab) { tab.value = t; requestAnimationFrame(() => tabsEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })) }
const d = ref<any>(null)
const loading = ref(false)
const branches = ref<any[]>([])
const iso = (x: Date) => new Date(x.getTime() - x.getTimezoneOffset() * 60000).toISOString().slice(0, 10)   // mahalliy sana
const today = new Date()
const range = ref({ start: iso(new Date(today.getTime() - 29 * 86400000)), end: iso(today), branch_id: '' })
const PRESETS = [
  { l: 'Bugun', f: () => [iso(today), iso(today)] }, { l: 'Kecha', f: () => { const y = new Date(today.getTime() - 86400000); return [iso(y), iso(y)] } },
  { l: '7 kun', f: () => [iso(new Date(today.getTime() - 6 * 86400000)), iso(today)] }, { l: '30 kun', f: () => [iso(new Date(today.getTime() - 29 * 86400000)), iso(today)] },
  { l: 'Shu oy', f: () => [iso(new Date(today.getFullYear(), today.getMonth(), 1)), iso(today)] },
]
const TARGET = { fc: 32, labor: 25 }

async function load() {
  loading.value = true
  try {
    d.value = await api.get('/finance/dashboard', { start: range.value.start, end: range.value.end, branch_id: range.value.branch_id || undefined })
    if (!branches.value.length) {
      const all: any[] = (await api.get('/branches')) ?? []
      // v65: filial direktori — faqat o'z filiallari (server ham boshqasini bermaydi)
      const mine = (a.me as any)?.branch_all === false ? new Set(((a.me as any)?.branches ?? []).map((b: any) => b.id)) : null
      branches.value = mine ? all.filter((b: any) => mine.has(b.id)) : all
    }
  } catch (e: any) { toast(e.detail ?? 'Hisobot yuklanmadi', 'danger') } finally { loading.value = false }
}
onMounted(() => { load(); loadExpenses(); loadPay(); addEventListener('resize', movePill, { passive: true }) })
onBeforeUnmount(() => removeEventListener('resize', movePill))
watch(range, () => { load(); loadExpenses() }, { deep: true })
watch(() => route.query.tab, (q) => { if (q && (TABS_ALL as string[]).includes(q as string)) tab.value = q as Tab })
watch(tab, (v) => router.replace({ query: { ...route.query, tab: v === 'pnl' ? undefined : v } }))

const p = computed(() => d.value?.pnl)
const daily = computed(() => d.value?.daily ?? [])
const maxDaily = computed(() => Math.max(1, ...daily.value.map((x: any) => x.revenue)))
const hourly = computed(() => d.value?.hourly ?? [])
const maxHour = computed(() => Math.max(1, ...hourly.value.map((x: any) => x.revenue)))
const methods = computed(() => d.value?.by_method ?? [])
const maxMethod = computed(() => Math.max(1, ...methods.value.map((x: any) => x.total)))
const ME: Record<string, { l: string; tone: any; tip: string }> = {
  star: { l: 'Yulduz', tone: 'ok', tip: 'Ko\'p sotiladi, marjasi baland — saqlang, birinchi qatorga qo\'ying' },
  plowhorse: { l: 'Ot', tone: 'warn', tip: 'Ko\'p sotiladi, marjasi past — narxni oshiring yoki tex-kartani arzonlashtiring' },
  puzzle: { l: 'Jumboq', tone: 'info', tip: 'Kam sotiladi, marjasi baland — reklama qiling, kombo\'ga qo\'shing' },
  dog: { l: 'It', tone: 'danger', tip: 'Kam sotiladi, marjasi past — menyudan olib tashlashni o\'ylang' },
}
const METHOD_L: Record<string, string> = { cash: 'Naqd', card: 'Karta', click: 'Click', payme: 'Payme', uzum: 'Uzum', transfer: 'O\'tkazma' }
const short = (v: number) => v >= 1_000_000 ? (v / 1_000_000).toFixed(1) + ' mln' : v >= 1000 ? Math.round(v / 1000) + ' ming' : String(v)
const deltaTone = (v: number | null, invert = false) => v == null ? 'muted' : (invert ? v <= 0 : v >= 0) ? 'ok' : 'danger'
function exportXlsx() {
  const url = `/api/v1/finance/export.xlsx?start=${range.value.start}&end=${range.value.end}${range.value.branch_id ? '&branch_id=' + range.value.branch_id : ''}`
  fetch(url, { headers: { Authorization: `Bearer ${apiAuth.token}` } }).then(r => r.blob()).then(b => { const u = URL.createObjectURL(b); const el = document.createElement('a'); el.href = u; el.download = `hisobot_${range.value.start}_${range.value.end}.xlsx`; el.click() })
}

// ---- chiqimlar
const expenses = ref<any[]>([]); const cats = ref<any[]>([]); const expDrawer = ref(false); const exp = ref<any>(null)
async function loadExpenses() { cats.value = await api.get('/finance/categories'); expenses.value = await api.get('/finance/expenses', { start: range.value.start, end: range.value.end }) }
function openExp(x?: any) { exp.value = x ? { ...x } : { date: iso(today), category_id: cats.value[0]?.id, amount: 0, note: '', branch_id: null }; expDrawer.value = true }
async function saveExp() {
  try { exp.value.id ? await api.put(`/finance/expenses/${exp.value.id}`, { ...exp.value, amount: Number(exp.value.amount) }) : await api.post('/finance/expenses', { ...exp.value, amount: Number(exp.value.amount) }); expDrawer.value = false; await loadExpenses(); await load(); toast('Saqlandi') }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function delExp(x: any) { if (!confirm('O\'chirilsinmi?')) return; await api.del(`/finance/expenses/${x.id}`); await loadExpenses(); await load() }
async function addCat() { const name = prompt('Yangi chiqim kategoriyasi:'); if (!name) return; await api.post('/finance/categories', { name }); await loadExpenses() }

// ---- to'lov sozlamalari
const pay = ref<any>(null); const rates = ref<any>(null)
async function loadPay() { if (a.can('core.settings.view')) pay.value = await api.get('/payments/settings').catch(() => null); rates.value = await api.get('/finance/rates').catch(() => null) }
async function savePay() { try { await api.put('/payments/settings', pay.value); toast('To\'lov sozlamalari saqlandi'); await loadPay() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }

// ---------- sarlavha: davr tanlovi (siljuvchi «pill»)
const activePreset = computed(() => PRESETS.findIndex(pr => { const [s, e] = pr.f(); return s === range.value.start && e === range.value.end }))
const segEl = ref<HTMLElement | null>(null)
const pill = ref({ x: 0, w: 0 })
function movePill() {
  const el = segEl.value?.querySelector<HTMLElement>('button.on')
  pill.value = el ? { x: el.offsetLeft, w: el.offsetWidth } : { x: pill.value.x, w: 0 }
}
watch([activePreset, d], () => nextTick(movePill))
const dm = (s: string) => { const [, m, dd] = s.split('-'); return `${dd}.${m}` }
const rangeLabel = computed(() => range.value.start === range.value.end ? dm(range.value.start) : `${dm(range.value.start)} — ${dm(range.value.end)}`)
const scoped = computed(() => (a.me as any)?.branch_all === false)
const branchName = computed(() => branches.value.find((b: any) => String(b.id) === range.value.branch_id)?.name
  ?? (scoped.value ? (branches.value[0]?.name ?? 'Mening filialim') : 'Barcha filiallar'))
const prevLabel = computed(() => d.value?.prev_period ? (d.value.prev_period.start === d.value.prev_period.end ? dm(d.value.prev_period.start) : `${dm(d.value.prev_period.start)} — ${dm(d.value.prev_period.end)}`) : '')

// ---------- raqamlar silliq sanaladi (harakatni kamaytirish yoqilgan bo'lsa — darhol)
const reduce = typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches
const shown = ref<Record<string, number>>({})
function countTo(key: string, to: number, dur = 1000) {
  const from = shown.value[key] ?? 0
  if (reduce || from === to) { shown.value = { ...shown.value, [key]: to }; return }
  const t0 = performance.now()
  const step = (now: number) => {
    const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3)
    shown.value = { ...shown.value, [key]: from + (to - from) * e }
    if (k < 1) requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}
const big = (v: number) => {
  const x = Math.abs(v)
  if (x >= 1e9) return `${(v / 1e9).toFixed(2).replace('.', ',')} mlrd`
  if (x >= 1e7) return `${(v / 1e6).toFixed(1).replace('.', ',')} mln`
  return money(Math.round(v))
}
const pct = (v: number) => `${(Math.round(v * 10) / 10).toString().replace('.', ',')}%`

// ---------- asosiy grafik: bir kunlik davrda soatlar, aks holda kunlar; punktir — o'tgan davr
const metric = ref<'revenue' | 'orders'>('revenue')
const oneDay = computed(() => range.value.start === range.value.end)
/** «Bugun» tanlansa kun hali tugamagan — kechagi kunning shu soatgacha bo'lgan qismi bilan solishtiriladi */
const isToday = computed(() => oneDay.value && range.value.end === iso(today))
const nowH = new Date().getHours()
const sameTime = computed(() => {
  if (!isToday.value || !d.value) return null
  const prev: any[] = (d.value.prev_hourly ?? []).filter((h: any) => h.hour <= nowH)
  const revenue = prev.reduce((t, h) => t + h.revenue, 0), orders = prev.reduce((t, h) => t + h.orders, 0)
  return { revenue, orders, avg_check: orders ? Math.round(revenue / orders) : 0 }
})
const rel = (cur: number, prev?: number | null) => (prev ? Math.round(1000 * (cur - prev) / prev) / 10 : null)
const revDelta = computed(() => sameTime.value ? rel(p.value?.revenue ?? 0, sameTime.value.revenue) : d.value?.delta.revenue ?? null)
const prevText = computed(() => sameTime.value ? `Kecha shu vaqtgacha: ${money(sameTime.value.revenue)} so'm` : `O'tgan davr (${prevLabel.value}): ${money(d.value?.prev.revenue ?? 0)} so'm`)
const chart = computed(() => {
  type R = { pts: { label: string; value: number }[]; cmp: number[] }
  const x = d.value; if (!x) return { pts: [], cmp: [] } as R
  const key = metric.value
  if (oneDay.value) {
    const cur: any[] = x.hourly ?? [], prev: any[] = x.prev_hourly ?? []
    const hrs = [...cur, ...prev].map(h => h.hour)
    if (!hrs.length) return { pts: [], cmp: [] } as R
    const lo = Math.min(...hrs), hi = isToday.value ? Math.max(lo, Math.min(Math.max(...hrs), nowH)) : Math.max(...hrs)   // bugun: kelmagan soatlar chizilmaydi
    const at = (arr: any[], h: number) => { const r = arr.find(z => z.hour === h); return r ? (key === 'revenue' ? r.revenue : r.orders) : 0 }
    const pts: R['pts'] = [], cmp: number[] = []
    for (let h = lo; h <= hi; h++) { pts.push({ label: `${String(h).padStart(2, '0')}:00`, value: at(cur, h) }); cmp.push(at(prev, h)) }
    return { pts, cmp } as R
  }
  const pts: R['pts'] = (x.daily ?? []).map((r: any) => ({ label: dm(String(r.date)), value: key === 'revenue' ? r.revenue : r.orders }))
  const cmp: number[] = (x.prev_daily ?? []).map((r: any) => (key === 'revenue' ? r.revenue : r.orders))
  return { pts, cmp } as R
})
const hasCompare = computed(() => chart.value.cmp.some(v => v > 0))
const chartH = ref(typeof innerWidth !== 'undefined' && innerWidth < 720 ? 200 : 260)

// ---------- KPI kartalari
type Tile = { key: string; label: string; icon: string; color: string; value: number; kind: 'money' | 'pct' | 'int'; prev?: number | null; delta?: number | null; lowerBetter?: boolean; note?: string; spark?: number[]; go: () => void }
const tiles = computed<Tile[]>(() => {
  const x = d.value, pp = p.value; if (!x || !pp) return []
  const pv = x.prev ?? {}, days: any[] = x.daily ?? [], hasPrev = (pv.revenue ?? 0) > 0
  const pDelta = (cur: number, prev: number | undefined) => (hasPrev && prev != null ? Math.round((cur - prev) * 10) / 10 : null)
  const st = sameTime.value   // bugun: kechagi shu vaqtgacha
  return [
    { key: 'orders', label: 'Buyurtmalar', icon: 'receipt', color: '--series-1', value: pp.orders, kind: 'int', prev: st ? st.orders : hasPrev ? pv.orders : null, delta: st ? rel(pp.orders, st.orders) : x.delta.orders, spark: days.map(r => r.orders), go: () => kpiGo('sales') },
    { key: 'avg', label: "O'rtacha chek", icon: 'star', color: '--series-2', value: pp.avg_check, kind: 'money', prev: st ? st.avg_check : hasPrev ? pv.avg_check : null, delta: st ? rel(pp.avg_check, st.avg_check) : x.delta.avg_check, spark: days.map(r => (r.orders ? r.revenue / r.orders : 0)), go: () => kpiGo('sales') },
    { key: 'fc', label: 'Food cost', icon: 'box', color: '--warn', value: pp.food_cost_percent, kind: 'pct', prev: hasPrev ? pv.food_cost_percent : null, delta: pDelta(pp.food_cost_percent, pv.food_cost_percent), lowerBetter: true, note: `maqsad ≤ ${TARGET.fc}%`, spark: days.map(r => (r.revenue ? 100 * r.cogs / r.revenue : 0)), go: () => kpiGo('menu') },
    { key: 'labor', label: 'Mehnat', icon: 'users', color: '--series-4', value: pp.labor_percent, kind: 'pct', prev: hasPrev ? pv.labor_percent : null, delta: pDelta(pp.labor_percent, pv.labor_percent), lowerBetter: true, note: `maqsad ≤ ${TARGET.labor}%`, go: () => router.push('/hr?tab=payroll') },
    { key: 'net', label: 'Sof foyda', icon: 'chart', color: pp.net_profit >= 0 ? '--ok' : '--danger', value: pp.net_profit, kind: 'money', prev: hasPrev && !st ? pv.net_profit : null, delta: st ? null : x.delta.net_profit, note: `marja ${pct(pp.net_margin_percent)}`, go: () => kpiGo('pnl') },
  ]
})
watch(d, (x) => {
  if (!x?.pnl) return
  countTo('revenue', x.pnl.revenue)
  for (const t of tiles.value) countTo(t.key, Number(t.value) || 0)
})
function tval(t: Tile) {
  const v = shown.value[t.key] ?? 0
  return t.kind === 'pct' ? pct(v) : t.kind === 'money' ? big(v) : String(Math.round(v))
}
const good = (t: { delta?: number | null; lowerBetter?: boolean }) => t.delta == null ? null : (t.lowerBetter ? t.delta <= 0 : t.delta >= 0)
const dtext = (t: { delta?: number | null; kind?: string }) => t.delta == null ? '' : `${t.delta > 0 ? '+' : t.delta < 0 ? '−' : ''}${String(Math.abs(t.delta)).replace('.', ',')}${t.kind === 'pct' ? ' p.p.' : '%'}`
const arrow = (v?: number | null) => (v == null ? '' : v > 0 ? '↑' : v < 0 ? '↓' : '→')
function spark(vals: number[] | undefined, w = 120, h = 34) {
  if (!vals || vals.length < 2 || !vals.some(v => v)) return null
  const max = Math.max(...vals), min = Math.min(...vals), r = max - min || 1
  const pts = vals.map((v, i) => [(i / (vals.length - 1)) * (w - 6) + 3, h - 4 - ((v - min) / r) * (h - 10)])
  const line = pts.map((q, i) => `${i ? 'L' : 'M'}${q[0].toFixed(1)},${q[1].toFixed(1)}`).join(' ')
  return { line, area: `${line} L${pts[pts.length - 1][0]},${h} L${pts[0][0]},${h} Z` }
}

// ---------- «Xulosalar» — faqat shu davr ma'lumotidan
const insights = computed(() => {
  const x = d.value, pp = p.value; if (!x || !pp || !pp.revenue) return []
  const out: { tone: string; icon: string; text: string; go?: () => void }[] = []
  if (revDelta.value != null) out.push({ tone: revDelta.value >= 0 ? 'ok' : 'bad', icon: revDelta.value >= 0 ? '↗' : '↘', text: `Savdo ${dtext({ delta: revDelta.value })} — ${sameTime.value ? 'kechagi shu vaqtga' : "o'tgan davrga"} nisbatan`, go: () => kpiGo('sales') })
  const fcOver = Math.round((pp.food_cost_percent - TARGET.fc) * 10) / 10
  out.push(fcOver > 0
    ? { tone: fcOver > 8 ? 'bad' : 'warn', icon: '!', text: `Food cost ${pct(pp.food_cost_percent)} — maqsaddan ${String(fcOver).replace('.', ',')} p.p. yuqori: menyu tahlilini ko'ring`, go: () => kpiGo('menu') }
    : { tone: 'ok', icon: '✓', text: `Food cost ${pct(pp.food_cost_percent)} — me'yorda (≤ ${TARGET.fc}%)`, go: () => kpiGo('menu') })
  if (pp.labor) out.push(pp.labor_percent > TARGET.labor
    ? { tone: pp.labor_percent > TARGET.labor + 5 ? 'bad' : 'warn', icon: '!', text: `Mehnat ${pct(pp.labor_percent)} — me'yor ≤ ${TARGET.labor}%`, go: () => router.push('/hr?tab=payroll') }
    : { tone: 'ok', icon: '✓', text: `Mehnat ${pct(pp.labor_percent)} — me'yorda`, go: () => router.push('/hr?tab=payroll') })
  if (pp.break_even_revenue) {
    const gap = pp.revenue - pp.break_even_revenue
    out.push(gap >= 0
      ? { tone: 'ok', icon: '↗', text: `Zararsizlik nuqtasidan ${big(gap)} so'm yuqori`, go: () => kpiGo('pnl') }
      : { tone: 'bad', icon: '↘', text: `Zararsizlik uchun yana ${big(-gap)} so'm savdo kerak`, go: () => kpiGo('pnl') })
  }
  const days: any[] = x.daily ?? []
  if (days.length > 1) { const b = days.reduce((m, r) => (r.revenue > m.revenue ? r : m), days[0]); if (b.revenue) out.push({ tone: 'info', icon: '★', text: `Eng yaxshi kun: ${dm(String(b.date))} — ${big(b.revenue)} so'm`, go: () => kpiGo('sales') }) }
  const hrs: any[] = x.hourly ?? []
  if (hrs.length) { const b = hrs.reduce((m, r) => (r.revenue > m.revenue ? r : m), hrs[0]); out.push({ tone: 'info', icon: '⏱', text: `Eng qizg'in soat: ${String(b.hour).padStart(2, '0')}:00 — smenani shunga moslang`, go: () => kpiGo('sales') }) }
  const top = (x.top_products ?? [])[0]
  if (top) out.push({ tone: 'info', icon: '◆', text: `Eng ko'p daromad: ${top.name} (${top.share}%)`, go: () => kpiGo('menu') })
  return out.slice(0, 6)
})
const hourPts = computed(() => hourly.value.map((h: any) => ({ label: `${String(h.hour).padStart(2, '0')}:00`, value: h.revenue })))
</script>

<template>
  <div class="rep" :class="{ busy: loading }">
    <!-- SARLAVHA -->
    <header class="hd">
      <div class="hi">
        <span class="eyebrow"><i class="live" :class="{ on: isToday }"></i>Hisobot · {{ rangeLabel }} · {{ branchName }}</span>
        <h1>Moliya va <span class="grad">hisobot</span></h1>
        <p>{{ p ? `${p.period.days} kun` : '' }}<template v-if="prevLabel"> · solishtirish: {{ prevLabel }}</template></p>
      </div>
      <div ref="segEl" class="seg" role="tablist" aria-label="Davr">
        <span class="pill" :style="{ width: pill.w + 'px', transform: `translateX(${pill.x}px)` }" aria-hidden="true"></span>
        <button v-for="(pr, i) in PRESETS" :key="pr.l" type="button" role="tab" :aria-selected="activePreset === i" :class="{ on: activePreset === i }" @click="[range.start, range.end] = pr.f()">{{ pr.l }}</button>
      </div>
    </header>

    <div class="tools">
      <div class="dates">
        <label class="dt"><UiIcon name="calendar" :size="14" /><input v-model="range.start" type="date" aria-label="Boshlanish" /></label>
        <span class="mut">—</span>
        <label class="dt"><input v-model="range.end" type="date" aria-label="Tugash" /></label>
      </div>
      <UiSelect v-if="!scoped || branches.length > 1" v-model="range.branch_id" :options="[...(scoped ? [] : [{ value: '', label: 'Barcha filiallar' }]), ...branches.map((b: any) => ({ value: String(b.id), label: b.name }))]" />
      <div class="sp"></div>
      <UiButton size="s" variant="secondary" @click="exportXlsx()"><UiIcon name="upload" :size="14" /> Excel</UiButton>
    </div>

    <template v-if="p">
      <!-- ASOSIY: daromad grafigi + xulosalar -->
      <div class="grid g-main">
        <section class="card hero">
          <div class="hero-h">
            <div>
              <span class="lbl">Daromad · {{ rangeLabel }}</span>
              <div class="big"><b>{{ big(shown.revenue ?? 0) }}</b><small v-if="!big(shown.revenue ?? 0).includes('mln') && !big(shown.revenue ?? 0).includes('mlrd')">so'm</small>
                <span v-if="revDelta != null" class="dp" :class="revDelta >= 0 ? 'good' : 'bad'">{{ arrow(revDelta) }} {{ dtext({ delta: revDelta }) }}</span></div>
              <span class="sub">{{ prevText }}</span>
            </div>
            <div class="hero-c">
              <div class="mt">
                <button type="button" :class="{ on: metric === 'revenue' }" @click="metric = 'revenue'">Savdo</button>
                <button type="button" :class="{ on: metric === 'orders' }" @click="metric = 'orders'">Buyurtmalar</button>
              </div>
              <div class="legend"><span><i class="l1"></i>{{ isToday ? 'Bugun' : rangeLabel }}</span><span v-if="hasCompare"><i class="l2"></i>{{ isToday ? 'Kecha' : prevLabel }}</span></div>
            </div>
          </div>
          <AreaChart v-if="chart.pts.length && chart.pts.some(x => x.value > 0)" :key="range.start + range.end + metric" :points="chart.pts" :compare="hasCompare ? chart.cmp : undefined" :compare-label="prevLabel"
                     :money="metric === 'revenue'" :unit="metric === 'orders' ? 'ta' : ''" :height="chartH" color="var(--accent)" />
          <UiEmpty v-else title="Bu davrda savdo yo'q" text="Kassada sotuv bo'lgach grafik shu yerda chiqadi." />
        </section>

        <section class="card pulse">
          <header class="ch"><h3><span class="pdot"></span>Xulosalar</h3><small>{{ rangeLabel }}</small></header>
          <ul>
            <li v-for="(x, i) in insights" :key="i" :class="x.tone" :style="{ '--i': i }">
              <button type="button" class="pin" @click="x.go?.()"><span class="pi">{{ x.icon }}</span><span class="pt">{{ x.text }}</span><UiIcon name="chevron" :size="14" class="pc" /></button>
            </li>
          </ul>
          <p v-if="!insights.length" class="okmsg">Bu davrda savdo yo'q — xulosa chiqarish uchun ma'lumot kerak.</p>
          <div class="pcost"><span>Prime cost</span><b :class="{ bad: p.prime_cost_percent > 65, warn: p.prime_cost_percent > 60 }">{{ pct(p.prime_cost_percent) }}</b><small>tannarx + mehnat · me'yor ≤ 60%</small>
            <span class="bar"><i :style="{ width: Math.min(100, p.prime_cost_percent) + '%' }" :class="{ bad: p.prime_cost_percent > 65, warn: p.prime_cost_percent > 60 }"></i><em style="left: 60%"></em></span></div>
        </section>
      </div>

      <!-- KO'RSATKICHLAR -->
      <section class="tiles">
        <button v-for="(t, i) in tiles" :key="t.key" type="button" class="tile" :style="{ '--tc': `var(${t.color})`, '--i': i }" @click="t.go()">
          <div class="t-h"><span class="t-i"><UiIcon :name="t.icon" :size="16" /></span><span class="t-l">{{ t.label }}</span></div>
          <b class="t-v">{{ tval(t) }}<small v-if="t.kind === 'money' && !tval(t).includes('mln') && !tval(t).includes('mlrd')"> so'm</small></b>
          <svg v-if="spark(t.spark)" class="t-sp" viewBox="0 0 120 34" preserveAspectRatio="none" aria-hidden="true">
            <defs><linearGradient :id="`rg${t.key}`" x1="0" y1="0" x2="0" y2="1"><stop offset="0" :style="{ stopColor: `var(${t.color})`, stopOpacity: .24 }" /><stop offset="1" :style="{ stopColor: `var(${t.color})`, stopOpacity: 0 }" /></linearGradient></defs>
            <path :d="spark(t.spark)!.area" :fill="`url(#rg${t.key})`" />
            <path :d="spark(t.spark)!.line" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" class="t-ln" pathLength="1" />
          </svg>
          <div v-else class="t-sp t-ph"></div>
          <div class="t-r"><small class="t-n" :title="t.note">{{ t.note ?? (t.prev != null ? `${sameTime ? 'kecha shu vaqtda' : "o'tgan"}: ${t.kind === 'money' ? big(t.prev) : t.prev}` : "o'tgan davr yo'q") }}</small>
            <span v-if="t.delta != null" class="dp sm" :class="good(t) ? 'good' : 'bad'">{{ arrow(t.delta) }} {{ dtext(t) }}</span></div>
        </button>
      </section>
    </template>
    <div v-else class="sk" aria-busy="true"><i></i><i></i><i></i></div>

    <nav ref="tabsEl" class="tabs">
      <button :class="{ on: tab === 'pnl' }" @click="tab = 'pnl'">Foyda-zarar (P&L)</button>
      <button :class="{ on: tab === 'sales' }" @click="tab = 'sales'">Savdo</button>
      <button :class="{ on: tab === 'menu' }" @click="tab = 'menu'">Menyu tahlili</button>
      <button :class="{ on: tab === 'cash' }" @click="tab = 'cash'">Pul oqimi</button>
      <button :class="{ on: tab === 'balance' }" @click="tab = 'balance'">Balans va qarzlar</button>
      <button v-if="branches.length > 1" :class="{ on: tab === 'branches' }" @click="tab = 'branches'">Filiallar</button>
      <button :class="{ on: tab === 'expenses' }" @click="tab = 'expenses'">Chiqimlar</button>
      <button v-if="pay" :class="{ on: tab === 'payments' }" @click="tab = 'payments'">To'lov API (Payme/Click)</button>
    </nav>

    <!-- P&L -->
    <div v-if="tab === 'pnl' && p" class="two">
      <UiCard title="Foyda-zarar hisoboti" :subtitle="`${p.period.start} — ${p.period.end} · ${p.period.days} kun`">
        <table class="pl">
          <tbody>
            <tr class="h"><td>Daromad (savdo)</td><td>{{ money(p.revenue) }}</td><td>100%</td></tr>
            <tr><td class="in">Chegirmalar</td><td class="mut">−{{ money(p.discount) }}</td><td></td></tr>
            <tr><td>Tannarx (xomashyo, tex-karta bo'yicha)</td><td>−{{ money(p.cogs) }}</td><td>{{ p.food_cost_percent }}%</td></tr>
            <tr class="h"><td>Yalpi foyda</td><td>{{ money(p.gross_profit) }}</td><td>{{ p.gross_margin_percent }}%</td></tr>
            <tr><td>Mehnat (oyliklar, HR)</td><td>−{{ money(p.labor) }}</td><td>{{ p.labor_percent }}%</td></tr>
            <tr v-for="x in p.expenses" :key="x.code"><td class="in">{{ x.category }} <small v-if="x.is_fixed" class="mut">doimiy</small></td><td>−{{ money(x.amount) }}</td><td>{{ p.revenue ? Math.round(1000 * x.amount / p.revenue) / 10 : 0 }}%</td></tr>
            <tr><td>Chiqimlar jami</td><td>−{{ money(p.expenses_total) }}</td><td>{{ p.expenses_percent }}%</td></tr>
            <tr class="h net" :class="p.net_profit >= 0 ? 'good' : 'bad'"><td>Sof foyda</td><td>{{ money(p.net_profit) }}</td><td>{{ p.net_margin_percent }}%</td></tr>
          </tbody>
        </table>
        <p v-if="p.break_even_revenue" class="hint"><UiIcon name="alert" :size="14" /> Zararsizlik nuqtasi: davrda kamida <b>{{ money(p.break_even_revenue) }}</b> savdo kerak (doimiy + mehnat xarajatini yopish uchun). Kuniga o'rtacha savdo: <b>{{ money(p.revenue_per_day) }}</b>.</p>
      </UiCard>
      <div class="col">
        <UiCard title="To'lov usullari">
          <ul class="bars"><li v-for="m in methods" :key="m.method"><span class="nm">{{ METHOD_L[m.method] ?? m.method }}</span><span class="track"><span class="fill" :style="{ width: 100 * m.total / maxMethod + '%' }"></span></span><b>{{ short(m.total) }}</b><i>{{ m.orders }}</i></li></ul>
        </UiCard>
        <UiCard v-if="d.by_branch.length > 1" title="Filiallar">
          <div class="tw"><table class="mini"><thead><tr><th>Filial</th><th>Savdo</th><th>Chek</th><th>Food cost</th></tr></thead>
            <tbody><tr v-for="b in d.by_branch" :key="b.branch_id"><td>{{ b.name }}</td><td>{{ money(b.revenue) }}</td><td>{{ b.orders }}</td><td>{{ b.food_cost_percent }}%</td></tr></tbody></table></div>
        </UiCard>
        <UiCard v-if="rates?.ok" title="Valyuta kursi (MB)" subtitle="cbu.uz — import xomashyo uchun">
          <div class="rates"><span v-for="(r, c) in rates.rates" :key="c"><b>{{ c }}</b> {{ num(Number(r.rate)) }} <i :class="r.diff >= 0 ? 'ok' : 'danger'">{{ r.diff >= 0 ? '+' : '' }}{{ r.diff }}</i></span></div>
        </UiCard>
      </div>
    </div>

    <!-- SAVDO -->
    <div v-else-if="tab === 'sales' && d" class="two">
      <UiCard title="Soatlar bo'yicha" subtitle="Qaysi soatda odam ko'p — smena va tayyorgarlik uchun">
        <AreaChart v-if="hourPts.length > 1" :points="hourPts" bars :height="220" color="var(--chart-bar)" />
        <ul class="bars"><li v-for="h in hourly" :key="h.hour"><span class="nm">{{ String(h.hour).padStart(2, '0') }}:00</span><span class="track"><span class="fill" :style="{ width: 100 * h.revenue / maxHour + '%' }"></span></span><b>{{ short(h.revenue) }}</b><i>{{ h.orders }}</i></li></ul>
        <UiEmpty v-if="!hourly.length" title="Bu davrda savdo yo'q" />
      </UiCard>
      <div class="col">
        <UiCard title="Top taomlar" :padded="false">
          <div class="tw"><table class="mini"><thead><tr><th>Taom</th><th>Soni</th><th>Daromad</th><th>Marja</th><th>Ulush</th></tr></thead>
            <tbody><tr v-for="t in d.top_products" :key="t.product_id"><td>{{ t.name }}</td><td>{{ t.qty }}</td><td>{{ money(t.revenue) }}</td><td>{{ money(t.margin) }}</td><td>{{ t.share }}%</td></tr></tbody></table></div>
        </UiCard>
        <UiCard title="To'lov usullari">
          <ul class="bars"><li v-for="m in methods" :key="m.method"><span class="nm">{{ METHOD_L[m.method] ?? m.method }}</span><span class="track"><span class="fill" :style="{ width: 100 * m.total / maxMethod + '%' }"></span></span><b>{{ short(m.total) }}</b><i>{{ m.orders }}</i></li></ul>
        </UiCard>
      </div>
    </div>

    <!-- MENYU TAHLILI -->
    <UiCard v-else-if="tab === 'menu' && d" title="Menyu muhandisligi" subtitle="Mashhurlik × marja (Kasavana–Smith). Har taomga aniq harakat.">
      <div class="me-legend"><span v-for="(v, k) in ME" :key="k"><UiChip :tone="v.tone">{{ v.l }}</UiChip> {{ v.tip }}</span></div>
      <div class="tw"><table class="mini me"><thead><tr><th>Taom</th><th>Sinf</th><th>Sotildi</th><th>Bir dona marja</th><th>Daromad</th><th>Tavsiya</th></tr></thead>
        <tbody><tr v-for="t in d.menu_engineering" :key="t.product_id"><td><b>{{ t.name }}</b></td><td><UiChip :tone="ME[t.class].tone">{{ ME[t.class].l }}</UiChip></td><td>{{ t.qty }}</td><td>{{ money(t.unit_margin) }}</td><td>{{ money(t.revenue) }}</td><td class="mut">{{ ME[t.class].tip }}</td></tr></tbody></table></div>
      <UiEmpty v-if="!d.menu_engineering.length" title="Savdo yo'q" text="Kassa savdosi bo'lgach tahlil paydo bo'ladi." />
    </UiCard>

    <!-- PUL OQIMI / BALANS / FILIALLAR (v63) -->
    <CashFlowTab v-else-if="tab === 'cash'" :start="range.start" :end="range.end" :branch-id="range.branch_id" />
    <BalanceTab v-else-if="tab === 'balance'" :branch-id="range.branch_id" />
    <BranchesTab v-else-if="tab === 'branches'" :start="range.start" :end="range.end" />

    <!-- CHIQIMLAR -->
    <UiCard v-else-if="tab === 'expenses'" title="Chiqimlar" subtitle="Ijara, kommunal, marketing… — P&L'ga tushadi" :padded="false">
      <template #actions><UiButton size="s" variant="ghost" @click="addCat()"><UiIcon name="plus" :size="14" /> Kategoriya</UiButton><UiButton v-if="a.can('finance.edit')" size="s" variant="brand" @click="openExp()"><UiIcon name="plus" :size="14" /> Chiqim</UiButton></template>
      <div class="lst">
        <div v-for="x in expenses" :key="x.id" class="e-row"><span class="mut">{{ x.date }}</span><span><b>{{ x.category_name }}</b><small v-if="x.note"> · {{ x.note }}</small></span><span class="mut">{{ x.branch_name ?? '' }}</span><b>{{ money(x.amount) }}</b>
          <span class="acts"><UiButton size="s" variant="ghost" @click="openExp(x)"><UiIcon name="edit" :size="13" /></UiButton><UiButton size="s" variant="ghost" @click="delExp(x)"><UiIcon name="trash" :size="13" /></UiButton></span></div>
        <UiEmpty v-if="!expenses.length" title="Bu davrda chiqim yo'q" />
      </div>
    </UiCard>

    <!-- TO'LOV API -->
    <div v-else-if="tab === 'payments' && pay" class="two">
      <UiCard title="Payme (Merchant API)" subtitle="merchant.paycom.uz → kassa → ID va kalit. Test rejimida test.paycom.uz ishlatiladi">
        <UiInput v-model="pay.payme_merchant_id" label="Merchant ID" /><UiInput v-model="pay.payme_key" label="Kalit (key)" placeholder="••• (o'zgartirish uchun yangisini yozing)" />
        <label class="chk"><input v-model="pay.payme_test" type="checkbox" /> Test rejimi</label>
        <p class="hint">Payme kabinetida endpoint: <code>{{ pay.callback_payme }}</code></p>
      </UiCard>
      <UiCard title="Click (SHOP API)" subtitle="merchant.click.uz → xizmat → service_id, merchant_id, secret key">
        <UiInput v-model="pay.click_service_id" label="Service ID" /><UiInput v-model="pay.click_merchant_id" label="Merchant ID" /><UiInput v-model="pay.click_merchant_user_id" label="Merchant user ID" /><UiInput v-model="pay.click_secret_key" label="Secret key" placeholder="•••" />
        <p class="hint">Prepare URL: <code>{{ pay.callback_click_prepare }}</code><br />Complete URL: <code>{{ pay.callback_click_complete }}</code></p>
        <UiButton variant="brand" @click="savePay()">Saqlash</UiButton>
      </UiCard>
    </div>

    <UiDrawer :open="expDrawer" :title="exp?.id ? 'Chiqim' : 'Yangi chiqim'" width="420px" @close="expDrawer = false">
      <template v-if="exp">
        <label class="fl"><span>Sana</span><input v-model="exp.date" type="date" /></label>
        <UiSelect :model-value="String(exp.category_id)" label="Kategoriya" :options="cats.map((c: any) => ({ value: String(c.id), label: c.name }))" @update:model-value="v => exp.category_id = Number(v)" />
        <UiInput v-model="exp.amount" type="number" label="Summa" suffix="so'm" /><UiInput v-model="exp.note" label="Izoh" />
        <UiSelect :model-value="String(exp.branch_id ?? '')" label="Filial" :options="[{ value: '', label: 'Umumiy' }, ...branches.map((b: any) => ({ value: String(b.id), label: b.name }))]" @update:model-value="v => exp.branch_id = v ? Number(v) : null" />
      </template>
      <template #footer><UiButton variant="ghost" @click="expDrawer = false">Bekor</UiButton><UiButton variant="brand" @click="saveExp()">Saqlash</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.rep { display: flex; flex-direction: column; gap: 18px; transition: opacity .25s; } .rep.busy { opacity: .8; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); padding: 18px 20px; display: flex; flex-direction: column; gap: 14px; min-width: 0; box-shadow: var(--shadow-s);
  animation: up .7s cubic-bezier(.2,.8,.2,1) both; }
@keyframes up { from { opacity: 0; transform: translateY(12px); } }
.grid { display: grid; gap: 16px; align-items: stretch; } .g-main { grid-template-columns: minmax(0, 2.1fr) minmax(0, 1fr); }
.ch { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.ch h3 { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: -.01em; display: flex; align-items: center; gap: 8px; }
.ch small { font: 600 11px var(--font-mono); color: var(--muted); text-transform: uppercase; letter-spacing: .08em; }
.okmsg { margin: 0; color: var(--muted); font-weight: 600; font-size: var(--fs-s); }
.pdot { width: 8px; height: 8px; border-radius: 50%; background: var(--ok); flex-shrink: 0; animation: ping 2s infinite; }
@keyframes ping { 0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--ok) 60%, transparent); } 70%, 100% { box-shadow: 0 0 0 7px transparent; } }

/* sarlavha */
.hd { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.eyebrow { display: inline-flex; align-items: center; gap: 8px; font: 600 11px var(--font-mono); letter-spacing: .12em; text-transform: uppercase; color: var(--muted); }
.live { width: 7px; height: 7px; border-radius: 50%; background: var(--muted); } .live.on { background: var(--ok); animation: ping 2s infinite; }
.hi h1 { margin: 8px 0 6px; font: 600 clamp(24px, 2.4vw, 32px)/1.1 var(--font-brand); letter-spacing: -.03em; }
.grad { background: var(--grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
.hi p { margin: 0; color: var(--ink-2); font-size: var(--fs-b); }
.seg { position: relative; display: inline-flex; gap: 2px; padding: 4px; border-radius: 14px; background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); max-width: 100%; overflow-x: auto; scrollbar-width: none; }
.seg::-webkit-scrollbar { display: none; }
.seg .pill { position: absolute; top: 4px; bottom: 4px; left: 0; border-radius: 10px; background: var(--grad); box-shadow: 0 8px 18px -8px var(--accent); transition: transform .5s cubic-bezier(.2,.8,.2,1), width .5s cubic-bezier(.2,.8,.2,1); }
.seg button { position: relative; z-index: 1; border: 0; background: transparent; padding: 0 14px; min-height: 34px; border-radius: 10px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; white-space: nowrap; transition: color .3s; }
.seg button:hover { color: var(--ink); } .seg button.on { color: #fff; }
.tools { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: -6px; } .sp { flex: 1; }
.dates { display: flex; align-items: center; gap: 8px; }
.dt { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--line); border-radius: var(--radius); padding: 0 10px; min-height: var(--touch); background: var(--surface); color: var(--muted); }
.dt input { border: 0; background: transparent; color: var(--ink); font: inherit; font-size: var(--fs-s); min-height: calc(var(--touch) - 2px); outline: none; }
.dt:focus-within { border-color: var(--accent); }

/* asosiy grafik */
.hero { gap: 10px; }
.hero-h { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.lbl { font: 600 11px var(--font-mono); letter-spacing: .1em; text-transform: uppercase; color: var(--muted); }
.big { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; margin: 6px 0 2px; }
.big b { font: 600 clamp(28px, 3vw, 40px)/1 var(--font-brand); letter-spacing: -.035em; font-variant-numeric: tabular-nums; }
.big small { font-size: 15px; font-weight: 700; color: var(--muted); }
.sub { font-size: var(--fs-s); color: var(--muted); }
.dp { display: inline-flex; align-items: center; gap: 3px; padding: 3px 9px; border-radius: 99px; font-size: 12.5px; font-weight: 800; white-space: nowrap; align-self: center; }
.dp.good { color: var(--ok); background: color-mix(in srgb, var(--ok) 13%, transparent); } .dp.bad { color: var(--danger); background: color-mix(in srgb, var(--danger) 12%, transparent); }
.dp.sm { padding: 2px 7px; font-size: 11px; flex-shrink: 0; }
.hero-c { display: flex; flex-direction: column; align-items: flex-end; gap: 10px; }
.mt { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--surface-2); border: 1px solid var(--line-2); }
.mt button { border: 0; background: transparent; padding: 0 11px; min-height: 28px; border-radius: 8px; font: inherit; font-size: var(--fs-xs); font-weight: 700; color: var(--muted); cursor: pointer; transition: background-color .25s, color .25s; }
.mt button.on { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
.legend { display: flex; gap: 14px; font-size: var(--fs-xs); color: var(--muted); font-weight: 600; flex-wrap: wrap; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend i { width: 16px; height: 0; border-top: 2.5px solid var(--accent); border-radius: 2px; } .legend i.l2 { border-top: 2px dashed var(--muted); }

/* xulosalar */
.pulse { background: linear-gradient(160deg, color-mix(in srgb, var(--accent) 7%, var(--surface)), var(--surface) 55%); }
.pulse ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.pulse li { animation: up .55s calc(.15s + var(--i) * 70ms) cubic-bezier(.2,.8,.2,1) both; }
.pin { width: 100%; display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 11px; color: var(--ink); font: inherit; text-align: left; cursor: pointer; background: color-mix(in srgb, var(--surface-2) 70%, transparent); border: 1px solid var(--line-2); transition: border-color .2s, transform .2s; }
.pin:hover { border-color: color-mix(in srgb, var(--accent) 45%, var(--line)); transform: translateX(2px); }
.pi { width: 26px; height: 26px; border-radius: 8px; display: grid; place-items: center; flex-shrink: 0; font-size: 13px; font-weight: 800; }
.ok .pi { background: color-mix(in srgb, var(--ok) 15%, transparent); color: var(--ok); } .bad .pi { background: color-mix(in srgb, var(--danger) 13%, transparent); color: var(--danger); }
.warn .pi { background: color-mix(in srgb, var(--warn) 14%, transparent); color: var(--warn); } .info .pi { background: color-mix(in srgb, var(--accent) 13%, transparent); color: var(--accent); }
.pt { flex: 1; min-width: 0; font-size: 13px; font-weight: 600; line-height: 1.35; } .pc { color: var(--muted); transform: rotate(-90deg); flex-shrink: 0; }
.pcost { margin-top: auto; display: grid; grid-template-columns: auto 1fr; align-items: baseline; gap: 2px 10px; padding: 10px 12px; border-radius: 12px; border: 1px solid var(--line-2); background: var(--surface); }
.pcost > span:first-child { font-size: var(--fs-xs); font-weight: 700; color: var(--muted); grid-column: 1 / -1; }
.pcost b { font: 600 22px/1 var(--font-brand); letter-spacing: -.03em; } .pcost b.warn { color: var(--warn); } .pcost b.bad { color: var(--danger); }
.pcost small { font-size: 11px; color: var(--muted); }
.pcost .bar { grid-column: 1 / -1; position: relative; height: 6px; border-radius: 4px; background: var(--surface-3); margin-top: 8px; }
.pcost .bar i { position: absolute; inset: 0 auto 0 0; border-radius: 4px; background: var(--grad); transition: width .9s cubic-bezier(.2,.8,.2,1); } .pcost .bar i.warn { background: var(--warn); } .pcost .bar i.bad { background: var(--danger); }
.pcost .bar em { position: absolute; top: -3px; bottom: -3px; width: 2px; background: var(--ink-2); border-radius: 1px; opacity: .55; }

/* ko'rsatkichlar */
.tiles { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; }
.tile { position: relative; display: flex; flex-direction: column; gap: 4px; padding: 14px 14px 12px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); color: var(--ink); font: inherit; text-align: left; cursor: pointer; min-width: 0; overflow: hidden;
  box-shadow: var(--shadow-s); transition: transform .3s cubic-bezier(.2,.8,.2,1), border-color .3s, box-shadow .3s; animation: up .6s calc(.1s + var(--i) * 60ms) cubic-bezier(.2,.8,.2,1) both; }
.tile:hover { transform: translateY(-2px); border-color: color-mix(in srgb, var(--tc) 50%, var(--line)); box-shadow: var(--shadow); }
.t-h { display: flex; align-items: center; gap: 8px; min-width: 0; }
.t-i { width: 28px; height: 28px; border-radius: 9px; display: grid; place-items: center; color: var(--tc); background: color-mix(in srgb, var(--tc) 14%, transparent); flex-shrink: 0; }
.t-l { font-size: 12.5px; font-weight: 700; color: var(--ink-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.t-v { font: 600 22px/1.15 var(--font-brand); letter-spacing: -.03em; min-width: 0; margin-top: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
.t-v small { font: 700 12px var(--font); color: var(--muted); letter-spacing: 0; }
.t-sp { width: 100%; height: 34px; color: var(--tc); display: block; margin: 2px 0 0; }
.t-ph { border-bottom: 1px dashed var(--line); height: 20px; margin-bottom: 14px; }
.t-ln { stroke-dasharray: 1; stroke-dashoffset: 1; animation: draw 1.4s .3s cubic-bezier(.33,1,.68,1) forwards; }
@keyframes draw { to { stroke-dashoffset: 0; } }
.t-r { display: flex; align-items: center; justify-content: space-between; gap: 6px; min-width: 0; min-height: 21px; }
.t-n { font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sk { display: grid; grid-template-columns: 2fr 1fr; gap: 16px; } .sk i { height: 300px; border-radius: var(--radius-l); background: linear-gradient(90deg, var(--surface-2), var(--surface-3), var(--surface-2)); background-size: 300% 100%; animation: shim 1.4s linear infinite; }
.sk i:last-child { grid-column: 1 / -1; height: 110px; }
@keyframes shim { to { background-position: -300% 0; } }

/* tablar */
.tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; scroll-margin-top: calc(var(--topbar-h) + 12px); }
.tabs::-webkit-scrollbar { display: none; }
.tabs button { position: relative; border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; white-space: nowrap; transition: color .25s; }
.tabs button::after { content: ''; position: absolute; left: 10px; right: 10px; bottom: -1px; height: 2.5px; border-radius: 2px; background: var(--grad); transform: scaleX(0); transition: transform .35s cubic-bezier(.2,.8,.2,1); }
.tabs button:hover { color: var(--ink); } .tabs button.on { color: var(--ink); } .tabs button.on::after { transform: scaleX(1); }

.ok { color: var(--ok); } .danger { color: var(--danger); } .warn { color: var(--warn); } .muted, .mut { color: var(--muted); }
.two { display: grid; grid-template-columns: 1.4fr 1fr; gap: 14px; align-items: start; } .col { display: flex; flex-direction: column; gap: 14px; }
.tw { overflow-x: auto; }
table.pl { width: 100%; border-collapse: collapse; font-size: var(--fs-s); } table.pl td { padding: 8px 6px; border-bottom: 1px solid var(--line-2); } table.pl td:nth-child(2), table.pl td:nth-child(3) { text-align: right; white-space: nowrap; }
table.pl .h td { font-weight: 800; background: var(--surface-2); } table.pl .in { padding-left: 22px; } table.pl .net td { font-family: var(--font-brand); font-size: var(--fs-l); } table.pl .net.good td { color: var(--ok); } table.pl .net.bad td { color: var(--danger); }
.hint { display: block; font-size: var(--fs-xs); color: var(--muted); margin: 10px 0 0; line-height: 1.5; } .hint > svg { vertical-align: -2px; margin-right: 4px; } .hint code { background: var(--surface-3); padding: 1px 5px; border-radius: 4px; word-break: break-all; }
.bars { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 7px; }
.bars li { display: grid; grid-template-columns: 70px 1fr 64px 36px; align-items: center; gap: 8px; font-size: var(--fs-s); }
.bars .nm { color: var(--ink-2); } .track { height: 8px; background: var(--surface-3); border-radius: 4px; overflow: hidden; } .fill { display: block; height: 100%; background: var(--grad); border-radius: 4px; transition: width .8s cubic-bezier(.2,.8,.2,1); }
.bars b { text-align: right; } .bars i { font-style: normal; color: var(--muted); font-size: var(--fs-xs); text-align: right; }
table.mini { width: 100%; border-collapse: collapse; font-size: var(--fs-s); } table.mini th { text-align: left; font-size: var(--fs-xs); color: var(--muted); padding: 8px 10px; border-bottom: 1px solid var(--line); white-space: nowrap; } table.mini td { padding: 7px 10px; border-bottom: 1px solid var(--line-2); }
table.mini tbody tr { transition: background-color .2s; } table.mini tbody tr:hover { background: var(--surface-2); }
.me-legend { display: flex; flex-direction: column; gap: 4px; font-size: var(--fs-xs); color: var(--muted); margin-bottom: 10px; } .me-legend span { display: flex; gap: 8px; align-items: center; }
.rates { display: flex; gap: 12px; flex-wrap: wrap; font-size: var(--fs-s); } .rates i { font-style: normal; font-size: var(--fs-xs); }
.lst { display: flex; flex-direction: column; }
.e-row { display: grid; grid-template-columns: 90px 1.6fr 1fr auto 70px; gap: 10px; align-items: center; padding: 8px 14px; border-top: 1px solid var(--line-2); font-size: var(--fs-s); } .e-row small { color: var(--muted); } .acts { display: flex; gap: 2px; }
.chk { display: flex; align-items: center; gap: 8px; font-size: var(--fs-s); margin: 8px 0; }
.fl { display: flex; flex-direction: column; gap: 4px; font-size: var(--fs-s); } .fl span { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .fl input { border: 1px solid var(--line); border-radius: var(--radius); padding: 8px 10px; min-height: var(--touch); background: var(--surface); }
@media (max-width: 1400px) { .tiles { gap: 10px; } .t-v { font-size: 19px; } }
@media (max-width: 1240px) {
  .g-main { grid-template-columns: 1fr; } .pulse ul { display: grid; grid-template-columns: 1fr 1fr; }
  .tiles { grid-template-columns: repeat(6, minmax(0, 1fr)); } .tile { grid-column: span 2; } .tile:nth-child(n+4) { grid-column: span 3; }
  .two { grid-template-columns: 1fr; }
}
@media (max-width: 720px) {
  .rep { gap: 14px; }
  .hd { align-items: stretch; } .seg { width: 100%; } .seg button { flex: 1; padding: 0 8px; }
  .tools { margin-top: 0; } .tools > .sp { display: none; } .tools > :deep(*:not(.dates)) { flex: 1 1 auto; }
  .dates { flex: 1 1 100%; } .dt { flex: 1 1 0; min-width: 0; } .dt input { width: 100%; min-width: 0; }
  .t-r { flex-wrap: wrap; } .t-n { white-space: normal; }
  .card { padding: 14px; }
  .hero-c { align-items: flex-start; width: 100%; flex-direction: row; justify-content: space-between; flex-wrap: wrap; }
  .pulse ul { grid-template-columns: 1fr; }
  .tiles { grid-template-columns: 1fr 1fr; } .tile, .tile:nth-child(n+4) { grid-column: auto; } .tile:last-child:nth-child(odd) { grid-column: 1 / -1; } .t-v { font-size: 18px; }
  .sk { grid-template-columns: 1fr; }
}
@media (max-width: 600px) { .e-row { grid-template-columns: 1fr auto; } .e-row > :nth-child(3), .e-row > :nth-child(5) { display: none; } .bars li { grid-template-columns: 56px 1fr 56px 28px; } }
@media (prefers-reduced-motion: reduce) { .card, .tile, .pulse li, .t-ln { animation: none; } .t-ln { stroke-dashoffset: 0; } .pcost .bar i, .fill { transition: none; } }
</style>
