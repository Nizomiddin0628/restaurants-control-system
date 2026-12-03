<script setup lang="ts">
/**
 * Yo'qotishlar nazorati (v63) — «pul qayerga ketyapti»: qo'lda chegirma, qaytarilgan va bekor qilingan cheklar,
 * oshxonadan keyin o'chirilgan taomlar, kassa va ombor kamomadi, chiqindi, bozorlik, jihoz yo'qotishi.
 * Uchta ko'rinish: Umumiy (turlar, kunlar, diqqat), Xodimlar (kim qancha), Harakatlar tarixi (kim, qachon, qaysi chekda).
 */
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiToggle, money, toast } from '@restopos/ui'
import AreaChart from '@/hq/charts/AreaChart.vue'
import { useUi } from '@/stores/ui'
import { dmHm } from '@/utils/dt'

type Tab = 'overview' | 'people' | 'feed'
const TABS: { v: Tab; label: string }[] = [{ v: 'overview', label: 'Umumiy' }, { v: 'people', label: 'Xodimlar' }, { v: 'feed', label: 'Harakatlar tarixi' }]
const PERIODS = [{ v: 7, label: '7 kun' }, { v: 30, label: '30 kun' }, { v: 90, label: '90 kun' }]
const KIND: Record<string, { l: string; icon: string; tone: string }> = {
  discount: { l: 'Chegirma', icon: '🏷', tone: 'warn' }, refund: { l: 'Qaytarish', icon: '↩️', tone: 'danger' }, void: { l: "O'chirilgan taom", icon: '🗑', tone: 'warn' },
  cancel: { l: 'Bekor chek', icon: '🚫', tone: 'neutral' }, cash: { l: 'Kassa', icon: '💵', tone: 'danger' }, stock: { l: 'Ombor', icon: '📦', tone: 'warn' },
  waste: { l: 'Chiqindi', icon: '♻️', tone: 'neutral' }, market: { l: 'Bozorlik', icon: '🛒', tone: 'warn' }, assets: { l: 'Jihoz', icon: '🪑', tone: 'warn' },
  price: { l: 'Narx', icon: '✏️', tone: 'info' },
}
const route = useRoute(), router = useRouter(), ui = useUi()
const D = ref<any>(null), days = ref(30), loading = ref(false)
const tab = ref<Tab>((TABS.some(t => t.v === route.query.tab) ? route.query.tab : 'overview') as Tab)
const kind = ref<string>(typeof route.query.kind === 'string' ? route.query.kind : '')
const q = ref('')
const iso = (x: Date) => new Date(x.getTime() - x.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
const s = (v: number) => money(v).replace(" so'm", '')

async function load() {
  loading.value = true
  try {
    const end = new Date(), start = new Date(end.getTime() - (days.value - 1) * 86400000)
    D.value = await api.get('/finance/losses', { start: iso(start), end: iso(end), ...(ui.branch ? { branch_id: ui.branch } : {}) })
  } catch (e: any) { toast(e.detail ?? "Yuklab bo'lmadi", 'danger') } finally { loading.value = false }
}
onMounted(load)
watch([days, () => ui.branch], load)
watch([tab, kind], () => router.replace({ query: { ...(tab.value !== 'overview' ? { tab: tab.value } : {}), ...(tab.value === 'feed' && kind.value ? { kind: kind.value } : {}) } }))
watch(() => route.query, (x) => {
  if (typeof x.tab === 'string' && TABS.some(t => t.v === x.tab)) tab.value = x.tab as Tab
  if (typeof x.kind === 'string') kind.value = x.kind
})

const kinds = computed(() => (D.value?.kinds ?? []).filter((k: any) => k.count))
const maxKind = computed(() => Math.max(1, ...kinds.value.map((k: any) => k.loss)))
const pts = computed(() => (D.value?.series ?? []).map((r: any) => ({ label: r.date.slice(8, 10) + '.' + r.date.slice(5, 7), value: r.total })))
const people = computed(() => D.value?.people ?? [])
const flagged = computed(() => people.value.filter((p: any) => p.flag).length)
const suspicious = computed(() => { const c = D.value?.counts ?? {}; return (c.discount ?? 0) + (c.refund ?? 0) + (c.void ?? 0) })
const feedKinds = computed(() => { const c = D.value?.counts ?? {}; return Object.keys(KIND).filter(k => c[k]).map(k => ({ v: k, label: KIND[k].l, n: c[k] })) })
const feed = computed(() => {
  const t = q.value.trim().toLowerCase()
  return (D.value?.feed ?? []).filter((r: any) => (!kind.value || r.kind === kind.value) && (!t || `${r.user} ${r.title} ${r.text} ${r.branch}`.toLowerCase().includes(t))).slice(0, 150)
})
function openKind(k: any) {
  if (['discount', 'refund', 'void', 'cancel', 'cash'].includes(k.key)) { kind.value = k.key; tab.value = 'feed' } else router.push(k.route)
}
function personFeed(p: any) { q.value = p.name; kind.value = ''; tab.value = 'feed' }

// ---- ogohlantirish sozlamalari
const cfg = ref<any>(null), cfgOpen = ref(false), saving = ref(false)
async function openCfg() { try { cfg.value = await api.get('/finance/losses/settings'); cfgOpen.value = true } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }
async function saveCfg() {
  saving.value = true
  try {
    await api.put('/finance/losses/settings', { discount_reason_required: !!cfg.value.discount_reason_required, alert_discount_percent: Number(cfg.value.alert_discount_percent) || 0,
      alert_refund: !!cfg.value.alert_refund, alert_void_amount: Number(cfg.value.alert_void_amount) || 0 })
    cfgOpen.value = false; toast('Saqlandi')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { saving.value = false }
}
</script>

<template>
  <div class="ls">
    <header class="hd">
      <div class="ht"><h1>Yo'qotishlar nazorati</h1>
        <p>Pul qayerga ketyapti: qo'lda chegirma, qaytarilgan va bekor qilingan cheklar, oshxonaga ketgandan keyin o'chirilgan taomlar, kassa va ombor kamomadi — kim, qachon, qancha.</p></div>
      <div class="hb">
        <RouterLink to="/reports" class="lk"><UiIcon name="chart" :size="15" /> Hisobotlar</RouterLink>
        <button type="button" class="lk" @click="openCfg()"><UiIcon name="sliders" :size="15" /> Ogohlantirishlar</button>
      </div>
    </header>

    <div class="per" role="group" aria-label="Davr"><button v-for="p in PERIODS" :key="p.v" type="button" :class="{ on: days === p.v }" @click="days = p.v">{{ p.label }}</button></div>

    <template v-if="D">
      <section class="kpi">
        <div class="k hero"><span class="kl">Yo'qotish · {{ D.period.days }} kun</span><b>{{ s(D.total) }}<small> so'm</small></b><small>savdoning {{ D.percent }}% · savdo {{ s(D.revenue) }}</small></div>
        <div class="k"><span class="kl">Kuniga o'rtacha</span><b>{{ s(D.per_day) }}</b><small>{{ D.period.days === 30 ? 'har kuni shuncha pul yo\'qoladi' : `shu sur'atda oyiga ≈ ${s(D.per_month)}` }}</small></div>
        <button type="button" class="k lnk" @click="tab = 'feed'; kind = ''"><span class="kl">Shubhali harakatlar</span><b>{{ suspicious }}</b><small>chegirma, qaytarish, o'chirilgan taom</small></button>
        <button type="button" class="k lnk" :class="{ bad: flagged }" @click="tab = 'people'"><span class="kl">Odatdagidan ko'p</span><b>{{ flagged }}</b><small>{{ flagged ? 'xodimga e\'tibor bering' : 'hamma o\'rtacha atrofida' }}</small></button>
        <button type="button" class="k lnk" @click="tab = 'feed'; kind = 'price'"><span class="kl">Narx o'zgarishi</span><b>{{ D.counts.price }}</b><small>kim taom narxini o'zgartirgan</small></button>
      </section>

      <nav class="tabs" role="tablist">
        <button v-for="t in TABS" :key="t.v" type="button" role="tab" :aria-selected="tab === t.v" :class="{ on: tab === t.v }" @click="tab = t.v">{{ t.label }}
          <i v-if="t.v === 'people' && flagged">{{ flagged }}</i></button>
      </nav>

      <!-- UMUMIY -->
      <div v-if="tab === 'overview'" class="two">
        <div class="col">
          <section v-if="D.attention.length" class="card">
            <h2 class="ch">Diqqat</h2>
            <RouterLink v-for="(x, i) in D.attention" :key="i" :to="x.route" class="rw at">
              <span class="ic" :class="x.tone">{{ x.tone === 'danger' ? '!' : x.tone === 'info' ? 'i' : '•' }}</span>
              <span class="fm"><b>{{ x.title }}</b><small>{{ x.text }}</small></span><UiIcon name="chevron" :size="15" class="go" />
            </RouterLink>
          </section>
          <section class="card">
            <h2 class="ch">Turlar bo'yicha <small>savdoga nisbatan</small></h2>
            <UiEmpty v-if="!kinds.length" title="Yo'qotish yo'q" text="Bu davrda chegirma, qaytarish, kamomad yozilmagan." />
            <button v-for="k in kinds" :key="k.key" type="button" class="kr" @click="openKind(k)">
              <span class="ke" aria-hidden="true">{{ k.icon }}</span>
              <span class="kn"><b>{{ k.label }}</b><small>{{ k.count }} ta · {{ k.note }}<template v-if="k.amount !== k.loss"> · savdo narxida {{ s(k.amount) }}</template></small>
                <span class="track"><span class="fill" :style="{ width: 100 * k.loss / maxKind + '%' }"></span></span></span>
              <span class="kv"><b>{{ s(k.loss) }}</b><small>{{ k.percent }}%</small></span>
            </button>
          </section>
        </div>
        <div class="col">
          <section class="card">
            <h2 class="ch">Kunlar bo'yicha <small>so'm</small></h2>
            <AreaChart v-if="pts.length > 1" :points="pts" bars :height="200" color="var(--chart-bar)" :every="Math.ceil(pts.length / 8)" />
          </section>
          <section v-if="D.risks.length" class="card">
            <h2 class="ch">Tannarx muammolari <small>foyda noto'g'ri hisoblanishi mumkin</small></h2>
            <RouterLink v-for="r in D.risks" :key="r.product_id" to="/inventory" class="rw sm">
              <span class="ic" :class="r.kind === 'no_cost' ? 'info' : 'warn'">{{ r.kind === 'no_cost' ? '?' : '%' }}</span>
              <span class="fm"><b>{{ r.name }}</b><small>{{ r.text }}</small></span>
              <span class="am">{{ s(r.price) }}</span>
            </RouterLink>
          </section>
          <p class="nt">Chegirma va qaytarilgan pul — to'liq summa. Bekor qilingan va o'chirilgan taom — tannarx bo'yicha (oshxonada tayyorlangan mahsulot). Promo-kod va bonus bilan chegirma — marketing, bu yerga kirmaydi.</p>
        </div>
      </div>

      <!-- XODIMLAR -->
      <template v-else-if="tab === 'people'">
        <UiEmpty v-if="!people.length" title="Ma'lumot yo'q" text="Bu davrda kassada chegirma, qaytarish yoki o'chirish bo'lmagan." />
        <section v-else class="card pp">
          <div class="ph"><span>Xodim</span><span>Chegirma</span><span>Qaytarish</span><span>O'chirilgan</span><span>Bekor</span><span>Kassa / bozorlik kamomadi</span><span>Savdosi</span><span>Savdosiga nisbatan</span></div>
          <button v-for="p in people" :key="p.user_id" type="button" class="pr" :class="{ flag: p.flag }" @click="personFeed(p)">
            <span class="pn"><b>{{ p.name }}</b><UiChip v-if="p.flag" tone="danger">odatdagidan ko'p</UiChip></span>
            <span data-l="Chegirma"><b>{{ p.discount_n }}</b> <small>{{ s(p.discount) }}</small></span>
            <span data-l="Qaytarish"><b>{{ p.refund_n }}</b> <small>{{ s(p.refund) }}</small></span>
            <span data-l="O'chirilgan"><b>{{ p.void_n }}</b> <small>{{ s(p.void) }}</small></span>
            <span data-l="Bekor"><b>{{ p.cancel_n }}</b></span>
            <span data-l="Kamomad" :class="{ bad: p.cash + p.market }">{{ p.cash + p.market ? s(p.cash + p.market) : '—' }}</span>
            <span data-l="Savdosi">{{ p.sales ? s(p.sales) : '—' }}</span>
            <span data-l="Nisbat" class="rt"><b :class="{ bad: p.flag }">{{ p.ratio != null ? p.ratio + '%' : '—' }}</b><small v-if="p.avg_ratio != null">boshqalarda {{ p.avg_ratio }}%</small></span>
          </button>
        </section>
        <p class="nt">«Savdosiga nisbatan» — chegirma, qaytarish va o'chirilgan taom summasi xodimning o'z savdosiga bo'lingan. Boshqa kassirlar o'rtachasidan 2 baravar ko'p bo'lsa yoki kassa kamomadi 50 000 so'mdan oshsa — «odatdagidan ko'p». Bu ayb emas, tekshirish uchun belgi.</p>
      </template>

      <!-- HARAKATLAR TARIXI -->
      <template v-else>
        <div class="tb">
          <label class="sr"><UiIcon name="search" :size="16" /><input v-model="q" type="search" placeholder="Xodim, taom, chek raqami…" aria-label="Qidirish" /></label>
        </div>
        <div class="per wr" role="group" aria-label="Turi">
          <button type="button" :class="{ on: !kind }" @click="kind = ''">Hammasi</button>
          <button v-for="k in feedKinds" :key="k.v" type="button" :class="{ on: kind === k.v }" @click="kind = k.v">{{ k.label }} <i>{{ k.n }}</i></button>
        </div>
        <UiEmpty v-if="!feed.length" title="Topilmadi" text="Davrni yoki filtrni o'zgartirib ko'ring." />
        <section v-else class="card">
          <div v-for="(r, i) in feed" :key="i" class="rw">
            <span class="ic e" :class="KIND[r.kind]?.tone" aria-hidden="true">{{ KIND[r.kind]?.icon }}</span>
            <span class="fm"><b>{{ r.title }}</b><small><template v-if="r.text">{{ r.text }} · </template>{{ r.user }}<template v-if="r.branch"> · {{ r.branch }}</template></small></span>
            <UiChip :tone="(KIND[r.kind]?.tone as any) ?? 'neutral'">{{ KIND[r.kind]?.l }}</UiChip>
            <span class="am" :class="{ bad: r.loss }">{{ r.kind === 'price' ? (r.up ? '+' : '−') + s(r.amount) : s(r.loss || r.amount) }}</span>
            <time class="tm">{{ dmHm(r.at) }}</time>
          </div>
        </section>
      </template>
    </template>
    <div v-else class="sk" aria-busy="true"><i></i><i></i><i></i></div>

    <UiDrawer :open="cfgOpen" title="Ogohlantirishlar" width="440px" @close="cfgOpen = false">
      <template v-if="cfg">
        <p class="dn">Kassada nima bo'lsa egasi va filial rahbariga Telegram'da darhol xabar keladi.</p>
        <UiToggle v-model="cfg.discount_reason_required" label="Qo'lda chegirmaga sabab yozish shart" :disabled="!cfg.can_edit" />
        <UiInput v-model="cfg.alert_discount_percent" type="number" label="Chegirma chekning necha foizidan oshsa — xabar" suffix="%" hint="0 — xabar yuborilmaydi" :disabled="!cfg.can_edit" />
        <UiToggle v-model="cfg.alert_refund" label="To'langan chek bekor qilinsa (pul qaytarilsa) — xabar" :disabled="!cfg.can_edit" />
        <UiInput v-model="cfg.alert_void_amount" type="number" label="Oshxonaga ketgan taom shuncha so'mdan ko'p o'chirilsa — xabar" suffix="so'm" hint="0 — xabar yuborilmaydi" :disabled="!cfg.can_edit" />
        <p v-if="!cfg.can_edit" class="dn">Sozlamalarni faqat rahbar o'zgartiradi.</p>
      </template>
      <template #footer><UiButton variant="ghost" @click="cfgOpen = false">Yopish</UiButton><UiButton v-if="cfg?.can_edit" variant="brand" :loading="saving" @click="saveCfg()">Saqlash</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.ls { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.hb { display: flex; gap: 8px; flex-wrap: wrap; }
.lk { display: inline-flex; align-items: center; gap: 6px; min-height: 2.8em; padding: 0 14px; border-radius: 12px; background: var(--surface); border: 1px solid var(--line); color: var(--ink); font: inherit; font-weight: 700; font-size: var(--fs-s); text-decoration: none; cursor: pointer; }
.lk:hover { background: var(--surface-2); }
.per { display: inline-flex; gap: 4px; padding: 3px; border-radius: 12px; background: var(--surface-2); align-self: flex-start; flex-wrap: wrap; max-width: 100%; }
.per button { border: 0; background: transparent; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); padding: 6px 12px; border-radius: 9px; cursor: pointer; white-space: nowrap; }
.per button.on { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
.per button i { font-style: normal; color: var(--muted); font-weight: 600; margin-left: 2px; }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; text-align: left; font: inherit; color: var(--ink); }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .k b small { font-size: var(--fs-s); font-weight: 700; }
.k > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero > small { color: rgba(255, 255, 255, .85); }
.k.lnk { cursor: pointer; } .k.lnk:hover { border-color: var(--accent); } .k.bad b { color: var(--danger); }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--danger); color: #fff; border-radius: 99px; padding: 1px 7px; }
.two { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 14px; align-items: start; } .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; display: flex; flex-direction: column; overflow: hidden; }
.ch { margin: 0; padding: 14px 16px 6px; font-size: var(--fs-m); font-weight: 800; } .ch small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; margin-left: 6px; }
.card > :deep(.chart), .card > div:not(.rw):not(.ph) { padding: 0 12px 12px; }
.rw { display: flex; align-items: center; gap: 10px; padding: 11px 16px; border-top: 1px solid var(--line-2); min-width: 0; flex-wrap: wrap; color: var(--ink); text-decoration: none; }
.ch + .rw, .rw:first-child { border-top: 0; } .rw.at:hover, .rw.sm:hover { background: var(--surface-2); }
.ic { width: 2.3em; height: 2.3em; flex-shrink: 0; border-radius: 50%; display: grid; place-items: center; font-weight: 800; background: var(--surface-3); color: var(--ink-2); }
.ic.warn { background: var(--warn-tint); color: var(--warn-ink); } .ic.danger { background: var(--danger-tint); color: var(--danger); } .ic.info { background: var(--accent-tint); color: var(--accent); }
.ic.e { font-size: var(--fs-m); }
.fm { flex: 1 1 12em; min-width: 0; display: flex; flex-direction: column; gap: 3px; } .fm b { font-weight: 700; overflow-wrap: anywhere; } .fm small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; overflow-wrap: anywhere; }
.go { color: var(--muted); flex-shrink: 0; transform: rotate(-90deg); }
.am { font-weight: 800; white-space: nowrap; font-variant-numeric: tabular-nums; } .am.bad, .bad { color: var(--danger); }
.tm { font-size: var(--fs-s); color: var(--muted); font-weight: 700; white-space: nowrap; min-width: 6.5em; text-align: right; }
.kr { display: grid; grid-template-columns: 2.4em minmax(0, 1fr) auto; align-items: center; gap: 10px; padding: 10px 16px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; color: var(--ink); text-align: left; cursor: pointer; }
.ch + .kr { border-top: 0; } .kr:hover { background: var(--surface-2); }
.ke { font-size: var(--fs-l); text-align: center; }
.kn { display: flex; flex-direction: column; gap: 3px; min-width: 0; } .kn b { font-weight: 700; } .kn small { color: var(--muted); font-size: var(--fs-s); line-height: 1.3; }
.track { height: .45em; background: var(--surface-3); border-radius: 4px; overflow: hidden; margin-top: 2px; } .fill { display: block; height: 100%; background: var(--grad); border-radius: 4px; transition: width .8s cubic-bezier(.2,.8,.2,1); }
.kv { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; min-width: 6.5em; } .kv b { font-weight: 800; white-space: nowrap; font-variant-numeric: tabular-nums; } .kv small { color: var(--muted); font-size: var(--fs-s); }
.nt { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 60em; }
.pp { overflow-x: auto; }
.ph, .pr { display: grid; grid-template-columns: minmax(12em, 1.6fr) repeat(3, minmax(6.5em, 1fr)) minmax(4em, .6fr) minmax(7em, 1fr) minmax(7em, 1fr) minmax(8em, 1fr); gap: 10px; align-items: center; padding: 10px 16px; min-width: 62em; }
.ph { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .03em; border-bottom: 1px solid var(--line); }
.pr { border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; color: var(--ink); text-align: left; cursor: pointer; } .ph + .pr { border-top: 0; }
.pr:hover { background: var(--surface-2); } .pr.flag { background: var(--danger-tint); } .pr.flag:hover { background: var(--danger-tint); filter: brightness(.98); }
.pr small { color: var(--muted); font-size: var(--fs-s); } .pn { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; } .pn b { overflow-wrap: anywhere; }
.rt { display: flex; flex-direction: column; } .rt small { font-size: var(--fs-xs); }
.tb { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.sr { flex: 1 1 14em; min-width: 0; display: flex; align-items: center; gap: 8px; padding: 0 12px; min-height: 2.9em; border-radius: 12px; background: var(--surface); border: 1px solid var(--line); color: var(--muted); }
.sr input { flex: 1; min-width: 0; border: 0; background: transparent; font: inherit; color: var(--ink); outline: 0; }
.sk { display: grid; gap: 12px; } .sk i { display: block; height: 7em; border-radius: var(--radius-l); background: var(--surface-2); animation: pulse 1.4s ease-in-out infinite; } @keyframes pulse { 50% { opacity: .55; } }
.dn { margin: 0 0 12px; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; }
:deep(.ui-drawer) .field, :deep(.ui-drawer) label { margin-bottom: 12px; }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
@media (max-width: 760px) {
  .pp { overflow-x: visible; } .ph { display: none; }
  .pr { min-width: 0; grid-template-columns: 1fr 1fr; padding: 12px; gap: 6px 12px; }
  .pr .pn { grid-column: 1 / -1; }
  .pr > span[data-l]::before { content: attr(data-l); display: block; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; text-transform: uppercase; letter-spacing: .03em; }
}
@media (max-width: 640px) { .rw { padding: 11px 12px; } .tm { min-width: 0; text-align: left; flex-basis: 100%; padding-left: 3.1em; } .hb { width: 100%; } .lk { flex: 1 1 auto; justify-content: center; } .kr { padding: 10px 12px; } }
</style>
