<script setup lang="ts">
/**
 * Ishlab chiqarish (v67) — yarim tayyor mahsulotlar (zagotovka): qiyma, xamir, to'g'ralgan sabzi, marinad…
 *  • Bugungi reja: sotuv tarixidan kerakli miqdor − bugun ishlatilgani − yangi qoldiq − tayyorlanayotgani = tayyorlash kerak.
 *    Partiya: Rejada → «Boshladim» → «Tayyor, X kg chiqdi» (xomashyo kamayadi, yarim tayyor ko'payadi).
 *  • Yarim tayyorlar: har birining tex-kartasi (bir partiyaga xomashyo va chiqim), saqlash muddati, chiqim normasi.
 *  • Chiqim nazorati: normadan kam chiqqan partiyalar, oshpazlar kesimida, hisobdan chiqarilgan qoldiq.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, money, t, toast } from '@restopos/ui'
import { useUi } from '@/stores/ui'
import { dmHm, hm } from '@/utils/dt'

type Tab = 'today' | 'semis' | 'control'
const TABS: { v: Tab; label: string }[] = [{ v: 'today', label: 'Bugungi reja' }, { v: 'semis', label: 'Yarim tayyorlar' }, { v: 'control', label: 'Chiqim nazorati' }]
const SUB: Record<string, string> = { kg: 'g', l: 'ml', dona: 'dona' }
const PERIODS = [{ v: 7, label: '7 kun' }, { v: 30, label: '30 kun' }, { v: 90, label: '90 kun' }]
const ST: Record<string, { l: string; tone: 'ok' | 'warn' | 'danger' | 'info' | 'neutral' | 'accent' }> = {
  planned: { l: 'Rejada', tone: 'neutral' }, cooking: { l: 'Tayyorlanmoqda', tone: 'info' }, done: { l: 'Tayyor', tone: 'ok' }, cancelled: { l: 'Bekor', tone: 'neutral' },
}
const route = useRoute(), router = useRouter(), ui = useUi()
const tab = ref<Tab>((TABS.some(x => x.v === route.query.tab) ? route.query.tab : 'today') as Tab)
const tomorrow = ref(route.query.day === 'tomorrow')
const D = ref<any>(null), S = ref<any>(null), R = ref<any>(null), days = ref(30)
const busy = ref(false)
const iso = (x: Date) => new Date(x.getTime() - x.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
const dayIso = () => iso(new Date(Date.now() + (tomorrow.value ? 86400000 : 0)))
/** 12,5 · 0,05 · 3 */
const n = (v: number | null | undefined) => v == null ? '—' : String(Math.round(v * 100) / 100).replace('.', ',')
const nm = (x: any) => t(x, ui.lang)
const dm = (s: string) => `${s.slice(8, 10)}.${s.slice(5, 7)}`
const err = (e: any) => toast(e?.detail ?? "Bajarib bo'lmadi", 'danger')

async function loadDay() { try { D.value = await api.get('/inventory/production/overview', { date: dayIso() }) } catch (e) { err(e) } }
async function loadSemis() { try { S.value = await api.get('/inventory/production/semis') } catch (e) { err(e) } }
async function loadReport() { try { R.value = await api.get('/inventory/production/report', { days: days.value }) } catch (e) { err(e) } }
function loadTab() { if (tab.value === 'today') loadDay(); else if (tab.value === 'semis') loadSemis(); else loadReport() }
onMounted(() => { loadTab(); if (tab.value !== 'today') loadDay() })
watch(tab, loadTab)
watch(tomorrow, loadDay)
watch(days, loadReport)
watch([tab, tomorrow], () => router.replace({ query: { ...(tab.value !== 'today' ? { tab: tab.value } : {}), ...(tab.value === 'today' && tomorrow.value ? { day: 'tomorrow' } : {}) } }))
watch(() => route.query.tab, (x) => { if (typeof x === 'string' && TABS.some(y => y.v === x)) tab.value = x as Tab; else if (!x) tab.value = 'today' })

// ---------------------------------------------------------------- bugungi reja
const rows = computed(() => D.value?.plan.rows ?? [])
const toMake = computed(() => rows.value.filter((r: any) => r.status !== 'ok' && r.to_make > 0 && r.has_card && !r.in_work))
const K = computed(() => {
  const r = rows.value
  return { make: r.filter((x: any) => x.to_make > 0).length, expired: r.filter((x: any) => x.expired > 0).length, ...(D.value?.kpis ?? {}) }
})
const batches = computed(() => {
  const b = D.value?.batches ?? [], o: Record<string, number> = { cooking: 0, planned: 1, done: 2 }
  return [...b].sort((x: any, y: any) => (o[x.status] - o[y.status]) || (x.status === 'done' ? (y.done_at ?? '').localeCompare(x.done_at ?? '') : x.id - y.id))
})
const pct = (r: any) => r.target ? Math.min(100, Math.round(100 * (r.used + r.have + r.in_work) / r.target)) : 100
const ago = (s: string) => Math.max(0, Math.round((Date.now() - new Date(s).getTime()) / 60000))
const late = (b: any) => b.status === 'cooking' && b.started_at && ago(b.started_at) > (b.prep_minutes || 30) * 1.5

async function applyAll() {
  busy.value = true
  try {
    const r = await api.post('/inventory/production/plan/apply', { date: dayIso(), items: toMake.value.map((x: any) => ({ semi_id: x.semi_id, qty: x.to_make })) })
    toast(`${r.created} ta partiya rejaga qo'shildi`); await loadDay()
  } catch (e) { err(e) } finally { busy.value = false }
}

// partiya qo'shish
const nb = ref<any>(null)
function openNew(r?: any) {
  const first = r ?? rows.value.find((x: any) => x.has_card)
  nb.value = { semi_id: first?.semi_id ?? null, qty: first ? (first.to_make || first.batch_size || 1) : 1, note: '' }
}
const nbRow = computed(() => rows.value.find((x: any) => x.semi_id === Number(nb.value?.semi_id)))
const semiOpts = computed(() => rows.value.filter((x: any) => x.has_card).map((x: any) => ({ value: x.semi_id, label: nm(x.name) })))
async function saveNew() {
  if (!(Number(nb.value.qty) > 0)) return toast('Miqdorni yozing', 'danger')
  busy.value = true
  try { await api.post('/inventory/production/batches', { semi_id: Number(nb.value.semi_id), qty: Number(nb.value.qty), date: dayIso(), note: nb.value.note }); nb.value = null; toast("Partiya rejaga qo'shildi"); await loadDay() } catch (e) { err(e) } finally { busy.value = false }
}

async function start(b: any) {
  busy.value = true
  try { await api.post(`/inventory/production/batches/${b.id}/start`, {}); await loadDay() } catch (e) { err(e) } finally { busy.value = false }
}
async function cancel(b: any) {
  if (!confirm(`#${b.number} ${nm(b.name)} — partiyani bekor qilasizmi?`)) return
  busy.value = true
  try { await api.post(`/inventory/production/batches/${b.id}/cancel`, { reason: '' }); await loadDay() } catch (e) { err(e) } finally { busy.value = false }
}

// tayyor
const dn = ref<any>(null)
function openDone(b: any) { dn.value = { b, qty: b.planned_qty, note: '' } }
const dnYield = computed(() => dn.value && dn.value.b.planned_qty ? Math.round(1000 * Number(dn.value.qty || 0) / dn.value.b.planned_qty) / 10 : null)
const dnLow = computed(() => dnYield.value != null && dnYield.value < dn.value.b.norm)
async function saveDone() {
  if (dnLow.value && dn.value.note.trim().length < 3) return toast('Chiqim normadan kam — sababini yozing', 'danger')
  busy.value = true
  try {
    const b = await api.post(`/inventory/production/batches/${dn.value.b.id}/done`, { produced_qty: Number(dn.value.qty), note: dn.value.note })
    dn.value = null; toast(`Tayyor: ${n(b.produced_qty)} ${b.unit} · chiqim ${n(b.yield)}%`); await loadDay()
  } catch (e) { err(e) } finally { busy.value = false }
}

// hisobdan chiqarish
const REASONS = ["Muddati o'tdi", 'Buzildi (hidi, rangi)', 'Yerga tushdi / ifloslandi']
const wo = ref<any>(null)
function openWo(r: any) { wo.value = { r, qty: r.expired || r.fresh, reason: REASONS[0], other: '' } }
async function saveWo() {
  busy.value = true
  try {
    await api.post('/inventory/production/writeoff', { semi_id: wo.value.r.semi_id, qty: Number(wo.value.qty), reason: wo.value.other.trim() || wo.value.reason })
    toast('Hisobdan chiqarildi'); wo.value = null; await loadDay()
  } catch (e) { err(e) } finally { busy.value = false }
}

// ---------------------------------------------------------------- yarim tayyorlar (tex-karta)
const ed = ref<any>(null), edOpen = ref(false)
const UNITS = [{ value: 'kg', label: 'kg' }, { value: 'l', label: 'litr' }, { value: 'dona', label: 'dona' }]
async function openEd(s?: any) {
  if (!S.value) await loadSemis()
  const c = s?.card
  ed.value = s
    ? { id: s.id, uz: s.name.uz ?? '', ru: s.name.ru ?? '', unit: s.unit, min_stock: s.min_stock, output_qty: c?.output_qty ?? 1, shelf_hours: c?.shelf_hours ?? 24,
        prep_minutes: c?.prep_minutes ?? 30, yield_norm: c?.yield_norm ?? 95, station: c?.station ?? '', note: c?.note ?? '', used_in: s.used_in,
        lines: (c?.lines ?? []).map((l: any) => ({ ingredient_id: l.ingredient_id, qty: l.qty })) }
    : { id: null, uz: '', ru: '', unit: 'kg', min_stock: 0, output_qty: 5, shelf_hours: 24, prep_minutes: 30, yield_norm: 95, station: '', note: '', used_in: [], lines: [{ ingredient_id: null, qty: 0 }] }
  edOpen.value = true
}
const ingOf = (id: number) => S.value?.ingredients.find((x: any) => x.id === Number(id))
const ingOpts = computed(() => (S.value?.ingredients ?? []).filter((x: any) => x.id !== ed.value?.id).map((x: any) => ({ value: x.id, label: `${nm(x.name)}${x.is_semi ? ' · yarim tayyor' : ''} (${SUB[x.unit]})` })))
const lineCost = (l: any) => { const i = ingOf(l.ingredient_id); if (!i) return 0; return (i.unit === 'dona' ? Number(l.qty) : Number(l.qty) / 1000) * i.price }
const edBatch = computed(() => Math.round((ed.value?.lines ?? []).reduce((s: number, l: any) => s + lineCost(l), 0)))
const edUnitCost = computed(() => Number(ed.value?.output_qty) > 0 ? Math.round(edBatch.value / Number(ed.value.output_qty)) : 0)
const edRaw = computed(() => (ed.value?.lines ?? []).reduce((s: number, l: any) => { const i = ingOf(l.ingredient_id); return s + (i && i.unit !== 'dona' ? Number(l.qty) / 1000 : 0) }, 0))
async function saveEd() {
  const v = ed.value
  const lines = v.lines.filter((l: any) => l.ingredient_id && Number(l.qty) > 0).map((l: any) => ({ ingredient_id: Number(l.ingredient_id), qty: Number(l.qty) }))
  if (!v.uz.trim()) return toast('Nomini yozing', 'danger')
  if (!lines.length) return toast("Tex-kartaga kamida bitta xomashyo qo'shing", 'danger')
  busy.value = true
  try {
    const body = { name: { uz: v.uz.trim(), ru: v.ru.trim() || v.uz.trim(), en: v.uz.trim() }, unit: v.unit, min_stock: Number(v.min_stock) || 0, output_qty: Number(v.output_qty) || 1,
      shelf_hours: Number(v.shelf_hours) || 24, prep_minutes: Number(v.prep_minutes) || 30, yield_norm: Number(v.yield_norm) || 95, station: v.station, note: v.note, lines }
    const r = v.id ? await api.put(`/inventory/production/semis/${v.id}`, body) : await api.post('/inventory/production/semis', body)
    toast(`Saqlandi · 1 ${r.unit} tannarxi ${money(Math.round(r.card.cost))}`); edOpen.value = false; await loadSemis(); loadDay()
  } catch (e) { err(e) } finally { busy.value = false }
}
async function removeEd() {
  if (!confirm(`«${ed.value.uz}» o'chirilsinmi?`)) return
  busy.value = true
  try { await api.del(`/inventory/production/semis/${ed.value.id}`); edOpen.value = false; toast("O'chirildi"); await loadSemis(); loadDay() } catch (e) { err(e) } finally { busy.value = false }
}
const stations = computed(() => [...new Set((S.value?.semis ?? []).map((s: any) => s.card?.station).filter(Boolean))] as string[])

// ---------------------------------------------------------------- chiqim nazorati
const maxSemiCost = computed(() => Math.max(1, ...(R.value?.by_semi ?? []).map((r: any) => r.cost)))
</script>

<template>
  <div class="pr">
    <header class="hd">
      <div class="ht"><h1>Ishlab chiqarish</h1>
        <p>Yarim tayyor mahsulotlar (zagotovka): bugun qancha tayyorlash kerak, kim tayyorladi, qancha chiqdi. Xomashyo tex-karta bo'yicha omborda o'zi kamayadi.</p></div>
      <div class="hb">
        <RouterLink to="/inventory?tab=recipes" class="lk"><UiIcon name="book" :size="15" /> Taom tex-kartalari</RouterLink>
        <button v-if="tab === 'today' && D?.can_produce" type="button" class="lk" @click="openNew()"><UiIcon name="plus" :size="15" /> Partiya</button>
        <button v-if="tab === 'semis' && S?.can_edit" type="button" class="lk pri" @click="openEd()"><UiIcon name="plus" :size="15" /> Yarim tayyor</button>
      </div>
    </header>

    <nav class="tabs" role="tablist">
      <button v-for="x in TABS" :key="x.v" type="button" role="tab" :aria-selected="tab === x.v" :class="{ on: tab === x.v }" @click="tab = x.v">{{ x.label }}
        <i v-if="x.v === 'today' && K.expired">{{ K.expired }}</i></button>
    </nav>

    <!-- ============ BUGUNGI REJA ============ -->
    <template v-if="tab === 'today'">
      <template v-if="D">
        <section class="kpi">
          <div class="k hero"><span class="kl">Tayyorlash kerak</span><b>{{ K.make }}<small> ta</small></b><small>{{ tomorrow ? 'ertaga' : 'bugun' }} · {{ K.semis }} ta yarim tayyordan</small></div>
          <div class="k"><span class="kl">Tayyorlanmoqda</span><b>{{ K.cooking }}</b><small>rejada yana {{ K.planned }} ta partiya</small></div>
          <div class="k"><span class="kl">Tayyor partiya</span><b>{{ K.done }}</b><small>{{ K.avg_yield != null ? `o'rtacha chiqim ${n(K.avg_yield)}%` : 'hali yo\'q' }}</small></div>
          <div class="k" :class="{ bad: K.expired }"><span class="kl">Muddati o'tgan</span><b>{{ K.expired }}</b><small>{{ K.expired ? 'hisobdan chiqaring' : 'hammasi yangi' }}</small></div>
        </section>

        <div class="bar">
          <div class="per" role="group" aria-label="Kun"><button type="button" :class="{ on: !tomorrow }" @click="tomorrow = false">Bugun</button><button type="button" :class="{ on: tomorrow }" @click="tomorrow = true">Ertaga</button></div>
          <span class="mt">Hisob: oxirgi 4 hafta shu hafta kunidagi savdo<template v-if="D.plan.factor !== 1"> × bayram {{ n(D.plan.factor) }}</template> + {{ D.plan.safety_percent }}% zaxira</span>
          <UiButton v-if="D.can_produce && toMake.length" variant="brand" size="s" :loading="busy" @click="applyAll()"><UiIcon name="check" :size="14" /> Hammasini rejaga ({{ toMake.length }})</UiButton>
        </div>

        <UiEmpty v-if="!rows.length" title="Yarim tayyor mahsulot yo'q" text="«Yarim tayyorlar» bo'limida qiyma, xamir kabi zagotovkani va uning tex-kartasini qo'shing, keyin taom tex-kartasida ishlating." />
        <div v-else class="two">
          <section class="card">
            <h2 class="ch">Reja <small>{{ tomorrow ? 'ertangi kun uchun' : 'bugungi savdoga' }}</small></h2>
            <div v-for="r in rows" :key="r.semi_id" class="pl" :class="r.status">
              <span class="ic" :class="r.status === 'expired' ? 'danger' : r.status === 'make' ? 'info' : 'ok'" aria-hidden="true">{{ r.status === 'expired' ? '!' : r.status === 'make' ? '+' : '✓' }}</span>
              <span class="fm">
                <b>{{ nm(r.name) }}</b>
                <small>Kerak {{ n(r.target) }} {{ r.unit }}<template v-if="!tomorrow"> · ishlatildi {{ n(r.used) }}</template> · bor {{ n(r.have) }}<template v-if="r.in_work"> · tayyorlanmoqda {{ n(r.in_work) }}</template></small>
                <span class="track" :title="`${pct(r)}%`"><span class="fill" :style="{ width: pct(r) + '%' }"></span></span>
                <small class="ds">{{ r.dishes.join(', ') }}<template v-if="r.dishes_n > r.dishes.length"> va yana {{ r.dishes_n - r.dishes.length }}</template><template v-if="r.station"> · {{ r.station }}</template></small>
                <span v-if="r.expired > 0 && !tomorrow" class="ex">Muddati o'tgan: {{ n(r.expired) }} {{ r.unit }}
                  <button v-if="D.can_produce" type="button" @click="openWo(r)">Hisobdan chiqarish</button></span>
                <span v-else-if="r.expires_at && r.fresh > 0 && !tomorrow" class="mt sm">Yaroqli: {{ dmHm(r.expires_at) }} gacha</span>
              </span>
              <span class="mk">
                <template v-if="r.to_make > 0"><b>{{ n(r.to_make) }} {{ r.unit }}</b><small v-if="r.batches">≈ {{ n(r.batches) }} partiya</small>
                  <UiButton v-if="D.can_produce && r.has_card" size="s" variant="ghost" @click="openNew(r)"><UiIcon name="plus" :size="13" /> Partiya</UiButton>
                  <button v-else-if="!r.has_card" type="button" class="lnk" @click="tab = 'semis'">Tex-karta yo'q</button></template>
                <span v-else class="okt">✓ yetarli</span>
              </span>
            </div>
          </section>

          <section class="card">
            <h2 class="ch">Partiyalar <small>{{ tomorrow ? 'ertaga' : 'bugun' }}</small></h2>
            <UiEmpty v-if="!batches.length" title="Partiya yo'q" :text="D.can_produce ? 'Rejadagi «Partiya» tugmasi yoki «Hammasini rejaga» bilan qo\'shing.' : 'Oshpaz yoki smena menejeri partiya ochadi.'" />
            <div v-for="b in batches" :key="b.id" class="bt" :class="[b.status, { late: late(b) }]">
              <div class="bh"><b>#{{ b.number }} {{ nm(b.name) }}</b><UiChip :tone="ST[b.status].tone">{{ ST[b.status].l }}</UiChip></div>
              <small class="bs">{{ n(b.planned_qty) }} {{ b.unit }}<template v-if="b.station"> · {{ b.station }}</template><template v-if="b.cook"> · {{ b.cook }}</template>
                <template v-if="b.status === 'cooking' && b.started_at"> · {{ hm(b.started_at) }} da boshlandi, {{ ago(b.started_at) }} daq<template v-if="late(b)"> — odatda {{ b.prep_minutes }} daq</template></template>
                <template v-else-if="b.status === 'planned'"> · ~{{ b.prep_minutes }} daq</template></small>
              <small v-if="b.status !== 'done' && b.inputs.length" class="in">Xomashyo: {{ b.inputs.map((i: any) => `${nm(i.name)} ${n(i.qty)} ${i.unit}`).join(', ') }}</small>
              <div v-if="b.status === 'done'" class="dn">
                <span>Chiqdi <b>{{ n(b.produced_qty) }} {{ b.unit }}</b></span>
                <UiChip :tone="b.yield >= b.norm ? 'ok' : 'danger'">{{ n(b.yield) }}%</UiChip>
                <span class="mt">{{ money(b.cost) }}</span>
                <span v-if="b.expires_at" class="mt">{{ dmHm(b.expires_at) }} gacha</span>
                <small v-if="b.note" class="nt2">{{ b.note }}</small>
              </div>
              <div v-else-if="D.can_produce" class="ba">
                <UiButton v-if="b.status === 'planned'" size="s" variant="brand" :disabled="busy" @click="start(b)">Boshladim</UiButton>
                <UiButton v-if="b.status === 'cooking'" size="s" variant="brand" :disabled="busy" @click="openDone(b)"><UiIcon name="check" :size="13" /> Tayyor</UiButton>
                <UiButton v-if="b.status === 'planned'" size="s" variant="ghost" :disabled="busy" @click="openDone(b)">Darhol tayyor</UiButton>
                <UiButton size="s" variant="ghost" :disabled="busy" @click="cancel(b)">Bekor</UiButton>
              </div>
            </div>
          </section>
        </div>
      </template>
      <div v-else class="sk" aria-busy="true"><i></i><i></i><i></i></div>
    </template>

    <!-- ============ YARIM TAYYORLAR ============ -->
    <template v-else-if="tab === 'semis'">
      <template v-if="S">
        <UiEmpty v-if="!S.semis.length" title="Hali yarim tayyor yo'q" text="Masalan: qiyma — 2,5 kg go'sht, 0,6 kg dumba, 3 kg piyozdan 6 kg chiqadi. Tannarxi o'zi hisoblanadi, keyin uni manti va somsa tex-kartasida ishlatasiz." />
        <div v-else class="grid">
          <button v-for="s in S.semis" :key="s.id" type="button" class="sc" :class="{ off: !s.is_active }" @click="openEd(s)">
            <span class="st"><b>{{ nm(s.name) }}</b><UiChip v-if="s.card?.station" tone="neutral">{{ s.card.station }}</UiChip></span>
            <span class="cost"><b>{{ money(Math.round(s.card?.cost ?? s.price)) }}</b><small> / 1 {{ s.unit }}</small></span>
            <small v-if="s.card">Partiyadan {{ n(s.card.output_qty) }} {{ s.unit }} · {{ s.card.prep_minutes }} daq · {{ s.card.shelf_hours }} soat saqlanadi · norma {{ n(s.card.yield_norm) }}%</small>
            <small v-else class="bad">Tex-karta yo'q</small>
            <small v-if="s.card" class="in">{{ s.card.lines.map((l: any) => nm(l.name)).join(', ') }}</small>
            <span class="sq"><span>Qoldiq <b>{{ n(s.stock) }} {{ s.unit }}</b></span><span v-if="s.fresh.expired" class="bad">muddati o'tgan {{ n(s.fresh.expired) }}</span>
              <span class="mt">{{ s.used_in.length ? `${s.used_in.length} ta taomda` : 'taomda ishlatilmagan' }}</span></span>
          </button>
        </div>
        <p class="nt">Yarim tayyor taom tex-kartasida oddiy xomashyo kabi tanlanadi (Ombor → Tex-karta). Xomashyo narxi o'zgarsa — yarim tayyor va u bor taomlar tannarxi o'zi qayta hisoblanadi. Xarid rejasida yarim tayyor o'rniga uning xomashyosi chiqadi.</p>
      </template>
      <div v-else class="sk" aria-busy="true"><i></i><i></i></div>
    </template>

    <!-- ============ CHIQIM NAZORATI ============ -->
    <template v-else>
      <div class="per" role="group" aria-label="Davr"><button v-for="p in PERIODS" :key="p.v" type="button" :class="{ on: days === p.v }" @click="days = p.v">{{ p.label }}</button></div>
      <template v-if="R">
        <section class="kpi">
          <div class="k hero"><span class="kl">O'rtacha chiqim</span><b>{{ R.avg_yield != null ? n(R.avg_yield) : '—' }}<small> %</small></b><small>{{ R.batches }} partiya · {{ money(R.cost) }} xomashyo</small></div>
          <div class="k" :class="{ bad: R.low_n }"><span class="kl">Normadan kam</span><b>{{ R.low_n }}</b><small>partiya — sababi yozilgan</small></div>
          <div class="k"><span class="kl">Kam chiqim yo'qotishi</span><b>{{ money(R.loss) }}</b><small>rejadan kam chiqqani tannarxda</small></div>
          <div class="k"><span class="kl">Hisobdan chiqarilgan</span><b>{{ money(R.writeoff_value) }}</b><small>muddati o'tgan, buzilgan</small></div>
        </section>
        <UiEmpty v-if="!R.batches" title="Bu davrda partiya yo'q" text="Oshpaz partiyani «Tayyor» deganda chiqim shu yerga tushadi." />
        <div v-else class="two">
          <section class="card">
            <h2 class="ch">Normadan kam chiqqan partiyalar</h2>
            <UiEmpty v-if="!R.low.length" title="Hammasi normada" text="Bu davrda barcha partiyalar normadagidek chiqdi." />
            <div v-for="r in R.low" :key="r.id" class="lw">
              <span class="fm"><b>#{{ r.number }} {{ nm(r.semi) }}</b>
                <small>{{ dm(r.date) }} · {{ r.cook || '—' }} · reja {{ n(r.planned) }} → chiqdi {{ n(r.produced) }} {{ r.unit }}</small>
                <small v-if="r.note" class="nt2">«{{ r.note }}»</small></span>
              <span class="kv"><UiChip tone="danger">{{ n(r.yield) }}%</UiChip><small>norma {{ n(r.norm) }}% · −{{ money(r.loss) }}</small></span>
            </div>
          </section>
          <div class="col">
            <section class="card">
              <h2 class="ch">Yarim tayyorlar bo'yicha</h2>
              <div v-for="r in R.by_semi" :key="r.semi_id" class="kr">
                <span class="kn"><b>{{ nm(r.name) }}</b><small>{{ r.batches }} partiya · {{ n(r.produced) }} {{ r.unit }} chiqdi · chiqim {{ n(r.yield) }}%</small>
                  <span class="track"><span class="fill" :style="{ width: 100 * r.cost / maxSemiCost + '%' }"></span></span></span>
                <span class="kv"><b>{{ money(r.cost) }}</b><small v-if="r.loss">−{{ money(r.loss) }}</small></span>
              </div>
            </section>
            <section class="card">
              <h2 class="ch">Oshpazlar <small>chiqim % — pastdan</small></h2>
              <div v-for="r in R.by_cook" :key="r.cook" class="kr c">
                <span class="kn"><b>{{ r.cook }}</b><small>{{ r.batches }} partiya</small></span>
                <span class="kv"><b :class="{ bad: r.yield != null && r.yield < 95 }">{{ n(r.yield) }}%</b><small v-if="r.loss">−{{ money(r.loss) }}</small></span>
              </div>
            </section>
            <section v-if="R.writeoffs.length" class="card">
              <h2 class="ch">Hisobdan chiqarilgan</h2>
              <div v-for="(w, i) in R.writeoffs" :key="i" class="kr c">
                <span class="kn"><b>{{ nm(w.name) }} · {{ n(w.qty) }} {{ w.unit }}</b><small>{{ dmHm(w.at) }} · {{ w.note.replace('Hisobdan chiqarildi: ', '') }}</small></span>
                <span class="kv"><b class="bad">−{{ money(w.value) }}</b></span>
              </div>
            </section>
          </div>
        </div>
        <p class="nt">Chiqim = haqiqatda chiqqan / reja. Xomashyo rejadagi miqdorga qarab kamayadi, shuning uchun kam chiqqan qismi — yo'qotish (yarim tayyor tannarxida). Norma har yarim tayyorning tex-kartasida.</p>
      </template>
      <div v-else class="sk" aria-busy="true"><i></i><i></i></div>
    </template>

    <!-- partiya qo'shish -->
    <UiDrawer :open="!!nb" title="Yangi partiya" width="440px" @close="nb = null">
      <div v-if="nb" class="dw">
        <UiSelect v-model="nb.semi_id" :options="semiOpts" label="Yarim tayyor" />
        <UiInput v-model="nb.qty" type="number" label="Qancha tayyorlanadi" :suffix="nbRow?.unit" :hint="nbRow ? `Bir partiya ${n(nbRow.batch_size)} ${nbRow.unit} · rejada kerak ${n(nbRow.to_make)} ${nbRow.unit}` : ''" />
        <UiInput v-model="nb.note" label="Izoh (ixtiyoriy)" placeholder="Masalan: banket uchun qo'shimcha" />
        <p class="dn2">Xomashyo «Tayyor» deganda tex-karta bo'yicha shu miqdorga qarab ombordan kamayadi.</p>
      </div>
      <template #footer><UiButton variant="ghost" @click="nb = null">Bekor</UiButton><UiButton variant="brand" :loading="busy" @click="saveNew()">Rejaga qo'shish</UiButton></template>
    </UiDrawer>

    <!-- tayyor -->
    <UiDrawer :open="!!dn" :title="dn ? `#${dn.b.number} ${nm(dn.b.name)} — tayyor` : ''" width="440px" @close="dn = null">
      <div v-if="dn" class="dw">
        <p class="dn2">Rejada: <b>{{ n(dn.b.planned_qty) }} {{ dn.b.unit }}</b>. Tarozida tortib, haqiqatda qancha chiqqanini yozing.</p>
        <UiInput v-model="dn.qty" type="number" label="Chiqdi" :suffix="dn.b.unit" />
        <div class="yl" :class="{ low: dnLow }"><span>Chiqim</span><b>{{ dnYield != null ? n(dnYield) + '%' : '—' }}</b><small>norma {{ n(dn.b.norm) }}%</small></div>
        <label class="tl">{{ dnLow ? 'Nega kam chiqdi? (majburiy)' : 'Izoh (ixtiyoriy)' }}<textarea v-model="dn.note" rows="2" :placeholder="dnLow ? 'Masalan: go\'shtda suyak ko\'p chiqdi' : ''"></textarea></label>
        <p class="dn2">Ombordan ketadi: {{ dn.b.inputs.map((i: any) => `${nm(i.name)} ${n(i.qty)} ${i.unit}`).join(', ') }}</p>
      </div>
      <template #footer><UiButton variant="ghost" @click="dn = null">Bekor</UiButton><UiButton variant="brand" :loading="busy" @click="saveDone()"><UiIcon name="check" :size="14" /> Tayyor</UiButton></template>
    </UiDrawer>

    <!-- hisobdan chiqarish -->
    <UiDrawer :open="!!wo" :title="wo ? `${nm(wo.r.name)} — hisobdan chiqarish` : ''" width="440px" @close="wo = null">
      <div v-if="wo" class="dw">
        <UiInput v-model="wo.qty" type="number" label="Miqdor" :suffix="wo.r.unit" :hint="`Qoldiq ${n(wo.r.fresh + wo.r.expired)} ${wo.r.unit}, shundan muddati o'tgan ${n(wo.r.expired)}`" />
        <div class="lb">Sababi</div>
        <div class="per wr"><button v-for="x in REASONS" :key="x" type="button" :class="{ on: wo.reason === x && !wo.other }" @click="wo.reason = x; wo.other = ''">{{ x }}</button></div>
        <UiInput v-model="wo.other" label="Boshqa sabab" placeholder="Ixtiyoriy" />
        <p class="dn2">Chiqindi sifatida yoziladi va «Yo'qotishlar nazorati»da ko'rinadi.</p>
      </div>
      <template #footer><UiButton variant="ghost" @click="wo = null">Bekor</UiButton><UiButton variant="danger" :loading="busy" @click="saveWo()">Hisobdan chiqarish</UiButton></template>
    </UiDrawer>

    <!-- yarim tayyor va tex-karta -->
    <UiDrawer :open="edOpen" :title="ed?.id ? ed.uz : 'Yangi yarim tayyor'" width="640px" @close="edOpen = false">
      <div v-if="ed" class="dw">
        <div class="g2"><UiInput v-model="ed.uz" label="Nomi" placeholder="Masalan: Qiyma (manti uchun)" :disabled="!S?.can_edit" /><UiInput v-model="ed.ru" label="Ruscha nomi" placeholder="Фарш" :disabled="!S?.can_edit" /></div>
        <div class="lb">Tex-karta: bir partiyaga <small>g / ml / dona</small></div>
        <div class="ln" v-for="(l, i) in ed.lines" :key="i">
          <UiSelect v-model="l.ingredient_id" :options="ingOpts" :disabled="!S?.can_edit" />
          <UiInput v-model="l.qty" type="number" :suffix="SUB[ingOf(l.ingredient_id)?.unit ?? 'kg']" :disabled="!S?.can_edit" />
          <span class="lc">{{ money(Math.round(lineCost(l))) }}</span>
          <button v-if="S?.can_edit" type="button" class="x" aria-label="Olib tashlash" @click="ed.lines.splice(i, 1)"><UiIcon name="x" :size="13" /></button>
        </div>
        <UiButton v-if="S?.can_edit" variant="ghost" size="s" @click="ed.lines.push({ ingredient_id: null, qty: 0 })"><UiIcon name="plus" :size="13" /> Xomashyo qo'shish</UiButton>
        <div class="g3">
          <UiSelect v-model="ed.unit" :options="UNITS" label="Birligi" :disabled="!S?.can_edit" />
          <UiInput v-model="ed.output_qty" type="number" label="Partiyadan chiqadi" :suffix="ed.unit" :hint="edRaw ? `xomashyo jami ${n(edRaw)} kg/l` : ''" :disabled="!S?.can_edit" />
          <UiInput v-model="ed.yield_norm" type="number" label="Chiqim normasi" suffix="%" hint="kam chiqsa — sababi so'raladi" :disabled="!S?.can_edit" />
        </div>
        <div class="cr"><div><span>Partiya tannarxi</span><b>{{ money(edBatch) }}</b></div><div><span>1 {{ ed.unit }} tannarxi</span><b class="acc">{{ money(edUnitCost) }}</b></div></div>
        <div class="g3">
          <UiInput v-model="ed.shelf_hours" type="number" label="Saqlash muddati" suffix="soat" :disabled="!S?.can_edit" />
          <UiInput v-model="ed.prep_minutes" type="number" label="Tayyorlash vaqti" suffix="daq" :disabled="!S?.can_edit" />
          <UiInput v-model="ed.station" label="Sex" placeholder="Go'sht sexi…" list="pr-st" :disabled="!S?.can_edit" />
        </div>
        <datalist id="pr-st"><option v-for="x in stations" :key="x" :value="x" /></datalist>
        <label class="tl">Tayyorlash tartibi (oshpaz uchun)<textarea v-model="ed.note" rows="3" placeholder="1. Go'shtni maydalang… 2. Piyozni to'g'rang…" :disabled="!S?.can_edit"></textarea></label>
        <div v-if="ed.used_in?.length" class="ui"><span class="lb">Qaysi taomlarda</span><span>{{ ed.used_in.map((u: any) => `${nm(u.name)} (${n(u.qty)} ${u.unit})`).join(', ') }}</span></div>
        <p v-if="!S?.can_edit" class="dn2">Tex-kartani faqat rahbar yoki oshxona mudiri o'zgartiradi.</p>
      </div>
      <template #footer>
        <UiButton v-if="ed?.id && S?.can_edit" variant="ghost" :disabled="busy" @click="removeEd()"><UiIcon name="trash" :size="14" /></UiButton>
        <span class="sp"></span>
        <UiButton variant="ghost" @click="edOpen = false">Yopish</UiButton>
        <UiButton v-if="S?.can_edit" variant="brand" :loading="busy" @click="saveEd()">Saqlash</UiButton>
      </template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.pr { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.hb { display: flex; gap: 8px; flex-wrap: wrap; }
.lk { display: inline-flex; align-items: center; gap: 6px; min-height: 2.8em; padding: 0 14px; border-radius: 12px; background: var(--surface); border: 1px solid var(--line); color: var(--ink); font: inherit; font-weight: 700; font-size: var(--fs-s); text-decoration: none; cursor: pointer; }
.lk:hover { background: var(--surface-2); } .lk.pri { background: var(--grad); color: #fff; border-color: transparent; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--danger); color: #fff; border-radius: 99px; padding: 1px 7px; }
.per { display: inline-flex; gap: 4px; padding: 3px; border-radius: 12px; background: var(--surface-2); align-self: flex-start; flex-wrap: wrap; max-width: 100%; }
.per button { border: 0; background: transparent; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); padding: 6px 12px; border-radius: 9px; cursor: pointer; white-space: nowrap; }
.per button.on { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .k b small { font-size: var(--fs-s); font-weight: 700; }
.k > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero > small { color: rgba(255, 255, 255, .85); }
.k.bad b { color: var(--danger); }
.bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; } .bar .mt { flex: 1 1 16em; }
.mt { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; } .mt.sm { font-size: var(--fs-xs); }
.two { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); gap: 14px; align-items: start; } .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; display: flex; flex-direction: column; overflow: hidden; }
.card > :deep(.ui-empty) { margin: 0 12px 12px; }
.ch { margin: 0; padding: 14px 16px 8px; font-size: var(--fs-m); font-weight: 800; } .ch small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; margin-left: 6px; }
.pl { display: grid; grid-template-columns: 2.3em minmax(0, 1fr) auto; gap: 10px; align-items: start; padding: 12px 16px; border-top: 1px solid var(--line-2); }
.ch + .pl { border-top: 0; } .pl.expired { background: var(--danger-tint); }
.ic { width: 2.3em; height: 2.3em; border-radius: 50%; display: grid; place-items: center; font-weight: 800; background: var(--surface-3); color: var(--ink-2); }
.ic.danger { background: var(--danger); color: #fff; } .ic.info { background: var(--accent-tint); color: var(--accent); } .ic.ok { background: var(--ok-tint, var(--surface-3)); color: var(--ok); }
.fm { min-width: 0; display: flex; flex-direction: column; gap: 4px; } .fm b { font-weight: 700; overflow-wrap: anywhere; } .fm small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; overflow-wrap: anywhere; }
.fm small.ds { font-size: var(--fs-xs); }
.track { height: .45em; background: var(--surface-3); border-radius: 4px; overflow: hidden; } .fill { display: block; height: 100%; background: var(--grad); border-radius: 4px; transition: width .8s cubic-bezier(.2,.8,.2,1); }
.ex { font-size: var(--fs-s); font-weight: 700; color: var(--danger); } .ex button, .lnk { margin-left: 8px; border: 0; background: transparent; padding: 0; font: inherit; font-weight: 800; color: var(--accent); cursor: pointer; text-decoration: underline; }
.mk { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; text-align: right; min-width: 6.5em; } .mk b { font: 700 var(--fs-l)/1.1 var(--font-display); color: var(--accent); white-space: nowrap; } .mk small { font-size: var(--fs-xs); color: var(--muted); }
.okt { color: var(--ok); font-weight: 800; font-size: var(--fs-s); white-space: nowrap; }
.bt { display: flex; flex-direction: column; gap: 5px; padding: 12px 16px; border-top: 1px solid var(--line-2); } .ch + .bt { border-top: 0; }
.bt.cooking { background: var(--accent-tint); } .bt.late { box-shadow: inset 3px 0 0 var(--danger); }
.bh { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; } .bh b { overflow-wrap: anywhere; }
.bs, .in { font-size: var(--fs-s); color: var(--muted); line-height: 1.4; } .in { font-size: var(--fs-xs); }
.dn { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: var(--fs-s); } .nt2 { flex-basis: 100%; color: var(--ink-2); font-size: var(--fs-s); font-style: italic; }
.ba { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 2px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 19em), 1fr)); gap: 12px; }
.sc { display: flex; flex-direction: column; gap: 6px; padding: 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); text-align: left; font: inherit; color: var(--ink); cursor: pointer; min-width: 0; }
.sc:hover { border-color: var(--accent); } .sc.off { opacity: .6; }
.sc small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; } .sc small.in { font-size: var(--fs-xs); }
.st { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; } .st b { font-size: var(--fs-m); overflow-wrap: anywhere; }
.cost b { font: 700 var(--fs-xl)/1.1 var(--font-display); color: var(--accent); } .cost small { color: var(--muted); }
.sq { display: flex; gap: 10px; flex-wrap: wrap; font-size: var(--fs-s); padding-top: 6px; border-top: 1px solid var(--line-2); margin-top: 2px; }
.bad { color: var(--danger); }
.lw { display: flex; gap: 10px; align-items: center; padding: 11px 16px; border-top: 1px solid var(--line-2); flex-wrap: wrap; } .ch + .lw { border-top: 0; }
.lw .fm { flex: 1 1 14em; }
.kr { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 10px 16px; border-top: 1px solid var(--line-2); } .ch + .kr { border-top: 0; }
.kn { display: flex; flex-direction: column; gap: 3px; min-width: 0; } .kn b { font-weight: 700; overflow-wrap: anywhere; } .kn small { color: var(--muted); font-size: var(--fs-s); line-height: 1.3; }
.kv { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; min-width: 6em; } .kv b { font-weight: 800; white-space: nowrap; font-variant-numeric: tabular-nums; } .kv small { color: var(--muted); font-size: var(--fs-xs); white-space: nowrap; }
.nt { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 60em; }
.sk { display: grid; gap: 12px; } .sk i { display: block; height: 7em; border-radius: var(--radius-l); background: var(--surface-2); animation: pulse 1.4s ease-in-out infinite; } @keyframes pulse { 50% { opacity: .55; } }
.dw { display: flex; flex-direction: column; gap: 12px; }
.dn2 { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; }
.lb { font-size: var(--fs-s); font-weight: 800; color: var(--ink); margin-top: 4px; } .lb small { color: var(--muted); font-weight: 600; margin-left: 4px; }
.tl { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-s); font-weight: 700; color: var(--muted); }
.tl textarea { border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; padding: 10px 12px; resize: vertical; }
.yl { display: flex; align-items: baseline; gap: 10px; padding: 12px 14px; border-radius: var(--radius); background: var(--surface-2); } .yl b { font: 700 var(--fs-xl)/1 var(--font-display); color: var(--ok); }
.yl.low { background: var(--danger-tint); } .yl.low b { color: var(--danger); } .yl small { color: var(--muted); font-size: var(--fs-s); } .yl span { font-weight: 700; }
.g2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12em), 1fr)); gap: 10px; }
.g3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 9.5em), 1fr)); gap: 10px; }
.ln { display: grid; grid-template-columns: minmax(0, 1fr) 7.5em 6.5em 2em; gap: 8px; align-items: center; }
.lc { font-size: var(--fs-s); font-weight: 700; text-align: right; font-variant-numeric: tabular-nums; }
.x { width: 2em; height: 2em; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--muted); cursor: pointer; display: grid; place-items: center; }
.cr { display: flex; gap: 10px; flex-wrap: wrap; } .cr > div { flex: 1 1 10em; display: flex; flex-direction: column; gap: 2px; padding: 10px 14px; border-radius: var(--radius); background: var(--surface-2); }
.cr span { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .cr b { font: 700 var(--fs-l)/1.2 var(--font-display); } .acc { color: var(--accent); }
.ui { display: flex; flex-direction: column; gap: 4px; font-size: var(--fs-s); color: var(--ink-2); }
.sp { flex: 1; }
.per.wr { align-self: stretch; }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
@media (max-width: 640px) {
  .pl { grid-template-columns: 2.3em minmax(0, 1fr); padding: 12px; } .mk { grid-column: 2; align-items: flex-start; text-align: left; flex-direction: row; flex-wrap: wrap; gap: 8px; }
  .bt, .kr, .lw { padding-left: 12px; padding-right: 12px; } .hb { width: 100%; } .lk { flex: 1 1 auto; justify-content: center; }
  .ln { grid-template-columns: minmax(0, 1fr) 6.5em 2em; } .lc { display: none; }
}
</style>
