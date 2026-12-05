<script setup lang="ts">
/**
 * Panel qobig'i — guruhli menyu (v53).
 *   • Bo'limlar (Savdo, Ombor, Xodimlar, …) — ochilib-yopiladigan guruhlar; ichida modullar, «Umumiy ko'rinish» (bo'lim paneli)
 *     va katta guruhlarda ichki sarlavhalar. Joriy sahifa guruhi doim ochiq; qolganlari eslab qolinadi.
 *   • Nishonchalar — e'tibor kerak bo'lgan sonlar (oshxonada buyurtma, ochiq vazifa, kam qolgan xomashyo …), 90 soniyada yangilanadi.
 *   • Qidiruv: «/» tugmasi yoki maydonni bosib. v64: aqlli qidiruv (nav/search.ts) — sahifa, tab va sozlamalar, ruscha va
 *     kirill yozuvi, harf xatolari bilan; eng ehtimoli «Taxminan shuni qidiryapsiz» bo'lib tepada, ↑ ↓ va Enter bilan.
 *   • Kompyuter: to'liq menyu yoki «‹» bilan ixcham (faqat ikonkalar). Planshet: ixcham + ☰ bilan to'liq menyu ustidan ochiladi.
 *     Telefon: pastki tab-bar + chapdan chiqadigan to'liq menyu.
 *   • Pastda: foydalanuvchi kartasi (profil), tema, chiqish.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiAvatar, UiIcon } from '@restopos/ui'
import { t } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { useUi } from '@/stores/ui'
import { HOME, DESC, matches, useNav, type SectionView } from '@/nav/sections'
import { buildIndex, highlight, search, type Hit } from '@/nav/search'
import AccountSwitcher from '@/components/shell/AccountSwitcher.vue'
import AiChat from '@/components/ai/AiChat.vue'
import { net, startSync, warmCache } from '@/composables/offline'

const a = useAuth(), ui = useUi(), route = useRoute(), router = useRouter()
// yangi xodim so'rovlari (ro'yxatdan o'tganlar) — rahbarlarga menyuda qizil raqam; har 2 daqiqada yangilanadi
const joins = computed(() => a.me?.joins_pending || 0)
const joinTimer = setInterval(() => { if (a.me && a.me.joins_pending !== undefined && document.visibilityState === 'visible') a.load().catch(() => {}) }, 120_000)
const { items, sections, current, currentItem } = useNav()
/** Platforma yordami rejimi — egasi bergan ruxsat bilan kirilgan; tepada ogohlantirish */
const supportMode = computed(() => (a.me?.roles ?? []).includes('platform_support'))

const store = {
  get: (k: string) => { try { return localStorage.getItem(k) } catch { return null } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* yopiq rejim */ } },
}

// ---------- ixcham rejim: kompyuterda foydalanuvchi tanlaydi, planshetda doim (☰ bilan to'liq menyu ustidan ochiladi)
const rail = ref(store.get('restopos.rail') === '1')
/** kenglik animatsiyasi faqat foydalanuvchi bosganda (oyna o'lchami o'zgarganda menyu «sakramasin») */
const anim = ref(false)
function toggleRail() { anim.value = true; rail.value = !rail.value; store.set('restopos.rail', rail.value ? '1' : '0'); setTimeout(() => { anim.value = false }, 400) }
const mqTab = typeof matchMedia !== 'undefined' ? matchMedia('(min-width: 601px) and (max-width: 1024px)') : null
const tablet = ref(!!mqTab?.matches)
const onMq = () => { tablet.value = !!mqTab?.matches }
const railOn = computed(() => (rail.value || tablet.value) && !ui.sidebarOpen)

// ---------- guruhlar: ochiq/yopiq holati eslab qolinadi; joriy sahifa guruhi doim ochiq
const opened = ref<string[]>((() => { try { return JSON.parse(store.get('restopos.nav.open') || '[]') } catch { return [] } })())
watch(current, (c) => { if (c && !opened.value.includes(c.code)) opened.value = [...opened.value, c.code] }, { immediate: true })
watch(opened, (v) => store.set('restopos.nav.open', JSON.stringify(v)))
const isOpen = (s: SectionView) => opened.value.includes(s.code)
function toggleGroup(s: SectionView) {
  if (railOn.value) { router.push(`/s/${s.code}`); return }
  opened.value = isOpen(s) ? opened.value.filter(c => c !== s.code) : [...opened.value, s.code]
}
/** Katta guruhlarda ichki sarlavhalar (UMT Board'dagi kabi) */
const SUB: Record<string, string> = { '/kpi': 'Baholash va tuzilma', '/procurement': 'Xarid', '/forecast': 'Rejalashtirish', '/telegram': 'Kanallar', '/projects': 'Katta ishlar', '/kds': 'Xizmat', '/modules': 'Tizim' }
const subFor = (s: SectionView, i: number) => (s.items.length >= 4 && i > 0 ? SUB[s.items[i].route] : undefined)

// ---------- qidiruv (aqlli: nav/search.ts)
const q = ref('')
const qEl = ref<HTMLInputElement | null>(null)
const index = computed(() => buildIndex(sections.value, homeLabel.value, home.value))
const found = computed<Hit[]>(() => (q.value.trim() ? search(index.value, q.value, 14) : []))
/** Hech narsa topilmasa — yumshoqroq qidiruv: «Balki shuni nazarda tutgandirsiz» */
const maybe = computed<Hit[]>(() => (q.value.trim() && !found.value.length ? search(index.value, q.value, 4, true) : []))
const best = computed<Hit | null>(() => found.value[0] ?? null)
const rest = computed(() => found.value.slice(1))
const groups = computed(() => {
  const g: { title: string; list: Hit[] }[] = [
    { title: 'Sahifalar', list: rest.value.filter(h => h.kind === 'page') },
    { title: "Sahifa ichida", list: rest.value.filter(h => h.kind === 'tab') },
    { title: 'Sozlamalar', list: rest.value.filter(h => h.kind === 'setting') },
  ]
  return g.filter(x => x.list.length)
})
const flatHits = computed<Hit[]>(() => (best.value ? [best.value, ...groups.value.flatMap(x => x.list)] : maybe.value))
const active = ref(0)
watch(q, () => { active.value = 0 })
const KIND_UZ: Record<string, string> = { page: 'sahifa', tab: "sahifa ichida", setting: 'sozlama' }
const crumb = (h: Hit) => [...h.path].join(' › ')
const hl = (h: Hit) => highlight(h.title, q.value)
function goHit(h: Hit | undefined) { if (!h) return; router.push(h.route); q.value = ''; qEl.value?.blur(); close() }
function onQKey(e: KeyboardEvent) {
  const n = flatHits.value.length
  if (e.key === 'ArrowDown' && n) { e.preventDefault(); active.value = (active.value + 1) % n; scrollActive() }
  else if (e.key === 'ArrowUp' && n) { e.preventDefault(); active.value = (active.value - 1 + n) % n; scrollActive() }
}
const scrollActive = () => nextTick(() => navEl.value?.querySelector('.hit.act')?.scrollIntoView({ block: 'nearest' }))
function onKey(e: KeyboardEvent) {
  const el = e.target as HTMLElement | null
  if (e.key === '/' && !e.ctrlKey && !e.metaKey && !(el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)))) {
    e.preventDefault(); if (railOn.value) { if (tablet.value) ui.sidebarOpen = true; else toggleRail() }
    nextTick(() => qEl.value?.focus())
  }
}
function goFound() { goHit(flatHits.value[active.value] ?? flatHits.value[0]) }

// ---------- nishonchalar: e'tibor kerak bo'lgan sonlar (/dashboard/sections, bugun)
type Badge = { v: string; tone: 'bad' | 'warn' | 'info' }
const RULES: { route: string; sec: string; label: string; always?: 'info' }[] = [
  { route: '/delivery', sec: 'sales', label: 'Yetkazilmoqda' },
  { route: '/kds', sec: 'sales', label: 'Oshxonada hozir' },
  { route: '/tables', sec: 'sales', label: 'Band stollar', always: 'info' },
  { route: '/reservations', sec: 'sales', label: 'Bugungi bronlar', always: 'info' },
  { route: '/guest', sec: 'clients', label: 'Ochiq shikoyatlar' },
  { route: '/shift', sec: 'team', label: 'Smenani qabul qiling' },
  { route: '/shift', sec: 'team', label: 'Kechikmoqda' },
  { route: '/inventory', sec: 'stock', label: 'Kam qolgan' },
  { route: '/procurement', sec: 'stock', label: "Yo'ldagi zakup", always: 'info' },
  { route: '/assets', sec: 'assets', label: 'Imzo kutilmoqda' },
  { route: '/assets', sec: 'assets', label: "Ta'mirda" },
  { route: '/security', sec: 'security', label: 'Yangi qurilmadan kirish' },
  { route: '/losses', sec: 'finance', label: 'Shubhali harakatlar' },
  { route: '/training', sec: 'training', label: 'Tekshirish kerak' },
  { route: '/kb', sec: 'training', label: 'Tanishish kutilmoqda' },
  { route: '/values', sec: 'training', label: 'Ichki qoidalar' },
  { route: '/checklists', sec: 'work', label: 'Kechikkan chek-listlar' },
  { route: '/checklists', sec: 'work', label: 'Bugungi chek-listlarim' },
  { route: '/tasks', sec: 'work', label: 'Ochiq vazifalar' },
  { route: '/projects', sec: 'work', label: 'Faol loyihalar', always: 'info' },
]
const raw = ref<Record<string, { label: string; value: string | number; tone: string }[]>>({})
async function loadBadges() {
  if (document.visibilityState !== 'visible') return
  try { raw.value = await api.get('/dashboard/sections', { period: 'today', ...(ui.branch ? { branch_id: ui.branch } : {}) }) } catch { /* ruxsat yo'q — nishonchasiz */ }
}
const badges = computed<Record<string, Badge>>(() => {
  const out: Record<string, Badge> = {}
  for (const r of RULES) {
    const k = (raw.value[r.sec] ?? []).find(x => x.label === r.label); if (!k) continue
    const v = String(k.value).replace(/\s+/g, '')
    if (!v || v === '0' || v.startsWith('0/')) continue
    const tone = k.tone === 'bad' ? 'bad' : k.tone === 'warn' ? 'warn' : r.always ?? null
    if (tone && !out[r.route]) out[r.route] = { v, tone }   // bir yo'lga bir nechta qoida — birinchisi (muhimrog'i) ustun
  }
  if (joins.value) out['/users'] = { v: String(joins.value), tone: 'bad' }
  return out
})
/** Yopiq guruhda — ichidagi shoshilinch (qizil/to'q sariq) sonlar yig'indisi */
function groupBadge(s: SectionView): Badge | null {
  const bs = s.items.map(i => badges.value[i.route]).filter((b): b is Badge => !!b && b.tone !== 'info')
  const n = bs.reduce((sum, b) => sum + (parseInt(b.v, 10) || 0), 0)
  return n ? { v: String(n), tone: bs.some(b => b.tone === 'bad') ? 'bad' : 'warn' } : null
}
let badgeTimer: number | undefined
watch(() => ui.branch, loadBadges)

// ---------- bosh sahifa, sarlavha
/** Bosh sahifa: rahbarlar — boshqaruv paneli, xodimlar — «Mening sahifam» */
const home = computed(() => a.me?.home || '/')
const homeLabel = computed(() => (home.value === '/' ? 'Boshqaruv paneli' : 'Mening sahifam'))
const close = () => { ui.sidebarOpen = false }
watch(() => route.fullPath, () => { ui.sidebarOpen = false; q.value = '' })
const role = computed(() => (a.me?.roles.includes('owner') ? 'Egasi' : ((a.me?.role_names?.length ? a.me.role_names : a.me?.roles) ?? []).join(', ')))

// telefon pastki paneli: Asosiy + eng ko'p ishlatiladigan 3 ta modul + «Menyu»
const PIN = ['/pos', '/tasks', '/training', '/market', '/projects', '/inventory', '/hr', '/reports']
const phoneNav = computed(() => PIN.map(r => items.value.find(i => i.route === r)).filter(Boolean).slice(0, 3) as typeof items.value)
const title = computed(() => {
  if (route.path.startsWith('/s/') && current.value) return current.value.title
  const it = currentItem.value ?? items.value.find(i => matches(i.route, route.path))
  return it ? t(it.label, ui.lang) : ((route.meta.title as string) ?? (route.path === '/' ? 'Boshqaruv paneli' : ''))
})
/** AI Kotib chati — rahbar/menejer (ai.use) uchun o'ng pastki burchakda; kassa va oshxona ekranida yashirin */
const showAi = computed(() => a.hasModule('ai') && a.can('ai.use') && !['/pos', '/kds'].some(r => route.path.startsWith(r)))
const trialDays = computed(() => { const d = a.me?.tenant.trial_ends_at; if (!d) return null; return Math.max(0, Math.ceil((new Date(d).getTime() - Date.now()) / 86400000)) })

const navEl = ref<HTMLElement | null>(null)
onMounted(() => {
  mqTab?.addEventListener('change', onMq)
  addEventListener('keydown', onKey)
  loadBadges(); badgeTimer = window.setInterval(loadBadges, 90_000)
  nextTick(() => navEl.value?.querySelector('.on')?.scrollIntoView({ block: 'nearest' }))
  startSync()                                       // v66: internetsiz urilgan cheklar — qaysi sahifada bo'lsa ham yuboriladi
  setTimeout(warmCache, 4000)
})
watch(() => route.path, () => { setTimeout(warmCache, 2500) })
onBeforeUnmount(() => { clearInterval(joinTimer); clearInterval(badgeTimer); mqTab?.removeEventListener('change', onMq); removeEventListener('keydown', onKey) })
</script>
<template>
  <div class="shell" :class="{ 'is-rail': rail, anim }">
    <aside class="side" :class="{ open: ui.sidebarOpen, rail: railOn }" aria-label="Asosiy menyu">
      <div class="brandrow">
        <AccountSwitcher />
        <button type="button" class="railbtn" :title="railOn ? 'Menyuni kengaytirish' : 'Menyuni ixchamlash'" :aria-label="railOn ? 'Menyuni kengaytirish' : 'Menyuni ixchamlash'" @click="tablet ? (ui.sidebarOpen = !ui.sidebarOpen) : toggleRail()">
          <UiIcon name="chevron" :size="16" />
        </button>
      </div>

      <label class="srch" :title="railOn ? 'Qidirish ( / )' : undefined" @click="railOn && (tablet ? (ui.sidebarOpen = true) : toggleRail())">
        <UiIcon name="search" :size="16" />
        <input ref="qEl" v-model="q" type="search" placeholder="Bo'lim yoki sozlamani qidiring" aria-label="Menyudan qidirish: bo'lim, sahifa yoki sozlama"
          @keydown.esc="q = ''; qEl?.blur()" @keydown.enter.prevent="goFound" @keydown="onQKey" />
        <kbd v-if="!q">/</kbd>
      </label>

      <nav ref="navEl" class="nav">
        <!-- qidiruv natijalari -->
        <template v-if="q.trim()">
          <template v-if="best">
            <div class="grp">Taxminan shuni qidiryapsiz</div>
            <button type="button" class="hit top" :class="{ act: active === 0 }" :style="{ '--sc': best.color }" @mouseenter="active = 0" @click="goHit(best)">
              <span class="hi"><UiIcon :name="best.icon" :size="18" /></span>
              <span class="ht"><b><template v-for="(p, k) in hl(best)" :key="k"><mark v-if="p[1]">{{ p[0] }}</mark><template v-else>{{ p[0] }}</template></template></b>
                <small>{{ crumb(best) ? `${crumb(best)} · ` : '' }}{{ KIND_UZ[best.kind] }}<template v-if="best.why"> · «{{ best.why }}» bo'yicha</template></small></span>
              <kbd>↵</kbd>
            </button>
            <template v-for="g in groups" :key="g.title">
              <div class="grp">{{ g.title }}</div>
              <button v-for="h in g.list" :key="h.route + h.title" type="button" class="hit" :class="{ act: flatHits.indexOf(h) === active }" @mouseenter="active = flatHits.indexOf(h)" @click="goHit(h)">
                <UiIcon :name="h.icon" :size="16" /><span class="ht"><b><template v-for="(p, k) in hl(h)" :key="k"><mark v-if="p[1]">{{ p[0] }}</mark><template v-else>{{ p[0] }}</template></template></b><small v-if="crumb(h)">{{ crumb(h) }}</small></span>
              </button>
            </template>
          </template>
          <template v-else>
            <p class="none">«{{ q.trim() }}» bo'yicha aniq topilmadi.</p>
            <template v-if="maybe.length">
              <div class="grp">Balki shuni nazarda tutgandirsiz</div>
              <button v-for="(h, k) in maybe" :key="h.route + h.title" type="button" class="hit" :class="{ act: k === active }" @mouseenter="active = k" @click="goHit(h)">
                <UiIcon :name="h.icon" :size="16" /><span class="ht"><b>{{ h.title }}</b><small v-if="crumb(h)">{{ crumb(h) }}</small></span>
              </button>
            </template>
            <p class="none tip">Masalan: «oylik», «stop-list», «chegirma», «qarz», «Telegram bot», «касса» — ruscha ham bo'ladi.</p>
          </template>
        </template>

        <template v-else>
          <RouterLink :to="home" class="item home" :class="{ on: route.path === home }" :title="homeLabel" @click="close">
            <span class="si"><UiIcon :name="HOME.icon" :size="18" /></span><span class="lbl">{{ homeLabel }}</span>
          </RouterLink>
          <div class="grp">Bo'limlar</div>

          <template v-for="s in sections" :key="s.code">
            <!-- bitta modulli bo'lim — to'g'ridan-to'g'ri havola -->
            <RouterLink v-if="s.items.length === 1" :to="s.items[0].route" class="item one" :class="{ on: matches(s.items[0].route, route.path) }" :style="{ '--sc': s.color }" :title="s.title" @click="close">
              <span class="si"><UiIcon :name="s.icon" :size="18" /></span><span class="lbl">{{ s.title }}</span>
              <b v-if="badges[s.items[0].route]" class="nb" :class="badges[s.items[0].route].tone">{{ badges[s.items[0].route].v }}</b>
            </RouterLink>

            <!-- guruh -->
            <div v-else class="g" :class="{ open: isOpen(s), cur: current?.code === s.code }" :style="{ '--sc': s.color }">
              <button type="button" class="item gh" :aria-expanded="isOpen(s)" :title="s.title" @click="toggleGroup(s)">
                <span class="si"><UiIcon :name="s.icon" :size="18" /></span><span class="lbl">{{ s.title }}</span>
                <b v-if="groupBadge(s) && (!isOpen(s) || railOn)" class="nb" :class="groupBadge(s)!.tone">{{ groupBadge(s)!.v }}</b>
                <UiIcon name="chevron" :size="15" class="chev" />
              </button>
              <div class="kids" :inert="!isOpen(s) || railOn || undefined">
                <div class="kin">
                  <RouterLink :to="`/s/${s.code}`" class="kid" :class="{ on: route.path === `/s/${s.code}` }" @click="close">
                    <UiIcon name="chart" :size="16" /><span class="lbl">Umumiy ko'rinish</span>
                  </RouterLink>
                  <template v-for="(n, i) in s.items" :key="n.route">
                    <div v-if="subFor(s, i)" class="sub">{{ subFor(s, i) }}</div>
                    <RouterLink :to="n.route" class="kid" :class="{ on: matches(n.route, route.path) }" :title="DESC[n.route]" @click="close">
                      <UiIcon :name="n.icon" :size="16" /><span class="lbl">{{ t(n.label, ui.lang) }}</span>
                      <b v-if="badges[n.route]" class="nb" :class="badges[n.route].tone">{{ badges[n.route].v }}</b>
                    </RouterLink>
                  </template>
                </div>
              </div>
            </div>
          </template>
        </template>
      </nav>

      <div class="foot">
        <RouterLink to="/settings" class="user" :title="`${a.me?.full_name ?? ''} · ${a.me?.phone ?? ''} — profil`" @click="close">
          <UiAvatar :name="a.me?.full_name || a.me?.phone" :src="a.me?.avatar" :size="36" />
          <span class="lbl"><b>{{ a.me?.full_name || 'Profil' }}</b><small>{{ role || a.me?.phone }}<template v-if="trialDays"> · sinov <em>{{ trialDays }} kun</em></template></small></span>
          <UiIcon name="chevron" :size="14" class="uchev" />
        </RouterLink>
        <div class="acts">
          <a class="act ponly" href="/" target="_blank" rel="noopener" title="Saytni ochish"><UiIcon name="globe" :size="17" /><span class="lbl">Sayt</span></a>
          <a class="act ponly" href="/tv/menu-board/" target="_blank" rel="noopener" title="TV menyu"><UiIcon name="tv" :size="17" /><span class="lbl">TV</span></a>
          <button class="act" type="button" :title="ui.theme === 'auto' ? 'Tema: avto' : ui.theme === 'dark' ? 'Tema: tungi' : 'Tema: kunduzgi'" @click="ui.cycleTheme()">
            <UiIcon :name="ui.theme === 'dark' ? 'moon' : 'sun'" :size="17" /><span class="lbl">{{ ui.theme === 'auto' ? 'Avto' : ui.theme === 'dark' ? 'Tungi' : 'Kunduzgi' }}</span></button>
          <button class="act" type="button" title="Chiqish" @click="a.logout()"><UiIcon name="logout" :size="17" /><span class="lbl">Chiqish</span></button>
        </div>
      </div>
    </aside>
    <div v-if="ui.sidebarOpen" class="scrim" @click="ui.sidebarOpen = false"></div>

    <div class="main">
      <header class="top">
        <button class="burger" type="button" aria-label="Menyu" @click="ui.sidebarOpen = !ui.sidebarOpen"><UiIcon name="menu" /></button>
        <div class="ttl">
          <RouterLink v-if="current && !route.path.startsWith('/s/') && current.items.length > 1" :to="`/s/${current.code}`" class="crumb">{{ current.title }} ›</RouterLink>
          <h1>{{ title }}</h1>
        </div>
        <div class="sp"></div>
        <RouterLink v-if="joins" to="/users?joins=1" class="link jn" :title="`${joins} ta yangi xodim ro'yxatdan o'tdi — ko'rib chiqing`">🆕 <span>{{ joins }}</span><span class="hp">&nbsp;so'rov</span></RouterLink>
        <RouterLink v-if="!net.online || net.queue.length" to="/pos" class="link off" :class="{ q: net.online }" :title="net.online ? 'Internet qaytdi — cheklar yuborilmoqda' : 'Internet yo\'q — kassa ishlashda davom etadi, cheklar shu qurilmada saqlanadi'">
          <i></i><span>{{ net.online ? 'Yuborilmoqda' : 'Internet yo\'q' }}</span><b v-if="net.queue.length">{{ net.queue.length }}</b></RouterLink>
        <AccountSwitcher variant="chip" />
        <a class="link" :href="`/`" target="_blank" rel="noopener"><UiIcon name="globe" /><span class="hp">Sayt</span></a>
        <a class="link" :href="`/tv/menu-board/`" target="_blank" rel="noopener"><UiIcon name="tv" /><span class="hp">TV</span></a>
        <RouterLink to="/settings" class="me" :title="`${a.me?.full_name ?? ''} · ${a.me?.phone ?? ''} — profil`"><UiAvatar :name="a.me?.full_name || a.me?.phone" :src="a.me?.avatar" :size="36" /></RouterLink>
      </header>
      <div v-if="supportMode" class="sup">🛟 Platforma yordami rejimi — egasi bergan ruxsat bilan. Barcha harakatlar «O'zgarishlar tarixi»ga yoziladi. <button type="button" @click="a.logout()">Chiqish</button></div>
      <main class="content"><RouterView /></main>
      <AiChat v-if="showAi" />
      <nav class="tabbar">
        <RouterLink :to="home" class="tab" :class="{ on: route.path === home }"><UiIcon name="home" :size="22" /><span>{{ home === '/' ? 'Panel' : 'Men' }}</span></RouterLink>
        <RouterLink v-for="n in phoneNav" :key="n.route" :to="n.route" class="tab" :class="{ on: matches(n.route, route.path) }">
          <UiIcon :name="n.icon" :size="22" /><span>{{ t(n.label, ui.lang).split(' ')[0] }}</span>
          <b v-if="badges[n.route] && badges[n.route].tone !== 'info'" class="tnb" :class="badges[n.route].tone">{{ badges[n.route].v }}</b></RouterLink>
        <button class="tab" type="button" @click="ui.sidebarOpen = true"><UiIcon name="menu" :size="22" /><span>Menyu</span></button>
      </nav>
    </div>
  </div>
</template>
<style scoped>
.sup { background: #1D4ED8; color: #fff; padding: 8px 16px; font-size: var(--fs-s); font-weight: 700; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.sup button { border: 1px solid rgba(255,255,255,.6); background: transparent; color: #fff; border-radius: 8px; padding: 4px 10px; font: inherit; cursor: pointer; }
.shell { display: flex; min-height: var(--vh100); }

/* ================= chap menyu ================= */
.side { --ease: cubic-bezier(.2,.8,.2,1); width: var(--sidebar-w); flex-shrink: 0; position: sticky; top: 0; height: var(--vh100); display: flex; flex-direction: column; gap: 8px; padding: 14px 12px 12px;
  background: color-mix(in srgb, var(--surface) 92%, var(--bg)); border-right: 1px solid var(--line); isolation: isolate; }
.shell.anim .side { transition: width .3s var(--ease), padding .3s var(--ease); }
.side::before { content: ''; position: absolute; inset: 0 0 auto; height: 260px; z-index: -1; pointer-events: none; background: radial-gradient(90% 70% at 0% 0%, var(--glow), transparent 70%); }
.brandrow { display: flex; align-items: center; gap: 6px; min-width: 0; }
.brandrow > :first-child { flex: 1; min-width: 0; }
.railbtn { flex-shrink: 0; width: 30px; height: 30px; border-radius: 10px; border: 1px solid var(--line); background: var(--surface); color: var(--muted); display: grid; place-items: center; cursor: pointer; transition: color .2s, border-color .2s, transform .3s var(--ease); }
.railbtn :deep(svg) { transform: rotate(90deg); transition: transform .3s var(--ease); }
.railbtn:hover { color: var(--ink); border-color: color-mix(in srgb, var(--accent) 45%, var(--line)); }

.srch { display: flex; align-items: center; gap: 8px; height: 38px; padding: 0 10px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface); color: var(--muted); cursor: text; transition: border-color .2s, box-shadow .2s; flex-shrink: 0; }
.srch:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.srch input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-size: var(--fs-s); }
.srch input::-webkit-search-cancel-button { display: none; }
.srch kbd { font: 600 11px var(--font-mono); color: var(--muted); border: 1px solid var(--line); border-bottom-width: 2px; border-radius: 6px; padding: 0 6px; line-height: 18px; }

.nav { flex: 1; min-height: 0; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain; display: flex; flex-direction: column; gap: 2px; margin: 0 -6px; padding: 2px 6px 8px; scrollbar-width: thin; scrollbar-color: var(--line) transparent; }
.grp { font: 600 10.5px var(--font-mono); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); padding: 14px 10px 6px; white-space: nowrap; }
.none { margin: 6px 10px; color: var(--muted); font-size: var(--fs-s); }
.none.tip { font-size: var(--fs-xs); line-height: 1.45; }
/* aqlli qidiruv natijalari */
.hit { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 6px 10px; border: 0; border-radius: 10px; background: transparent; color: var(--ink-2); font: inherit; text-align: left; cursor: pointer; }
.hit :deep(svg) { flex-shrink: 0; color: var(--muted); }
.hit.act { background: var(--surface-2); color: var(--ink); box-shadow: inset 0 0 0 1px var(--line); } .hit.act :deep(svg) { color: var(--accent); }
.ht { flex: 1; min-width: 0; display: flex; flex-direction: column; line-height: 1.25; }
.ht b { font-size: calc(var(--fs-b) - 1px); font-weight: 650; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ht small { font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ht mark { background: transparent; color: var(--accent); font-weight: 800; }
.hit.top { min-height: 56px; padding: 8px 10px; border: 1px solid color-mix(in srgb, var(--sc, var(--accent)) 40%, var(--line)); background: color-mix(in srgb, var(--sc, var(--accent)) 9%, var(--surface)); color: var(--ink); }
.hit.top.act { box-shadow: 0 0 0 3px var(--accent-tint); }
.hit.top .hi { width: 34px; height: 34px; border-radius: 10px; display: grid; place-items: center; background: color-mix(in srgb, var(--sc, var(--accent)) 18%, transparent); flex-shrink: 0; }
.hit.top .hi :deep(svg) { color: var(--sc, var(--accent)); }
.hit.top .ht b { font-size: var(--fs-b); white-space: normal; }
.hit.top .ht small { white-space: normal; }
.hit kbd { font: 600 11px var(--font-mono); color: var(--muted); border: 1px solid var(--line); border-bottom-width: 2px; border-radius: 6px; padding: 0 6px; line-height: 18px; }

/* 1-daraja qator: bosh sahifa, bitta modulli bo'lim, guruh sarlavhasi */
.item { position: relative; display: flex; align-items: center; gap: 10px; width: 100%; min-height: 42px; padding: 0 8px; border-radius: 12px; border: 0; background: transparent; color: var(--ink-2); text-decoration: none; font: inherit; font-weight: 650; font-size: var(--fs-b); text-align: left; cursor: pointer; flex-shrink: 0; transition: background-color .2s, color .2s; }
.item:hover { background: var(--surface-2); color: var(--ink); }
.item .lbl { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.si { --sc2: var(--sc, var(--accent)); width: 32px; height: 32px; border-radius: 10px; display: grid; place-items: center; flex-shrink: 0; color: var(--sc2); background: color-mix(in srgb, var(--sc2) 14%, transparent); transition: transform .3s var(--ease), background-color .3s, color .3s, box-shadow .3s; }
.item:hover .si { transform: scale(1.06); }
.item.on, .g.cur > .gh { color: var(--ink); }
.item.on .si, .g.cur > .gh .si { background: var(--sc2); color: #fff; box-shadow: 0 8px 18px -10px var(--sc2); }
.item.on { background: color-mix(in srgb, var(--sc, var(--accent)) 10%, transparent); font-weight: 750; }
.chev { flex-shrink: 0; color: var(--muted); transform: rotate(-90deg); transition: transform .3s var(--ease); }
.g.open > .gh .chev { transform: none; }

/* 2-daraja: guruh ichi (silliq ochiladi) */
.kids { display: grid; grid-template-rows: 0fr; transition: grid-template-rows .35s var(--ease); }
.g.open > .kids { grid-template-rows: 1fr; }
.kin { overflow: hidden; min-height: 0; display: flex; flex-direction: column; gap: 2px; margin-left: 23px; padding-left: 10px; border-left: 1.5px solid color-mix(in srgb, var(--sc) 30%, var(--line-2)); }
.g.open .kin { padding-top: 3px; padding-bottom: 6px; }
.kid { position: relative; display: flex; align-items: center; gap: 10px; min-height: 36px; padding: 0 10px; border-radius: 10px; color: var(--ink-2); text-decoration: none; font-size: calc(var(--fs-b) - 1px); font-weight: 600; transition: background-color .2s, color .2s, box-shadow .25s; }
.kid :deep(svg) { flex-shrink: 0; color: var(--muted); transition: color .2s; }
.kid .lbl { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kid:hover { background: var(--surface-2); color: var(--ink); } .kid:hover :deep(svg) { color: var(--sc, var(--accent)); }
.kid.on { background: var(--grad); color: #fff; font-weight: 700; box-shadow: 0 10px 22px -12px var(--accent); }
.kid.on :deep(svg) { color: #fff; }
.kid.on::before { content: ''; position: absolute; left: -12px; top: 50%; width: 7px; height: 7px; margin-top: -3.5px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent); }
.kid.flat { min-height: 46px; } .kid.flat .lbl { display: flex; flex-direction: column; line-height: 1.25; } .kid.flat small { font-size: 11px; color: var(--muted); font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kid.flat.on small { color: rgba(255,255,255,.8); }
.sub { font: 600 9.5px var(--font-mono); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); padding: 10px 10px 3px; white-space: nowrap; }

/* nishonchalar */
.nb { flex-shrink: 0; min-width: 22px; height: 20px; padding: 0 7px; border-radius: 99px; display: inline-grid; place-items: center; font: 800 11px/1 var(--font); font-variant-numeric: tabular-nums; letter-spacing: 0; }
.nb.bad { background: var(--danger); color: #fff; box-shadow: 0 4px 10px -4px var(--danger); }
.nb.warn { background: color-mix(in srgb, var(--warn) 18%, transparent); color: var(--warn); }
.nb.info { background: color-mix(in srgb, var(--accent) 13%, transparent); color: var(--accent); }
.kid.on .nb { background: rgba(255,255,255,.22); color: #fff; box-shadow: none; }

/* pastki qism */
.foot { display: flex; flex-direction: column; gap: 8px; padding-top: 10px; border-top: 1px solid var(--line-2); flex-shrink: 0; }
.user { display: flex; align-items: center; gap: 10px; padding: 8px; border-radius: 14px; text-decoration: none; color: var(--ink); background: var(--surface); border: 1px solid var(--line); transition: border-color .2s, box-shadow .2s; min-width: 0; }
.user:hover { border-color: color-mix(in srgb, var(--accent) 45%, var(--line)); box-shadow: var(--shadow-s); }
.user .lbl { flex: 1; min-width: 0; display: flex; flex-direction: column; line-height: 1.25; }
.user b { font-size: var(--fs-s); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.user small em { font-style: normal; font-weight: 700; color: var(--accent); }
.user small { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.uchev { color: var(--muted); transform: rotate(-90deg); flex-shrink: 0; }
.acts { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.act { text-decoration: none; display: flex; align-items: center; justify-content: center; gap: 7px; min-height: 36px; border-radius: 10px; border: 1px solid var(--line); background: transparent; color: var(--ink-2); font: inherit; font-size: var(--fs-xs); font-weight: 700; cursor: pointer; transition: color .2s, border-color .2s, background-color .2s; }
.act:hover { color: var(--ink); background: var(--surface-2); }
.act:last-child:hover { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 40%, var(--line)); }
.act.ponly { display: none; }

/* ---------- ixcham rejim (faqat ikonkalar) ---------- */
.side.rail { width: 76px; padding: 14px 10px 12px; }
.side.rail .brandrow { flex-direction: column; }
.side.rail .brandrow :deep(.bt), .side.rail .brandrow :deep(.cv) { display: none; }
.side.rail .brandrow :deep(.brand) { padding: 4px; justify-content: center; }
.side.rail .railbtn :deep(svg) { transform: rotate(-90deg); }
.side.rail .srch { justify-content: center; padding: 0; cursor: pointer; }
.side.rail :is(.srch input, .srch kbd, .lbl, .chev, .grp, .uchev, .kids) { display: none; }
.side.rail .item { justify-content: center; padding: 0; }
.side.rail .item .nb { position: absolute; top: 0; right: 0; min-width: 18px; height: 17px; padding: 0 5px; font-size: 10px; }
.side.rail .user { justify-content: center; padding: 6px; }
.side.rail .acts { grid-template-columns: 1fr; }
.side.rail .nav { margin: 0 -4px; padding: 2px 4px 8px; }

/* ================= asosiy qism ================= */
.ttl { display: flex; flex-direction: column; min-width: 0; }
.crumb { font: 700 var(--fs-xs) var(--font-mono); letter-spacing: .04em; color: var(--muted); text-decoration: none; line-height: 1.1; margin-top: 4px; }
.crumb:hover { color: var(--accent); }
.link.jn { border-color: color-mix(in srgb, var(--danger) 40%, var(--line)); color: var(--danger); background: var(--danger-tint); }
.main { flex: 1; min-width: 0; display: flex; flex-direction: column; position: relative; isolation: isolate; }
.main::before { content: ''; position: absolute; top: 0; left: 0; right: 0; height: 520px; z-index: -1; pointer-events: none; background: radial-gradient(55% 80% at 88% 0%, var(--glow), transparent 70%), radial-gradient(40% 60% at 20% 0%, color-mix(in srgb, var(--accent-2) 6%, transparent), transparent 70%); }
.link.off { gap: 7px; color: var(--danger); border-color: color-mix(in srgb, var(--danger) 45%, var(--line)); background: color-mix(in srgb, var(--danger) 8%, var(--surface)); }
.link.off i { width: 8px; height: 8px; border-radius: 50%; background: currentColor; animation: offp 1.6s ease-in-out infinite; }
.link.off b { min-width: 1.6em; padding: 0 .4em; border-radius: 99px; background: var(--danger); color: #fff; text-align: center; }
.link.off.q { color: var(--accent); border-color: color-mix(in srgb, var(--accent) 45%, var(--line)); background: var(--accent-tint); } .link.off.q b { background: var(--accent); }
@keyframes offp { 50% { opacity: .35 } }
.top { position: sticky; top: 0; z-index: 5; display: flex; align-items: center; gap: 10px; min-height: var(--topbar-h); padding: 0 var(--gutter); background: color-mix(in srgb, var(--bg) 78%, transparent); -webkit-backdrop-filter: saturate(1.4) blur(14px); backdrop-filter: saturate(1.4) blur(14px); border-bottom: 1px solid color-mix(in srgb, var(--line) 80%, transparent); }
.top h1 { margin: 0; font-family: var(--font-brand); font-size: 18px; font-weight: 600; letter-spacing: -.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sp { flex: 1; }
.link { display: inline-flex; align-items: center; gap: 6px; min-height: var(--touch); padding: 0 12px; border-radius: var(--radius); border: 1px solid var(--line); background: color-mix(in srgb, var(--surface) 80%, transparent); color: var(--ink-2); text-decoration: none; font-size: var(--fs-s); font-weight: 700; transition: border-color .2s, color .2s; white-space: nowrap; }
.link:hover { border-color: color-mix(in srgb, var(--accent) 50%, var(--line)); color: var(--ink); }
.me { display: inline-flex; border-radius: 12px; text-decoration: none; flex-shrink: 0; }
.me:hover { box-shadow: 0 0 0 3px var(--accent-tint); }
.burger { display: none; flex-shrink: 0; width: var(--touch); height: var(--touch); border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); cursor: pointer; }
.content { padding: var(--gutter); display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.tabbar { display: none; }
.scrim { display: none; }

/* noutbuk (past ekran): menyu ixchamroq, hammasi sig'adi */
@media (max-height: 820px) and (min-width: 1025px) {
  .side { padding-top: 10px; gap: 6px; } .item { min-height: 38px; } .si { width: 28px; height: 28px; border-radius: 9px; } .kid { min-height: 33px; }
  .grp { padding-top: 10px; } .srch { height: 34px; } .user { padding: 6px; } .act { min-height: 32px; }
}
@media (min-width: 1025px) and (max-width: 1360px) { .top .link .hp { display: none; } .top .link { padding: 0 10px; } }

/* planshet: ixcham menyu joyida, ☰ — to'liq menyu ustidan */
@media (min-width: 601px) and (max-width: 1024px) {
  .side { position: fixed; left: 0; top: 0; bottom: 0; z-index: 40; height: auto; }
  .side:not(.rail) { width: min(320px, 82vw); box-shadow: var(--shadow); }
  .main { margin-left: 76px; }
  .scrim { display: block; position: fixed; inset: 0; background: rgba(0,0,0,.35); z-index: 30; }
  .burger { display: grid; place-items: center; }
  .railbtn { display: none; }
  .top .link .hp { display: none; } .top .link { padding: 0 10px; }
}
/* telefon: chapdan chiqadigan menyu + pastki tab-bar */
@media (max-width: 600px) {
  .side { position: fixed; left: 0; top: 0; bottom: 0; z-index: 40; width: min(320px, 88vw); height: auto; transform: translateX(-100%); visibility: hidden; transition: transform .3s var(--ease), visibility .3s; box-shadow: var(--shadow); padding-bottom: calc(12px + env(safe-area-inset-bottom)); }
  .side.open { visibility: visible; transform: none; }
  .railbtn { display: none; }
  .scrim { display: block; position: fixed; inset: 0; background: rgba(0,0,0,.4); z-index: 30; animation: fade .25s; }
  .burger { display: grid; place-items: center; }
  .content { padding-bottom: calc(var(--gutter) + 88px + env(safe-area-inset-bottom)); }
  .hp, .top .link { display: none; }
  .act.ponly { display: flex; } .acts { grid-template-columns: repeat(4, 1fr); } .act { flex-direction: column; gap: 2px; min-height: 48px; font-size: 10.5px; }
  .item { min-height: 46px; } .kid { min-height: 42px; }
  .top { gap: 8px; } .top h1 { font-size: var(--fs-l); } .crumb { display: none; }
  .tabbar { display: flex; position: fixed; left: 0; right: 0; bottom: 0; z-index: 20; background: color-mix(in srgb, var(--surface) 82%, transparent); -webkit-backdrop-filter: saturate(1.4) blur(16px); backdrop-filter: saturate(1.4) blur(16px); border-top: 1px solid var(--line); padding: 6px 4px calc(6px + env(safe-area-inset-bottom)); }
  .tab { position: relative; flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 4px 2px; font-size: 10px; font-weight: 700; color: var(--muted); text-decoration: none; border: 0; background: transparent; font-family: inherit; }
  .tab > span { max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .tab :deep(svg) { width: 42px; height: 28px; padding: 3px 10px; border-radius: 99px; transition: background-color .25s, color .25s; }
  .tab.on { color: var(--ink); } .tab.on :deep(svg) { background: color-mix(in srgb, var(--accent) 16%, transparent); color: var(--accent); }
  .tnb { position: absolute; top: 0; left: 50%; margin-left: 6px; min-width: 17px; height: 17px; padding: 0 5px; border-radius: 99px; font-size: 10px; font-weight: 800; display: grid; place-items: center; background: var(--danger); color: #fff; }
  .tnb.warn { background: var(--warn); }
}
@keyframes fade { from { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .side, .kids, .chev, .railbtn :deep(svg), .si { transition: none; } }
</style>
