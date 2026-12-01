<script setup lang="ts">
/**
 * Investitsiya va aktivlar — filialga qancha pul kiritilgan, nima bor, kim javobgar.
 *   Umumiy     — investitsiya, aktivlar soni va balans qiymati, filial pasporti va bosqichlari, investitsiya tarkibi.
 *   Aktivlar   — reestr: inventar raqami, QR yorliq, holati, mas'ul; Excel import/eksport.
 *   Dalolatnomalar — direktorga topshirish, direktor almashganda qayta qabul, inventarizatsiya; elektron imzo; direktorlar tarixi.
 *   Ta'mir, Yo'qotishlar, Hisobot — eskirish (amortizatsiya), ta'mir xarajati, kamomad va kimning nomiga yozilgani.
 * Tamoyil: aktivlar kompaniyaniki; direktor faqat imzolangan dalolatnoma bo'yicha mas'ul.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiDropzone, UiEmpty, UiIcon, UiInput, UiSelect, money, toast } from '@restopos/ui'
import { useUi } from '@/stores/ui'
import { dmy } from '@/utils/dt'
import AssetForm from '@/components/assets/AssetForm.vue'
import AssetScan from '@/components/assets/AssetScan.vue'
import { CSTATUS, KIND, LSTATUS, STATUS, download, short, som, today } from '@/components/assets/as'

type Tab = 'overview' | 'list' | 'acts' | 'repairs' | 'losses' | 'report'
const TABS: { v: Tab; label: string }[] = [
  { v: 'overview', label: 'Umumiy' }, { v: 'list', label: 'Aktivlar' }, { v: 'acts', label: 'Dalolatnomalar' },
  { v: 'repairs', label: "Ta'mir" }, { v: 'losses', label: "Yo'qotishlar" }, { v: 'report', label: 'Hisobot' },
]
const route = useRoute(), router = useRouter(), ui = useUi()
const H = ref<any>(null)
const meta = ref<any>(null)
const tab = ref<Tab>((TABS.some(t => t.v === route.query.tab) ? route.query.tab : 'overview') as Tab)
const can = computed(() => H.value?.can ?? {})
const k = computed(() => H.value?.kpi ?? {})
const bq = () => (ui.branch ? { branch_id: ui.branch } : {})

async function load() { H.value = await api.get('/assets/home', bq()) }
async function loadMeta() { meta.value ??= await api.get('/assets/meta') }
onMounted(async () => { await Promise.all([load(), loadMeta()]); loadTab() })
watch(() => ui.branch, async () => { await load(); loadTab() })
watch(tab, (v) => { router.replace({ query: v === 'overview' ? {} : { tab: v } }); loadTab() })
function loadTab() {
  if (tab.value === 'list') loadList()
  else if (tab.value === 'acts') { loadActs(); loadReport() }
  else if (tab.value === 'repairs') loadRepairs()
  else if (tab.value === 'losses') loadLosses()
  else if (tab.value === 'report') loadReport()
}

// ---------- umumiy
const wear = computed(() => (k.value.cost ? Math.round((100 * (k.value.cost - k.value.book_value)) / k.value.cost) : 0))
const struct = computed(() => H.value?.structure ?? { total: 0, rows: [] })
const pct = (v: number, t: number) => (t ? Math.round((100 * v) / t) : 0)
const COLORS = ['#3B82F6', '#F97316', '#10B981', '#8B5CF6', '#EC4899', '#14B8A6', '#F59E0B', '#64748B', '#0EA5E9', '#EF4444', '#84CC16', '#A855F7']
const catMax = computed(() => Math.max(1, ...(H.value?.categories ?? []).map((c: any) => c.value)))
const branch = computed(() => H.value?.branch ?? null)

// ---------- aktivlar ro'yxati
const list = ref<any[] | null>(null)
const q = ref(''), fCat = ref<string | number>(''), fStatus = ref('active')
let qTimer: number | undefined
async function loadList() {
  list.value = await api.get('/assets/list', { ...bq(), ...(fCat.value ? { category_id: fCat.value } : {}), status: fStatus.value, q: q.value.trim() })
}
watch([fCat, fStatus], loadList)
watch(q, () => { window.clearTimeout(qTimer); qTimer = window.setTimeout(loadList, 300) })
const listSum = computed(() => (list.value ?? []).reduce((s, a) => ({ qty: s.qty + a.qty, cost: s.cost + a.total_cost, bv: s.bv + a.book_value }), { qty: 0, cost: 0, bv: 0 }))
const catOpts = computed(() => [{ value: '', label: 'Barcha toifalar' }, ...(meta.value?.categories ?? []).map((c: any) => ({ value: c.id, label: `${c.icon} ${c.name}` }))])
const statusOpts = [{ value: 'active', label: 'Faol aktivlar' }, { value: 'in_use', label: 'Ishlatilmoqda' }, { value: 'repair', label: "Ta'mirda" }, { value: 'stored', label: 'Omborda' },
  { value: 'lost', label: "Yo'qolgan" }, { value: 'written_off', label: 'Hisobdan chiqarilgan' }, { value: 'all', label: 'Hammasi' }]
const openAsset = (a: any) => router.push(`/assets/a/${encodeURIComponent(a.inv_no)}`)
const editing = ref(false)
function printLabels() {
  const ids = (list.value ?? []).map(a => a.id).join(',')
  window.open(router.resolve({ path: '/print/labels', query: ids && (q.value || fCat.value) ? { ids } : bq() }).href, '_blank')
}
async function exportXlsx() { try { await download(`/assets/export.xlsx${ui.branch ? '?branch_id=' + ui.branch : ''}`, `aktivlar-${today()}.xlsx`) } catch (e: any) { toast(e.message, 'danger') } }

// ---------- QR skaner
const scanning = ref(false)
async function onScan(inv: string) {
  scanning.value = false
  router.push(`/assets/a/${encodeURIComponent(inv)}`)
}

// ---------- Excel import
const imp = ref<any>(null)
function openImport() { imp.value = { branch_id: ui.branch || meta.value?.branches[0]?.id || '', result: null, busy: false } }
async function doImport(files: File[]) {
  const f = files[0]; if (!f) return
  imp.value.busy = true
  try { imp.value.result = await api.upload('/assets/import', f, { branch_id: imp.value.branch_id }); toast(`${imp.value.result.created} ta aktiv qo'shildi`); await load(); if (tab.value === 'list') loadList() }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { imp.value.busy = false }
}

// ---------- dalolatnomalar
const acts = ref<any[] | null>(null)
async function loadActs() { acts.value = await api.get('/assets/counts', bq()) }
const nc = ref<any>(null)
const ncBusy = ref(false)
const ncBranch = computed(() => (H.value?.branches ?? []).find((b: any) => String(b.id) === String(nc.value?.branch_id)))
const kindOk = (kind: string) => (kind === 'handover' ? !ncBranch.value?.director : !!ncBranch.value?.director)
function openNew() {
  const b = ui.branch || H.value?.branches[0]?.id || ''
  nc.value = { branch_id: b, kind: '', to_user_id: '', date: today(), note: '' }
  pickKind()
}
function pickKind() { nc.value.kind = ['inventory', 'handover', 'takeover'].find(kindOk) ?? 'handover' }
watch(() => nc.value?.branch_id, () => { if (nc.value) pickKind() })
const userOpts = computed(() => [{ value: '', label: '— tanlang —' }, ...(meta.value?.users ?? []).map((u: any) => ({ value: u.id, label: u.full_name }))])
async function createCount() {
  const x = nc.value
  ncBusy.value = true
  try {
    const r = await api.post('/assets/counts', { branch_id: Number(x.branch_id), kind: x.kind, to_user_id: x.to_user_id || null, date: x.date || null, note: x.note })
    toast(`Dalolatnoma №${r.number} ochildi — ${r.items} ta band sanaladi`); router.push(`/assets/count/${r.id}`)
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { ncBusy.value = false }
}

// ---------- ta'mir
const repairs = ref<any[] | null>(null)
async function loadRepairs() { repairs.value = await api.get('/assets/repairs', bq()) }
const rc = ref<any>(null)
async function closeRepair() {
  try { await api.post(`/assets/repairs/${rc.value.id}/close`, { cost: Number(rc.value.cost) || 0, note: rc.value.note }); toast("Ta'mir yopildi — aktiv yana ishlatilmoqda"); rc.value = null; await Promise.all([loadRepairs(), load()]) }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const repOpen = computed(() => (repairs.value ?? []).filter(r => r.status === 'open'))
const repDone = computed(() => (repairs.value ?? []).filter(r => r.status !== 'open'))

// ---------- yo'qotishlar
const losses = ref<any>(null)
async function loadLosses() { losses.value = await api.get('/assets/losses', bq()) }
const le = ref<any>(null)
async function saveLoss() {
  try { await api.patch(`/assets/losses/${le.value.id}`, { status: le.value.status, amount: Number(le.value.amount) || 0, note: le.value.note }); toast('Saqlandi'); le.value = null; await Promise.all([loadLosses(), load()]) }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}

// ---------- hisobot
const rep = ref<any>(null)
async function loadReport() { rep.value = await api.get('/assets/report', bq()) }

// ---------- investitsiya xarajatlari va filial pasporti
const ex = ref<any>(null)
async function openExpenses() { ex.value = { rows: await api.get('/assets/expenses', bq()), f: null } }
function newExpense() { ex.value.f = { branch_id: ui.branch || meta.value?.branches[0]?.id || '', kind: 'works', title: '', amount: '', date: today(), supplier: '', note: '' } }
async function saveExpense() {
  const f = ex.value.f
  try {
    const body = { ...f, branch_id: Number(f.branch_id), amount: Number(String(f.amount).replace(/\s/g, '')) || 0 }
    if (f.id) await api.put(`/assets/expenses/${f.id}`, body); else await api.post('/assets/expenses', body)
    toast('Saqlandi'); ex.value.f = null; ex.value.rows = await api.get('/assets/expenses', bq()); await load()
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function delExpense(e: any) {
  if (!confirm(`«${e.title}» xarajati o'chirilsinmi?`)) return
  try { await api.del(`/assets/expenses/${e.id}`); ex.value.rows = ex.value.rows.filter((x: any) => x.id !== e.id); await load() } catch (er: any) { toast(er.detail ?? 'Xato', 'danger') }
}
const exTotal = computed(() => (ex.value?.rows ?? []).reduce((s: number, e: any) => s + e.amount, 0))
const bi = ref<any>(null)
function editInfo() { const b = branch.value; bi.value = { status: b.status, opened_on: b.opened_on ?? '', area_m2: b.area_m2, seats: b.seats, note: b.note } }
async function saveInfo() {
  try { await api.put(`/assets/branches/${branch.value.id}/info`, { ...bi.value, opened_on: bi.value.opened_on || null, area_m2: Number(bi.value.area_m2) || 0, seats: Number(bi.value.seats) || 0 }); toast('Saqlandi'); bi.value = null; await load() }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const BSTATUS = [{ value: 'preparing', label: 'Tayyorlanmoqda (hali ochilmagan)' }, { value: 'active', label: 'Faol' }, { value: 'closed', label: 'Yopilgan' }]
async function savedAsset(a: any) { editing.value = false; await load(); router.push(`/assets/a/${encodeURIComponent(a.inv_no)}`) }
</script>

<template>
  <div v-if="H" class="as">
    <header class="hd">
      <div class="ht"><h1>Investitsiya va aktivlar</h1>
        <p>Filialga qancha pul kiritilgan, qanday jihozlar bor va ular uchun kim javobgar. Aktivlar kompaniyaniki — direktor imzolangan dalolatnoma bo'yicha mas'ul.</p></div>
      <div class="hb">
        <UiButton variant="secondary" @click="scanning = true"><UiIcon name="camera" :size="15" /> QR skaner</UiButton>
        <UiButton v-if="can.manage" variant="brand" @click="editing = true"><UiIcon name="plus" :size="15" /> Aktiv qo'shish</UiButton>
      </div>
    </header>

    <RouterLink v-for="c in H.my_sign" :key="'s' + c.id" :to="`/assets/count/${c.id}`" class="bn sign">
      <span class="bi">✍️</span><span class="bt"><b>Imzoyingiz kutilmoqda — Dalolatnoma №{{ c.number }}</b>
        <small>{{ KIND[c.kind]?.label }} · {{ c.branch.name }} · {{ c.items }} band<template v-if="c.missing_qty"> · kamomad {{ c.missing_qty }} dona</template></small></span>
      <span class="go">Ko'rib imzolash <UiIcon name="chevron" :size="14" style="transform: rotate(-90deg)" /></span>
    </RouterLink>
    <RouterLink v-for="c in H.open_counts.filter((x: any) => !H.my_sign.some((m: any) => m.id === x.id))" :key="'o' + c.id" :to="`/assets/count/${c.id}`" class="bn">
      <span class="bi">{{ KIND[c.kind]?.icon }}</span><span class="bt"><b>{{ KIND[c.kind]?.short }} №{{ c.number }} — {{ CSTATUS[c.status]?.label.toLowerCase() }}</b>
        <small>{{ c.branch.name }} · {{ dmy(c.date) }} · {{ c.counted }}/{{ c.items }} band sanaldi</small></span>
      <span class="go">Ochish <UiIcon name="chevron" :size="14" style="transform: rotate(-90deg)" /></span>
    </RouterLink>

    <nav class="tabs" role="tablist">
      <button v-for="t in TABS" :key="t.v" type="button" role="tab" :aria-selected="tab === t.v" :class="{ on: tab === t.v }" @click="tab = t.v">{{ t.label }}
        <i v-if="t.v === 'repairs' && k.repair">{{ k.repair }}</i><i v-if="t.v === 'acts' && H.open_counts.length">{{ H.open_counts.length }}</i></button>
    </nav>

    <!-- ============ UMUMIY ============ -->
    <template v-if="tab === 'overview'">
      <UiEmpty v-if="!k.records && !struct.total" title="Hali aktiv kiritilmagan"
        :text="can.manage ? 'Filial ochilishida sotib olingan jihozlarni kiriting: har biriga inventar raqami va QR yorliq beriladi. Ko\'p bo\'lsa — Excel shablon orqali bir yo\'la.' : 'Rahbar aktivlarni kiritgach, shu yerda ko\'rinadi.'">
        <template v-if="can.manage"><UiButton variant="brand" @click="editing = true"><UiIcon name="plus" :size="15" /> Aktiv qo'shish</UiButton>
          <UiButton variant="ghost" @click="openImport"><UiIcon name="upload" :size="15" /> Excel'dan yuklash</UiButton></template>
      </UiEmpty>
      <template v-else>
        <section class="kpi">
          <div class="k hero"><span class="kl">Investitsiya</span><b>{{ short(k.investment) }}</b><small>aktivlar va ochilish xarajatlari, so'm</small></div>
          <div class="k"><span class="kl">Aktivlar</span><b>{{ money(k.qty) }}<small> dona</small></b><small>{{ k.records }} xil nom</small></div>
          <div class="k"><span class="kl">Balans qiymati</span><b>{{ short(k.book_value) }}</b><small>boshlang'ich {{ short(k.cost) }} · {{ wear }}% eskirgan</small></div>
          <div class="k" :class="{ ok: k.in_use_pct >= 95 }"><span class="kl">Ishlatilmoqda</span><b>{{ k.in_use_pct }}<small>%</small></b><small>{{ money(k.in_use) }} dona ishda</small></div>
          <div class="k" :class="{ warn: k.repair }"><span class="kl">Ta'mirda</span><b>{{ k.repair }}</b><small>{{ k.repair ? 'dona — ochiq arizalar' : 'hammasi ishlayapti' }}</small></div>
          <div class="k" :class="{ bad: k.lost }"><span class="kl">Yo'qolgan</span><b>{{ k.lost }}</b><small>dona, dalolatnomalar bo'yicha</small></div>
        </section>

        <div class="g2">
          <!-- filial pasporti -->
          <section v-if="branch" class="card wide">
            <div class="ch"><h2>{{ branch.name }} <UiChip :tone="branch.status === 'active' ? 'ok' : branch.status === 'closed' ? 'neutral' : 'warn'">{{ branch.status_label }}</UiChip></h2><span style="flex: 1"></span>
              <UiButton v-if="can.manage" size="s" variant="ghost" @click="editInfo"><UiIcon name="edit" :size="14" /> Pasport</UiButton>
              <UiButton v-if="can.manage" size="s" variant="secondary" @click="tab = 'acts'; openNew()"><UiIcon name="plus" :size="14" /> Dalolatnoma</UiButton></div>
            <dl class="pp">
              <div><dt>Ochilgan</dt><dd>{{ dmy(branch.opened_on) }}</dd></div>
              <div><dt>Maydon</dt><dd>{{ branch.area_m2 ? branch.area_m2 + ' m²' : '—' }}</dd></div>
              <div><dt>O'rinlar</dt><dd>{{ branch.seats || '—' }}</dd></div>
              <div><dt>Mas'ul direktor</dt><dd>{{ branch.director ?? 'Topshirilmagan' }}<small v-if="branch.director_since">{{ dmy(branch.director_since) }} dan beri</small></dd></div>
            </dl>
            <ol class="tl">
              <li v-for="(s, i) in branch.steps" :key="i" :class="{ done: s.done, now: s.now }">
                <i>{{ s.done ? '✓' : i + 1 }}</i>
                <component :is="s.count_id ? RouterLink : 'span'" :to="s.count_id ? `/assets/count/${s.count_id}` : undefined" class="tt"><b>{{ s.title }}</b><small>{{ s.date ? dmy(s.date) : 'keyinroq' }}</small></component>
              </li>
            </ol>
          </section>
          <section v-else class="card wide">
            <h2>Filiallar <small>bosing — filial pasporti ochiladi</small></h2>
            <button v-for="b in H.branches" :key="b.id" type="button" class="br" @click="ui.setBranch(b.id)">
              <span class="bn2"><b>{{ b.name }}</b><small>{{ b.director ? `Direktor: ${b.director}` : 'Direktorga topshirilmagan' }}<template v-if="b.opened_on"> · ochilgan {{ dmy(b.opened_on) }}</template></small>
                <span class="fl"><i v-if="b.repairs" class="w">🔧 {{ b.repairs }} ta'mirda</i><i v-if="b.losses" class="d">⚠️ {{ short(b.losses) }} yo'qotish</i>
                  <i v-if="b.last_count" class="n">oxirgi sanash {{ dmy(b.last_count) }}</i></span></span>
              <span class="bv"><b>{{ short(b.investment) }}</b><small>{{ money(b.qty) }} dona · {{ short(b.book_value) }} balans</small></span>
            </button>
          </section>

          <!-- investitsiya tarkibi -->
          <section class="card">
            <div class="ch"><h2>Investitsiya tarkibi</h2><span style="flex: 1"></span>
              <UiButton size="s" variant="ghost" @click="openExpenses"><UiIcon name="receipt" :size="14" /> Ochilish xarajatlari</UiButton></div>
            <div class="stk" role="img" :aria-label="'Investitsiya: ' + struct.rows.map((r: any) => `${r.name} ${pct(r.amount, struct.total)}%`).join(', ')">
              <i v-for="(r, i) in struct.rows" :key="r.name" :style="{ width: pct(r.amount, struct.total) + '%', background: COLORS[i % COLORS.length] }"></i></div>
            <ul class="ivl">
              <template v-for="(r, i) in struct.rows" :key="r.name"><li v-if="i === 0 || r.kind !== struct.rows[i - 1].kind" class="gh">{{ r.kind === 'asset' ? 'Aktivlar (jihozlar)' : 'Ochilish xarajatlari' }}</li>
              <li><i :style="{ background: COLORS[i % COLORS.length] }"></i><span>{{ r.icon }} {{ r.name }}</span><b>{{ short(r.amount) }}</b><em>{{ pct(r.amount, struct.total) }}%</em></li></template>
            </ul>
            <p class="tot">Jami <b>{{ som(struct.total) }}</b><small>aktivlar {{ short(struct.assets) }} · xarajatlar {{ short(struct.expenses) }}</small></p>
          </section>

          <!-- toifalar -->
          <section class="card">
            <h2>Toifalar bo'yicha <small>balans qiymati</small></h2>
            <button v-for="c in H.categories" :key="c.id ?? 0" type="button" class="ct" @click="fCat = c.id ?? ''; tab = 'list'">
              <span class="ci">{{ c.icon }}</span><span class="cn"><b>{{ c.name }}</b><span class="cb"><i :style="{ width: (100 * c.value) / catMax + '%' }"></i></span></span>
              <span class="cv"><b>{{ short(c.value) }}</b><small>{{ money(c.qty) }} dona</small></span>
            </button>
          </section>
        </div>
      </template>
    </template>

    <!-- ============ AKTIVLAR ============ -->
    <template v-else-if="tab === 'list'">
      <div class="tb">
        <label class="sr"><UiIcon name="search" :size="16" /><input v-model="q" type="search" placeholder="Nomi, inventar yoki seriya raqami, joyi…" aria-label="Qidirish" /></label>
        <UiSelect v-model="fCat" :options="catOpts" />
        <UiSelect v-model="fStatus" :options="statusOpts" />
        <span class="sp"></span>
        <span class="tbb"><UiButton size="s" variant="ghost" @click="printLabels"><UiIcon name="list" :size="14" /> QR yorliqlar</UiButton>
        <UiButton size="s" variant="ghost" @click="exportXlsx"><UiIcon name="upload" :size="14" style="transform: rotate(180deg)" /> Excel</UiButton>
        <UiButton v-if="can.manage" size="s" variant="secondary" @click="openImport"><UiIcon name="upload" :size="14" /> Import</UiButton></span>
      </div>
      <p v-if="list === null" class="mut">Yuklanmoqda…</p>
      <UiEmpty v-else-if="!list.length" title="Aktiv topilmadi" text="Qidiruv yoki filtrni o'zgartiring." />
      <section v-else class="tbl" role="table" aria-label="Aktivlar reestri">
        <div class="tr th" role="row"><span>Inventar №</span><span>Nomi</span><span class="r">Soni</span><span class="r">Balans qiymati</span><span>Holati</span><span>Mas'ul</span></div>
        <button v-for="a in list" :key="a.id" type="button" class="tr" role="row" @click="openAsset(a)">
          <span class="inv">{{ a.inv_no }}</span>
          <span class="nm"><b>{{ a.category?.icon }} {{ a.name }}</b><small>{{ [a.branch?.name, a.location].filter(Boolean).join(' · ') }}</small></span>
          <span class="r q">{{ money(a.qty) }}</span>
          <span class="r v"><b>{{ money(a.book_value) }}</b><small>{{ money(a.total_cost) }} dan</small></span>
          <span><UiChip :tone="STATUS[a.status]?.tone">{{ STATUS[a.status]?.label }}</UiChip><UiChip v-if="a.condition === 'broken'" tone="danger">singan</UiChip></span>
          <span class="rs">{{ a.responsible ?? '—' }}</span>
        </button>
        <div class="tr tf" role="row"><span></span><span><b>Jami {{ list.length }} xil</b></span><span class="r q">{{ money(listSum.qty) }}</span>
          <span class="r v"><b>{{ money(listSum.bv) }}</b><small>{{ money(listSum.cost) }} dan</small></span><span></span><span></span></div>
      </section>
    </template>

    <!-- ============ DALOLATNOMALAR ============ -->
    <template v-else-if="tab === 'acts'">
      <div class="ab">
        <p>Dalolatnoma — aktivlarni sanab, natijani ikki tomon <b>elektron imzo</b> bilan tasdiqlash. Imzodan keyin u o'zgarmaydi; kamomad va shikast avtomatik «Yo'qotishlar»ga, javobgar nomi bilan yoziladi. Brend egasiga Telegram'da xabar boradi.</p>
        <UiButton v-if="can.manage" variant="brand" @click="openNew"><UiIcon name="plus" :size="15" /> Yangi dalolatnoma</UiButton>
      </div>
      <p v-if="acts === null" class="mut">Yuklanmoqda…</p>
      <UiEmpty v-else-if="!acts.length" title="Dalolatnoma yo'q" text="Filial ochilganda aktivlarni direktorga «Direktorga topshirish» dalolatnomasi bilan topshiring." />
      <section v-else class="card">
        <RouterLink v-for="c in acts" :key="c.id" :to="`/assets/count/${c.id}`" class="ac">
          <span class="ai">{{ KIND[c.kind]?.icon }}</span>
          <span class="an"><b>№{{ c.number }} · {{ KIND[c.kind]?.label }}</b><small>{{ c.branch.name }} · {{ dmy(c.date) }} · {{ c.from ?? '—' }} → {{ c.to ?? '—' }}</small></span>
          <span class="ar">
            <UiChip :tone="CSTATUS[c.status]?.tone">{{ CSTATUS[c.status]?.label }}</UiChip>
            <small v-if="c.status === 'counting'">{{ c.counted }}/{{ c.items }} band</small>
            <small v-else-if="c.missing_amount || c.broken_amount" class="d">kamomad va shikast {{ som(c.missing_amount + c.broken_amount) }}</small>
            <small v-else>{{ short(c.value) }} · kamomadsiz</small>
          </span>
        </RouterLink>
      </section>
      <section v-if="rep?.branches.some((b: any) => b.history.length)" class="card">
        <h2>Direktorlar tarixi <small>kim qachondan qachongacha mas'ul bo'lgan</small></h2>
        <template v-for="b in rep.branches" :key="b.id">
          <div v-if="b.history.length" class="hs"><b class="hb2">{{ b.name }}</b>
            <RouterLink v-for="h in b.history" :key="h.count_id" :to="`/assets/count/${h.count_id}`" class="hr">
              <span class="hn"><b>{{ h.director }}</b><small>{{ dmy(h.date) }} — {{ h.until ? dmy(h.until) : 'hozirgacha' }} · dalolatnoma №{{ h.number }}</small></span>
              <span v-if="h.missing || h.broken" class="hm">qabulda kamomad va shikast {{ som(h.missing + h.broken) }}<small v-if="h.from">{{ h.from }} nomiga yozilgan</small></span>
              <span v-else class="hk">qabul kamomadsiz</span>
            </RouterLink>
          </div>
        </template>
      </section>
    </template>

    <!-- ============ TA'MIR ============ -->
    <template v-else-if="tab === 'repairs'">
      <p class="lead">Buzilgan aktivni uning kartasidan (QR skaner yoki ro'yxat orqali) «Ta'mirga berish» bilan ro'yxatga qo'shasiz. Tuzatilgach — xarajatini yozib yopasiz.</p>
      <p v-if="repairs === null" class="mut">Yuklanmoqda…</p>
      <UiEmpty v-else-if="!repairs.length" title="Ta'mir arizasi yo'q" text="Hamma jihozlar ishlayapti." />
      <template v-else>
        <section v-if="repOpen.length" class="card">
          <h2>Hozir ta'mirda <small>{{ repOpen.length }}</small></h2>
          <div v-for="r in repOpen" :key="r.id" class="rp">
            <RouterLink :to="`/assets/a/${encodeURIComponent(r.inv_no)}`" class="rn"><b>{{ r.asset }} <em>{{ r.inv_no }}</em></b><small>{{ r.branch }} · {{ r.problem }}</small>
              <small>{{ dmy(r.opened_at) }} dan · <b :class="{ d: r.days > 3 }">{{ r.days }} kun</b><template v-if="r.vendor"> · {{ r.vendor }}</template></small></RouterLink>
            <UiButton v-if="can.count" size="s" variant="secondary" @click="rc = { ...r, cost: '', note: '' }"><UiIcon name="check" :size="14" /> Tuzatildi</UiButton>
          </div>
        </section>
        <section v-if="repDone.length" class="card">
          <h2>Tuzatilganlar <small>jami {{ som(repDone.reduce((s, r) => s + r.cost, 0)) }}</small></h2>
          <RouterLink v-for="r in repDone" :key="r.id" :to="`/assets/a/${encodeURIComponent(r.inv_no)}`" class="rp done">
            <span class="rn"><b>{{ r.asset }} <em>{{ r.inv_no }}</em></b><small>{{ r.branch }} · {{ r.problem }}<template v-if="r.note"> → {{ r.note }}</template></small></span>
            <span class="rc"><b>{{ r.cost ? money(r.cost) : 'bepul' }}</b><small>{{ dmy(r.closed_at) }} · {{ r.days }} kun</small></span>
          </RouterLink>
        </section>
      </template>
    </template>

    <!-- ============ YO'QOTISHLAR ============ -->
    <template v-else-if="tab === 'losses'">
      <p v-if="losses === null" class="mut">Yuklanmoqda…</p>
      <template v-else>
        <section class="kpi s3">
          <div class="k" :class="{ bad: losses.open }"><span class="kl">Hal qilinmagan</span><b>{{ short(losses.open) }}</b><small>so'm — undirish yoki hisobdan chiqarish kerak</small></div>
          <div class="k ok"><span class="kl">Qoplangan</span><b>{{ short(losses.compensated) }}</b><small>so'm — javobgar o'rnini qopladi</small></div>
          <div class="k"><span class="kl">Hisobdan chiqarilgan</span><b>{{ short(losses.written_off) }}</b><small>so'm — eskirgan yoki yaroqsiz</small></div>
        </section>
        <p class="lead">Kamomad <b>xarid narxida</b> (o'rnini qoplash uchun), shikast — <b>balans qiymatida</b> hisoblanadi. Summani rahbar keyin o'zgartirishi mumkin (masalan, ta'mir smetasi bo'yicha).</p>
        <UiEmpty v-if="!losses.rows.length" title="Yo'qotish yo'q" text="Dalolatnomalarda kamomad chiqmagan." />
        <section v-else class="card">
          <div v-for="x in losses.rows" :key="x.id" class="ls">
            <span class="ln"><b>{{ x.name }} <em>{{ x.inv_no }}</em></b>
              <small>{{ x.qty }} dona · {{ x.reason_label }} · {{ x.branch }} · {{ dmy(x.date) }}</small>
              <small>Javobgar: <b>{{ x.responsible ?? '—' }}</b><template v-if="x.count_number"> · <RouterLink :to="`/assets/count/${x.count_id}`">dalolatnoma №{{ x.count_number }}</RouterLink></template><template v-if="x.note"> · {{ x.note }}</template></small></span>
            <span class="lv"><b>{{ money(x.amount) }}</b><UiChip :tone="LSTATUS[x.status]?.tone">{{ x.status_label }}</UiChip></span>
            <UiButton v-if="can.manage" size="s" variant="ghost" aria-label="Tahrirlash" @click="le = { ...x }"><UiIcon name="edit" :size="14" /></UiButton>
          </div>
        </section>
      </template>
    </template>

    <!-- ============ HISOBOT ============ -->
    <template v-else-if="tab === 'report'">
      <p v-if="rep === null" class="mut">Yuklanmoqda…</p>
      <template v-else>
        <div class="ab"><p>Eskirish (amortizatsiya) — teng ulushda: har toifaning foydalanish muddati bo'yicha har oy bir xil qiymat kamayadi. Muddat tugagach balans qiymati 0, lekin aktiv ishlatilishda qolaveradi.</p>
          <UiButton variant="secondary" @click="exportXlsx"><UiIcon name="upload" :size="14" style="transform: rotate(180deg)" /> Reestr (Excel)</UiButton></div>
        <section class="card">
          <h2>Filiallar bo'yicha</h2>
          <div class="rt" role="table">
            <div class="rr th" role="row"><span>Filial</span><span>Investitsiya</span><span>Boshlang'ich</span><span>Eskirish</span><span>Balans</span><span>Ta'mir</span><span>Yo'qotish</span></div>
            <div v-for="b in [...rep.branches, { ...rep.total, id: 0, name: 'Jami' }]" :key="b.id" class="rr" :class="{ tf: !b.id }" role="row"><span>{{ b.name }}</span>
              <span data-l="Investitsiya">{{ short(b.investment) }}</span><span data-l="Boshlang'ich">{{ short(b.cost) }}</span><span data-l="Eskirish">{{ short(b.depreciation) }}</span>
              <span data-l="Balans"><b>{{ short(b.book_value) }}</b></span><span data-l="Ta'mir">{{ short(b.repairs) }}</span><span data-l="Yo'qotish" :class="{ d: b.losses_open }">{{ short(b.losses_total) }}</span></div>
          </div>
        </section>
        <section class="card">
          <h2>Toifalar bo'yicha eskirish</h2>
          <div class="rt c6" role="table">
            <div class="rr th" role="row"><span>Toifa</span><span>Muddat</span><span>Soni</span><span>Boshlang'ich</span><span>Balans</span><span>Oyiga</span></div>
            <div v-for="c in rep.categories" :key="c.id" class="rr" role="row"><span>{{ c.icon }} {{ c.name }}</span><span data-l="Muddat">{{ c.life_months }} oy</span><span data-l="Soni">{{ money(c.qty) }}</span>
              <span data-l="Boshlang'ich">{{ short(c.cost) }}</span><span data-l="Balans"><b>{{ short(c.book_value) }}</b> <small>{{ pct(c.book_value, c.cost) }}%</small></span><span data-l="Oyiga">{{ short(c.monthly) }}</span></div>
          </div>
        </section>
      </template>
    </template>

    <!-- AKTIV FORMASI va SKANER -->
    <AssetForm v-if="meta" :open="editing" :meta="meta" :branch-id="ui.branch" @close="editing = false" @saved="savedAsset" />
    <AssetScan :open="scanning" hint="Inventar raqami aktiv yorlig'ida QR kod ostida yozilgan." @close="scanning = false" @found="onScan" />

    <!-- YANGI DALOLATNOMA -->
    <UiDrawer :open="!!nc" title="Yangi dalolatnoma" width="560px" no-guard @close="nc = null">
      <template v-if="nc">
        <UiSelect v-model="nc.branch_id" label="Filial" :options="H.branches.map((b: any) => ({ value: b.id, label: b.name + (b.director ? ` — ${b.director}` : ' — direktorsiz') }))" />
        <div class="kd" role="radiogroup" aria-label="Dalolatnoma turi">
          <button v-for="(v, key) in KIND" :key="key" type="button" role="radio" :aria-checked="nc.kind === key" :class="{ on: nc.kind === key }" :disabled="!kindOk(key)" @click="nc.kind = key">
            <span class="ki">{{ v.icon }}</span><span><b>{{ v.label }}</b><small>{{ v.desc }}</small>
              <em v-if="!kindOk(key)">{{ key === 'handover' ? `Filialda direktor bor (${ncBranch?.director}) — «Qayta qabul»ni tanlang` : 'Filialda hali direktor yo\'q — avval «Direktorga topshirish»' }}</em></span>
          </button>
        </div>
        <p v-if="nc.kind === 'takeover'" class="hint">Topshiruvchi: <b>{{ ncBranch?.director }}</b> (hozirgi direktor). Quyida yangi direktorni tanlang.</p>
        <UiSelect v-if="nc.kind !== 'inventory'" v-model="nc.to_user_id" :label="nc.kind === 'takeover' ? 'Yangi direktor (qabul qiladi)' : 'Direktor (qabul qiladi)'" :options="userOpts" />
        <p v-else class="hint">Sanashda qatnashadi: joriy direktor <b>{{ ncBranch?.director }}</b> va siz.</p>
        <UiInput v-model="nc.date" type="date" label="Sana" />
        <UiInput v-model="nc.note" label="Izoh" placeholder="Masalan: yillik inventarizatsiya" />
        <p class="hint">Ro'yxatga filialning hozirgi barcha aktivlari tushadi. Sanash telefonda qulay: har band uchun «Joyida» yoki sonini yozasiz, QR skaner bilan tez topasiz.</p>
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="nc = null">Bekor</UiButton>
        <UiButton variant="brand" :loading="ncBusy" :disabled="!nc?.kind || (nc?.kind !== 'inventory' && !nc?.to_user_id)" @click="createCount">Ochish va sanashni boshlash</UiButton></template>
    </UiDrawer>

    <!-- TA'MIRNI YOPISH -->
    <UiDrawer :open="!!rc" title="Ta'mir yakunlandi" width="460px" no-guard @close="rc = null">
      <template v-if="rc">
        <p class="hint"><b>{{ rc.asset }}</b> ({{ rc.inv_no }}) — {{ rc.problem }}</p>
        <UiInput v-model="rc.cost" type="number" label="Ta'mir xarajati" suffix="so'm" placeholder="kafolat bo'yicha bo'lsa — 0" />
        <UiInput v-model="rc.note" label="Nima qilindi" placeholder="Masalan: kompressor rele almashtirildi" />
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="rc = null">Bekor</UiButton><UiButton variant="brand" @click="closeRepair">Yopish</UiButton></template>
    </UiDrawer>

    <!-- YO'QOTISH -->
    <UiDrawer :open="!!le" title="Yo'qotish" width="460px" no-guard @close="le = null">
      <template v-if="le">
        <p class="hint"><b>{{ le.name }}</b> · {{ le.qty }} dona · {{ le.reason_label }} · javobgar: {{ le.responsible ?? '—' }}</p>
        <UiSelect v-model="le.status" label="Holati" :options="[{ value: 'open', label: 'Ochiq — hal qilinmagan' }, { value: 'compensated', label: 'Qoplandi (javobgar to\'ladi yoki o\'rniga olib berdi)' }, { value: 'written_off', label: 'Hisobdan chiqarildi' }]" />
        <UiInput v-model="le.amount" type="number" label="Summa" suffix="so'm" />
        <UiInput v-model="le.note" label="Izoh" placeholder="Masalan: oylikdan ushlab qolindi" />
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="le = null">Bekor</UiButton><UiButton variant="brand" @click="saveLoss">Saqlash</UiButton></template>
    </UiDrawer>

    <!-- EXCEL IMPORT -->
    <UiDrawer :open="!!imp" title="Aktivlarni Excel'dan yuklash" width="520px" no-guard @close="imp = null">
      <template v-if="imp && meta">
        <ol class="st">
          <li>Shablonni yuklab oling va to'ldiring: nomi, toifa, soni, narxi, sana, joyi.<br><UiButton size="s" variant="ghost" @click="download('/assets/import-template.xlsx', 'aktivlar-shablon.xlsx')"><UiIcon name="doc" :size="14" /> Shablon (.xlsx)</UiButton></li>
          <li>Qaysi filialga yuklanishini tanlang.</li>
          <li>Faylni shu yerga tashlang — har qatorga inventar raqami o'zi beriladi.</li>
        </ol>
        <UiSelect v-model="imp.branch_id" label="Filial" :options="meta.branches.map((b: any) => ({ value: b.id, label: b.name }))" />
        <UiDropzone accept=".xlsx" :label="imp.busy ? 'Yuklanmoqda…' : 'Excel faylni tashlang yoki tanlang'" hint="Faqat .xlsx" @files="doImport" />
        <div v-if="imp.result" class="res"><b>✓ {{ imp.result.created }} ta aktiv qo'shildi</b>
          <ul v-if="imp.result.errors.length"><li v-for="(e, i) in imp.result.errors" :key="i">{{ e }}</li></ul></div>
      </template>
    </UiDrawer>

    <!-- OCHILISH XARAJATLARI -->
    <UiDrawer :open="!!ex" title="Ochilish xarajatlari" width="620px" no-guard @close="ex = null">
      <template v-if="ex">
        <p class="hint">Aktiv bo'lmagan, lekin filialni ochishga ketgan pul: ta'mirlash ishlari, dizayn, ruxsatnomalar, reklama, ijara depoziti. Investitsiyaga qo'shiladi.</p>
        <template v-if="ex.f">
          <div class="g2f"><UiSelect v-model="ex.f.branch_id" label="Filial" :options="meta.branches.map((b: any) => ({ value: b.id, label: b.name }))" />
            <UiSelect v-model="ex.f.kind" label="Turi" :options="meta.expense_kinds" /></div>
          <UiInput v-model="ex.f.title" label="Nomi" placeholder="Masalan: Pol va devorlarni pardozlash" />
          <div class="g2f"><UiInput v-model="ex.f.amount" type="number" label="Summa" suffix="so'm" /><UiInput v-model="ex.f.date" type="date" label="Sana" /></div>
          <UiInput v-model="ex.f.supplier" label="Kim bajardi / kimga to'landi" />
          <div class="fb"><UiButton variant="ghost" @click="ex.f = null">Bekor</UiButton><UiButton variant="brand" @click="saveExpense">Saqlash</UiButton></div>
        </template>
        <UiButton v-else-if="can.manage" variant="secondary" @click="newExpense"><UiIcon name="plus" :size="14" /> Xarajat qo'shish</UiButton>
        <p v-if="!ex.rows.length" class="mut">Hali xarajat kiritilmagan.</p>
        <div v-for="e in ex.rows" :key="e.id" class="xr">
          <span class="xn"><b>{{ e.title }}</b><small>{{ e.kind_label }} · {{ e.branch }} · {{ dmy(e.date) }}<template v-if="e.supplier"> · {{ e.supplier }}</template></small></span>
          <b class="xa">{{ money(e.amount) }}</b>
          <span v-if="can.manage" class="xb"><button type="button" aria-label="Tahrirlash" @click="ex.f = { ...e }"><UiIcon name="edit" :size="14" /></button>
            <button type="button" aria-label="O'chirish" @click="delExpense(e)"><UiIcon name="trash" :size="14" /></button></span>
        </div>
        <p v-if="ex.rows.length" class="tot">Jami <b>{{ som(exTotal) }}</b></p>
      </template>
    </UiDrawer>

    <!-- FILIAL PASPORTI -->
    <UiDrawer :open="!!bi" :title="`${branch?.name ?? ''} — pasport`" width="480px" no-guard @close="bi = null">
      <template v-if="bi">
        <UiSelect v-model="bi.status" label="Holati" :options="BSTATUS" />
        <UiInput v-model="bi.opened_on" type="date" label="Ochilgan sana" />
        <div class="g2f"><UiInput v-model="bi.area_m2" type="number" label="Maydon" suffix="m²" /><UiInput v-model="bi.seats" type="number" label="O'rinlar soni" /></div>
        <UiInput v-model="bi.note" label="Izoh" />
        <p class="hint">Direktor bu yerda emas, dalolatnoma bilan o'zgaradi — shunda kim qachondan javobgar ekani aniq qoladi.</p>
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="bi = null">Bekor</UiButton><UiButton variant="brand" @click="saveInfo">Saqlash</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.as { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.hb { display: flex; gap: 8px; flex-wrap: wrap; }
.bn { display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); text-decoration: none; color: var(--ink); box-shadow: var(--shadow-s); }
.bn.sign { background: var(--warn-tint); border-color: color-mix(in srgb, var(--warn) 45%, var(--line)); }
.bi { font-size: 1.5em; line-height: 1; } .bt { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .bt small { color: var(--ink-2); font-size: var(--fs-s); }
.go { display: inline-flex; align-items: center; gap: 4px; font-weight: 800; font-size: var(--fs-s); color: var(--accent); white-space: nowrap; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; gap: 6px; align-items: center; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--accent); color: #fff; border-radius: 99px; padding: 1px 7px; }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10.5em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; } .k b small { font-size: .55em; color: var(--muted); font-weight: 700; }
.k > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero > small { color: rgba(255, 255, 255, .85); }
.k.ok b { color: var(--ok); } .k.warn b { color: var(--warn-ink); } .k.bad b { color: var(--danger); }
.g2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; align-items: start; } .g2 .wide { grid-column: 1 / -1; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 6px 0 10px; min-width: 0; display: flex; flex-direction: column; }
.card h2 { margin: 0; padding: 12px 16px 8px; font-size: var(--fs-l); font-weight: 800; letter-spacing: -.01em; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.card h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; }
.ch { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; padding-right: 12px; }
.mut { margin: 0; padding: 8px 16px; color: var(--muted); font-size: var(--fs-s); }
.lead, .ab p { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; max-width: 62em; }
.ab { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; } .ab p { flex: 1 1 320px; }
/* pasport va bosqichlar */
.pp { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 9em), 1fr)); gap: 10px; margin: 0; padding: 4px 16px 12px; }
.pp div { padding: 10px 12px; border-radius: 12px; background: var(--surface-2); min-width: 0; } .pp dt { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .pp dd { margin: 2px 0 0; font-weight: 800; overflow-wrap: anywhere; } .pp dd small { display: block; color: var(--muted); font-weight: 600; font-size: var(--fs-xs); }
.tl { list-style: none; margin: 0; padding: 4px 16px 6px; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10em), 1fr)); gap: 6px; counter-reset: s; }
.tl li { display: flex; gap: 10px; align-items: flex-start; position: relative; padding: 8px 6px 8px 0; min-width: 0; }
.tl li > i { width: 1.9em; height: 1.9em; border-radius: 50%; flex-shrink: 0; display: grid; place-items: center; font-style: normal; font-weight: 800; font-size: var(--fs-s); background: var(--surface-3); color: var(--muted); }
.tl li.done > i { background: var(--ok); color: #fff; } .tl li.now > i { background: var(--warn); color: #fff; box-shadow: 0 0 0 4px var(--warn-tint); }
.tt { display: flex; flex-direction: column; gap: 1px; min-width: 0; text-decoration: none; color: var(--ink); } .tt b { font-size: var(--fs-s); line-height: 1.3; overflow-wrap: anywhere; } .tt small { font-size: var(--fs-xs); color: var(--muted); }
a.tt:hover b { color: var(--accent); }
/* filiallar */
.br { display: flex; align-items: center; gap: 12px; width: 100%; padding: 12px 16px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; text-align: left; cursor: pointer; color: var(--ink); transition: background-color .2s; }
.br:hover { background: var(--surface-2); }
.bn2 { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; } .bn2 > b { overflow-wrap: anywhere; } .bn2 > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.fl { display: flex; gap: 5px; flex-wrap: wrap; } .fl i { font-style: normal; font-size: var(--fs-xs); font-weight: 700; padding: 2px 8px; border-radius: 99px; background: var(--surface-2); color: var(--ink-2); }
.fl .w { background: var(--warn-tint); color: var(--warn-ink); } .fl .d { background: var(--danger-tint); color: var(--danger); }
.bv { display: flex; flex-direction: column; align-items: flex-end; flex-shrink: 0; text-align: right; } .bv b { font: 700 var(--fs-xl)/1.1 var(--font-display); } .bv small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
/* investitsiya */
.stk { display: flex; height: 14px; margin: 4px 16px 10px; border-radius: 7px; overflow: hidden; background: var(--surface-3); gap: 2px; } .stk i { display: block; min-width: 3px; }
.ivl { list-style: none; margin: 0; padding: 0 16px; display: flex; flex-direction: column; }
.ivl li { display: grid; grid-template-columns: .7em minmax(0, 1fr) auto 3em; gap: 10px; align-items: center; padding: 7px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); }
.ivl li:first-child, .ivl li.gh + li { border-top: 0; } .ivl li.gh { display: block; padding: 10px 0 2px; border-top: 0; font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; } .ivl li > i { width: .7em; height: .7em; border-radius: 3px; } .ivl span { overflow-wrap: anywhere; } .ivl em { font-style: normal; color: var(--muted); text-align: right; font-weight: 700; }
.tot { margin: 8px 16px 0; padding-top: 10px; border-top: 1px solid var(--line); display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; font-size: var(--fs-s); } .tot b { font-size: var(--fs-l); } .tot small { color: var(--muted); }
/* toifalar */
.ct { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 16px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; text-align: left; cursor: pointer; color: var(--ink); }
.ct:hover { background: var(--surface-2); }
.ci { width: 2.2em; height: 2.2em; border-radius: 10px; background: var(--surface-2); display: grid; place-items: center; font-size: 1.1em; flex-shrink: 0; }
.cn { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; } .cn b { font-size: var(--fs-s); overflow-wrap: anywhere; }
.cb { height: 6px; border-radius: 3px; background: var(--surface-3); overflow: hidden; } .cb i { display: block; height: 100%; background: var(--grad); border-radius: 3px; }
.cv { display: flex; flex-direction: column; align-items: flex-end; flex-shrink: 0; } .cv b { font-size: var(--fs-b); } .cv small { font-size: var(--fs-xs); color: var(--muted); }
/* ro'yxat */
.tb { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; } .tb > :deep(*) { min-width: 0; } .sp { flex: 1; }
.sr { flex: 1 1 260px; display: flex; align-items: center; gap: 8px; padding: 0 12px; min-height: 42px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--muted); }
.sr:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); } .sr input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; font: inherit; color: var(--ink); }
.tbl { border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); overflow: hidden; box-shadow: var(--shadow-s); }
.tr { display: grid; grid-template-columns: 7.5em minmax(0, 1.6fr) 4.5em 9em 10em minmax(0, 1fr); gap: 12px; align-items: center; width: 100%; padding: 10px 16px; border: 0; border-top: 1px solid var(--line-2);
  background: transparent; font: inherit; text-align: left; color: var(--ink); font-size: var(--fs-s); }
button.tr { cursor: pointer; transition: background-color .2s; } button.tr:hover { background: var(--surface-2); }
.th { border-top: 0; background: var(--surface-2); color: var(--muted); font-weight: 700; font-size: var(--fs-xs); text-transform: uppercase; letter-spacing: .03em; }
.tf { background: var(--surface-2); }
.r { text-align: right; } .inv { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 700; color: var(--ink-2); font-size: var(--fs-s); }
.nm, .v { display: flex; flex-direction: column; gap: 2px; min-width: 0; } .nm b { overflow-wrap: anywhere; font-size: var(--fs-b); } .nm small, .v small { color: var(--muted); font-size: var(--fs-xs); }
.v { align-items: flex-end; } .q { font-weight: 800; } .rs { color: var(--ink-2); overflow-wrap: anywhere; }
.tr :deep(.chip) { margin-right: 4px; }
/* dalolatnomalar */
.ac { display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-top: 1px solid var(--line-2); text-decoration: none; color: var(--ink); transition: background-color .2s; }
.ac:first-child { border-top: 0; } .ac:hover { background: var(--surface-2); }
.ai { width: 2.3em; height: 2.3em; border-radius: 12px; background: var(--surface-2); display: grid; place-items: center; font-size: 1.15em; flex-shrink: 0; }
.an { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .an b { overflow-wrap: anywhere; } .an small { color: var(--muted); font-size: var(--fs-s); line-height: 1.35; }
.ar { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; flex-shrink: 0; } .ar small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.d { color: var(--danger) !important; }
.hs { display: flex; flex-direction: column; padding: 0 16px 8px; } .hb2 { font-size: var(--fs-s); color: var(--muted); padding: 8px 0 4px; }
.hr { display: flex; align-items: center; gap: 12px; padding: 9px 12px; border-radius: 12px; background: var(--surface-2); margin-bottom: 6px; text-decoration: none; color: var(--ink); flex-wrap: wrap; }
.hn { flex: 1 1 14em; display: flex; flex-direction: column; gap: 1px; min-width: 0; } .hn small { color: var(--muted); font-size: var(--fs-s); }
.hm { font-size: var(--fs-s); font-weight: 800; color: var(--danger); display: flex; flex-direction: column; align-items: flex-end; } .hm small { color: var(--muted); font-weight: 600; }
.hk { font-size: var(--fs-s); font-weight: 700; color: var(--ok); }
/* ta'mir, yo'qotish */
.rp, .ls { display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-top: 1px solid var(--line-2); text-decoration: none; color: var(--ink); flex-wrap: wrap; }
.card > .rp:nth-child(2), .card > .ls:first-child { border-top: 0; }
.rn, .ln { flex: 1 1 18em; min-width: 0; display: flex; flex-direction: column; gap: 2px; text-decoration: none; color: var(--ink); }
.rn b em, .ln b em { font-style: normal; font-family: ui-monospace, Menlo, monospace; font-size: var(--fs-xs); color: var(--muted); margin-left: 4px; }
.rn small, .ln small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; } .ln a { color: var(--accent); }
.rc, .lv { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; flex-shrink: 0; } .rc small { font-size: var(--fs-xs); color: var(--muted); }
.kpi.s3 { grid-template-columns: repeat(auto-fit, minmax(min(100%, 14em), 1fr)); }
/* hisobot jadvallari */
.rt { overflow-x: auto; padding: 0 4px; }
.rr { display: grid; grid-template-columns: minmax(9em, 1.4fr) repeat(6, minmax(6em, 1fr)); gap: 10px; padding: 9px 12px; border-top: 1px solid var(--line-2); font-size: var(--fs-s); min-width: 44em; align-items: center; }
.rt.c6 .rr { grid-template-columns: minmax(12em, 1.6fr) repeat(5, minmax(6em, 1fr)); min-width: 40em; }
.rr span:not(:first-child) { text-align: right; } .rr span:first-child { font-weight: 700; overflow-wrap: anywhere; } .rr small { color: var(--muted); }
.rr.th { border-top: 0; color: var(--muted); font-weight: 700; font-size: var(--fs-xs); text-transform: uppercase; letter-spacing: .03em; }
.rr.tf { background: var(--surface-2); font-weight: 800; border-radius: 10px; }
/* drawerlar */
.kd { display: flex; flex-direction: column; gap: 8px; }
.kd button { display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: 14px; border: 1.5px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.kd button.on { border-color: var(--accent); background: var(--accent-tint); } .kd button:disabled { opacity: .55; cursor: not-allowed; }
.kd .ki { font-size: 1.5em; line-height: 1.1; } .kd span:last-child { display: flex; flex-direction: column; gap: 3px; } .kd small { color: var(--ink-2); font-size: var(--fs-s); line-height: 1.45; }
.kd em { font-style: normal; color: var(--warn-ink); font-size: var(--fs-s); font-weight: 700; }
.hint { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); }
.st { margin: 0; padding-left: 1.3em; display: flex; flex-direction: column; gap: 8px; font-size: var(--fs-s); line-height: 1.5; color: var(--ink-2); }
.res { padding: 12px 14px; border-radius: 12px; background: var(--ok-tint); color: var(--ok); font-size: var(--fs-s); } .res ul { margin: 6px 0 0; padding-left: 1.2em; color: var(--warn-ink); }
.g2f { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12em), 1fr)); gap: 10px; }
.fb { display: flex; gap: 8px; justify-content: flex-end; }
.xr { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-top: 1px solid var(--line-2); }
.xn { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .xn small { color: var(--muted); font-size: var(--fs-s); } .xa { white-space: nowrap; }
.xb { display: flex; gap: 2px; } .xb button { width: 32px; height: 32px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); display: grid; place-items: center; cursor: pointer; }
@media (max-width: 900px) {
  .g2 { grid-template-columns: minmax(0, 1fr); }
  .tr { grid-template-columns: minmax(0, 1fr) auto; gap: 4px 10px; }
  .tr > span:nth-child(1) { grid-column: 1; grid-row: 1; font-size: var(--fs-xs); }
  .tr > .nm { grid-column: 1; grid-row: 2; } .tr > .q { grid-column: 2; grid-row: 1; } .tr > .v { grid-column: 2; grid-row: 2; }
  .tr > span:nth-child(5) { grid-column: 1; grid-row: 3; } .tr > .rs { grid-column: 2; grid-row: 3; text-align: right; font-size: var(--fs-xs); }
  .tr.th { display: none; } .tr.tf > span:nth-child(5), .tr.tf > span:nth-child(6), .tr.tf > span:nth-child(1) { display: none; }
}
@media (max-width: 600px) {
  .tb > :deep(*) { flex: 1 1 calc(50% - 4px); } .tb .sr { flex-basis: 100%; } .sp { display: none; } .tbb { flex-basis: 100% !important; display: flex; gap: 6px; flex-wrap: wrap; }
  .rt { overflow: visible; padding: 0 12px; } .rr, .rt.c6 .rr { min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px 12px; padding: 10px 4px; }
  .rr > span:first-child { grid-column: 1 / -1; font-size: var(--fs-b); } .rr.th { display: none; }
  .rr span[data-l] { display: flex; justify-content: space-between; gap: 6px; text-align: left !important; } .rr span[data-l]::before { content: attr(data-l); color: var(--muted); font-weight: 600; }
  .rr.tf { padding: 10px 8px; }
}
</style>
