<script setup lang="ts">
/**
 * Baza ko'rinishi (v64 dan uch joyda: Standartlar bazasi /kb, Marketing bazasi /marketing, Ichki qoidalar — /values ichida):
 * bo'limlar → mavzular → hujjatlar. So'zlar `components/kb/kinds.ts` da.
 * v66 (sherik so'rovi, Dodo IS bilimlar bazasi kabi): menyu + 2 ustun — chapda bo'limlar va mavzular, o'ngda qidiruv va
 * so'nggi yangilanishlar. Standart bosilganda ICHIGA ochiladi (butun kenglikda, rasmlar katakchada), «← Orqaga» —
 * ro'yxatga, o'sha holatiga (bo'lim, mavzu, qidiruv, qayergacha aylantirilgan) qaytadi. Brauzerning «orqaga» tugmasi ham ishlaydi.
 * Xodim o'ziga tegishli standartlarni o'qiydi va «Tanishdim» deb tasdiqlaydi.
 * Rahbar bo'lim, mavzu va standartlarni o'zi yaratadi (yoki tayyor bo'limlardan boshlaydi), kim tanishganini ko'radi.
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiEmpty, UiIcon, UiToggle, toast } from '@restopos/ui'
import KbArticle from '@/components/kb/KbArticle.vue'
import KbArticleForm from '@/components/kb/KbArticleForm.vue'
import KbSpaceForm from '@/components/kb/KbSpaceForm.vue'
import { fmtDate } from '@/components/training/upload'
import { catColor } from '@/components/training/steps'
import { KINDS, type KbKind } from '@/components/kb/kinds'

const props = withDefaults(defineProps<{ kind?: KbKind; embedded?: boolean }>(), { kind: 'standards', embedded: false })
const W = computed(() => KINDS[props.kind])

type SpaceKey = number | 'all'        // 0 — bo'limsiz standartlar
const route = useRoute(), router = useRouter()
const D = ref<any>(null)
const meta = ref<any>(null)
const space = ref<SpaceKey>('all')
const picked = ref<string[]>([])
const q = ref('')
const tq = ref('')
const flt = ref<'all' | 'wait' | 'draft'>(route.query.f === 'wait' ? 'wait' : 'all')
const curId = ref<number | null>(Number(route.query.a) || null)
const vtab = ref<'rule' | 'who'>(route.query.t === 'who' ? 'who' : 'rule')

async function load() {
  D.value = await api.get('/training/kb', { kind: props.kind })
  if (D.value.can_manage && !meta.value) meta.value = await api.get('/training/meta')
}

const can = computed<boolean>(() => !!D.value?.can_manage)
const spaces = computed<any[]>(() => D.value?.spaces ?? [])
const arts = computed<any[]>(() => D.value?.articles ?? [])
const sp = computed(() => spaces.value.find(s => s.id === space.value) ?? null)
const spaceOf = (a: any) => spaces.value.find(s => s.id === a.space_id) ?? null
const inKey = (k: SpaceKey) => (k === 'all' ? arts.value : arts.value.filter(a => (k === 0 ? !a.space_id : a.space_id === k)))
const inSpace = computed(() => inKey(space.value))
const orphan = computed(() => inKey(0).length)
const needsMe = (a: any) => a.must_ack && !a.acked_at
const waitN = (a: any) => (can.value && !a.is_draft ? Math.max(0, a.audience - a.acked) : 0)
const isWait = (a: any) => needsMe(a) || waitN(a) > 0
const todo = (k: SpaceKey) => inKey(k).filter(needsMe).length
/** Tanishish holati rangi: deyarli hamma — yashil, yarmidan kam — qizil, o'rtasi — oddiy */
const ackTone = (a: any) => { const p = a.audience ? a.acked / a.audience : 1; return p >= 0.9 ? 'ok' : p < 0.5 ? 'bad' : 'mid' }
/** Xodimga faqat ichida o'ziga tegishli standart bor bo'limlar ko'rinadi */
const sideSpaces = computed(() => (can.value ? spaces.value : spaces.value.filter(s => inKey(s.id).length)))

const topicCounts = computed(() => {
  const c: Record<string, number> = {}
  for (const a of inSpace.value) { const t = a.category || ''; c[t] = (c[t] ?? 0) + 1 }
  return c
})
const allTopics = computed<string[]>(() => {
  const used = Object.keys(topicCounts.value).filter(Boolean)
  // bo'lim tanlangan bo'lsa — rahbar belgilagan tartibda (rahbarga bo'sh mavzular ham ko'rinadi), aks holda alifbo bo'yicha
  const base: string[] = sp.value ? sp.value.topics.filter((t: string) => can.value || topicCounts.value[t]) : used.sort((x, y) => x.localeCompare(y))
  return base
})
const topics = computed(() => { const s = tq.value.trim().toLowerCase(); return s ? allTopics.value.filter(t => t.toLowerCase().includes(s)) : allTopics.value })
const toggle = (t: string) => { picked.value = picked.value.includes(t) ? picked.value.filter(x => x !== t) : [...picked.value, t] }

const shown = computed(() => {
  const s = q.value.trim().toLowerCase()
  let list = inSpace.value
  // qidiruv — bo'limdagi hamma standartlar bo'yicha, tanlangan mavzudan qat'i nazar
  if (s) list = list.filter(a => a.title.toLowerCase().includes(s) || (a.body || '').toLowerCase().includes(s) || (a.category || '').toLowerCase().includes(s))
  else if (picked.value.length) list = list.filter(a => picked.value.includes(a.category || ''))
  if (flt.value === 'wait') list = list.filter(isWait)
  else if (flt.value === 'draft') list = list.filter(a => a.is_draft)
  return list
})
const nWait = computed(() => inSpace.value.filter(isWait).length)
const nDraft = computed(() => inSpace.value.filter(a => a.is_draft).length)
const cur = computed(() => arts.value.find(a => a.id === curId.value) ?? null)

const head = computed(() => {
  if (sp.value) return { icon: sp.value.icon || '📘', title: sp.value.name, desc: sp.value.description }
  if (space.value === 0) return { icon: '🗂️', title: "Bo'limsiz", desc: `Hali bo'limga joylanmagan ${W.value.many}` }
  const pub = arts.value.filter(a => !a.is_draft)
  if (can.value) {
    const aud = pub.reduce((t, a) => t + a.audience, 0), ok = pub.reduce((t, a) => t + a.acked, 0)
    return { icon: W.value.icon, title: W.value.title, desc: `${pub.length} ta ${W.value.one} · ${aud ? Math.round((100 * ok) / aud) : 0}% tanishilgan${aud - ok > 0 ? ` · ${aud - ok} ta tanishish kutilmoqda` : ''}` }
  }
  const n = pub.filter(needsMe).length
  return { icon: W.value.icon, title: W.value.title, desc: n ? `${n} ta ${W.value.one} bilan hali tanishmagansiz` : `${W.value.intro} — hammasi bilan tanishgansiz` }
})
const audText = (s: any) => {
  if (!meta.value) return ''
  if (s.everyone) return 'Barcha xodimlar'
  const r = (meta.value.roles ?? []).filter((x: any) => s.roles?.includes(x.code)).map((x: any) => x.name)
  const p = (meta.value.positions ?? []).filter((x: any) => s.positions?.includes(x.id)).map((x: any) => x.name)
  const parts = [...r, ...p]; if (s.user_ids?.length) parts.push(`${s.user_ids.length} ta xodim`)
  return parts.join(', ') || '—'
}

// ---------- standartni ochish (ichiga) va ro'yxatga qaytish
let listY = 0
const fromList = ref(false)
const baseQuery = () => {
  const query: Record<string, string> = {}
  if (typeof route.query.tab === 'string') query.tab = route.query.tab
  if (space.value !== 'all') query.space = String(space.value)
  if (flt.value !== 'all') query.f = flt.value
  return query
}
function open(a: any, t: 'rule' | 'who' = 'rule') {
  listY = window.scrollY; fromList.value = true
  router.push({ query: { ...baseQuery(), a: String(a.id), ...(t === 'who' ? { t } : {}) } })
}
function back() {
  if (fromList.value) router.back()
  else router.replace({ query: baseQuery() })
}
watch(() => [route.query.a, route.query.t], ([a, t]) => {
  const id = Number(a) || null
  const was = curId.value
  curId.value = id; vtab.value = t === 'who' ? 'who' : 'rule'
  if (id && id !== was) window.scrollTo({ top: 0 })
  if (!id && was) { fromList.value = false; nextTick(() => window.scrollTo({ top: listY })) }
})
watch(vtab, (t) => { if (curId.value && (route.query.t === 'who') !== (t === 'who')) router.replace({ query: { ...route.query, t: t === 'who' ? 'who' : undefined } }) })
watch(space, () => { picked.value = []; tq.value = ''; if (flt.value === 'draft' && !nDraft.value) flt.value = 'all' })
watch([space, flt], () => { if (!curId.value) router.replace({ query: baseQuery() }) })
onMounted(async () => {
  await load()
  const s = route.query.space
  if (s === '0' && orphan.value) space.value = 0
  else if (s && spaces.value.some(x => x.id === Number(s))) space.value = Number(s)
  if (curId.value && !cur.value) router.replace({ query: baseQuery() })     // o'chirilgan yoki ruxsat yo'q standart
})
/** Ro'yxatda oldingi / keyingi (o'sha bo'lim, mavzu va qidiruv bo'yicha) */
const idx = computed(() => shown.value.findIndex(a => a.id === curId.value))
const prev = computed(() => (idx.value > 0 ? shown.value[idx.value - 1] : null))
const next = computed(() => (idx.value >= 0 && idx.value < shown.value.length - 1 ? shown.value[idx.value + 1] : null))
function go(a: any) { router.replace({ query: { ...baseQuery(), a: String(a.id) } }) }
/** Ro'yxatda rasm va qisqa matn: birinchi rasm va birinchi qadam */
const thumb = (a: any) => (a.body || '').match(/^!\[[^\]]*\]\((\S+?)\)\s*$/m)?.[1] ?? null
const lead = (a: any) => ((a.body || '').split(/\r?\n/).map((l: string) => l.trim()).find((l: string) => l && !l.startsWith('#') && !l.startsWith('![')) || '').replace(/^\s*(\d+\s*[.)]|[-•*–—])\s*/, '').replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '$1').slice(0, 160)

// ---------- standart: yozish / tahrirlash
const artForm = ref<any>(null)
function newArticle() {
  const sid = typeof space.value === 'number' && space.value ? space.value : (W.value.orphan ? '' : spaces.value[0]?.id ?? '')
  artForm.value = { space_id: sid, category: picked.value.length === 1 ? picked.value[0] : '', everyone: true }
}
async function onArtSaved(id: number) {
  artForm.value = null
  await load()
  const a = arts.value.find(x => x.id === id)
  if (a && !inSpace.value.includes(a)) space.value = a.space_id || 0
  if (a && !shown.value.includes(a)) { q.value = ''; picked.value = []; flt.value = 'all' }
  if (a && curId.value !== id) open(a)
}
async function onArtRemoved() { artForm.value = null; await load(); if (space.value === 0 && !orphan.value) space.value = 'all'; if (curId.value) back() }
async function reload() { await load() }

// ---------- bo'lim: yaratish / tahrirlash / tartib
const spaceForm = ref<any>(null)
const spaceCounts = computed(() => {
  const c: Record<string, number> = {}
  if (spaceForm.value?.id) for (const a of inKey(spaceForm.value.id)) if (a.category) c[a.category] = (c[a.category] ?? 0) + 1
  return c
})
const spaceIdx = computed(() => spaces.value.findIndex(s => s.id === spaceForm.value?.id))
async function onSpaceSaved(id: number) { spaceForm.value = null; await load(); space.value = id }
async function onSpaceRemoved() { spaceForm.value = null; space.value = 'all'; await load() }
async function moveSpace(d: number) {
  const ids = spaces.value.map(s => s.id), i = spaceIdx.value, j = i + d
  if (i < 0 || j < 0 || j >= ids.length) return
  ;[ids[i], ids[j]] = [ids[j], ids[i]]
  try { await api.post('/training/kb/spaces/order', { ids }); await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}

// ---------- tayyor bo'limlar
const presetOpen = ref(false)
const chosen = ref<string[]>([])
const withSamples = ref(true)
const adding = ref(false)
const presets = computed<any[]>(() => D.value?.presets ?? [])
const freePresets = computed(() => presets.value.filter(p => !p.added))
function openPresets() { chosen.value = freePresets.value.map(p => p.code); withSamples.value = true; presetOpen.value = true }
const pick = (c: string) => { chosen.value = chosen.value.includes(c) ? chosen.value.filter(x => x !== c) : [...chosen.value, c] }
async function addPresets() {
  if (!chosen.value.length) { toast("Kamida bitta bo'limni tanlang", 'danger'); return }
  adding.value = true
  try {
    const r = await api.post<{ spaces: number; articles: number }>('/training/kb/presets', { codes: chosen.value, samples: withSamples.value })
    toast(r.articles ? `${r.spaces} ta bo'lim va ${r.articles} ta namunaviy ${W.value.one} (qoralama) qo'shildi` : `${r.spaces} ta bo'lim qo'shildi`)
    presetOpen.value = false; await load()
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { adding.value = false }
}
</script>

<template>
  <div v-if="D" class="kbw" :class="{ emb: embedded }">
    <!-- hali hech narsa yo'q -->
    <UiEmpty v-if="!spaces.length && !arts.length" :title="`${W.title} hali bo'sh`" :text="can ? W.emptyText : W.staffEmpty">
      <template v-if="can">
        <UiButton variant="brand" @click="openPresets()"><UiIcon name="spark" :size="15" /> Tayyor bo'limlardan boshlash</UiButton>
        <UiButton variant="ghost" @click="spaceForm = {}"><UiIcon name="plus" :size="15" /> O'zim yarataman</UiButton>
      </template>
    </UiEmpty>

    <!-- standart ichida: butun kenglikda, Dodo bazasidagi maqola kabi -->
    <div v-else-if="cur" class="art">
      <nav class="ab" aria-label="Standart">
        <button type="button" class="bk" @click="back()"><UiIcon name="chevron" :size="16" style="transform: rotate(90deg)" /> Orqaga</button>
        <span class="crumbs"><span>{{ W.title }}</span><template v-if="spaceOf(cur)"> › <span>{{ spaceOf(cur).name }}</span></template><template v-if="cur.category"> › <span>{{ cur.category }}</span></template></span>
        <span class="pn">
          <button type="button" :disabled="!prev" :title="prev ? prev.title : ''" @click="prev && go(prev)">‹ Oldingi</button>
          <button type="button" :disabled="!next" :title="next ? next.title : ''" @click="next && go(next)">Keyingi ›</button>
        </span>
      </nav>
      <div class="page">
        <KbArticle v-model:tab="vtab" :a="cur" :space="spaceOf(cur)" :can="can" :aud-text="audText(cur)" :kind="kind" full @edit="artForm = { ...cur }" @changed="reload" />
      </div>
    </div>

    <div v-else class="kb">
      <!-- bo'limlar va mavzular -->
      <aside class="side">
        <div class="sh"><b>Bo'limlar</b><button v-if="can" type="button" class="add" aria-label="Yangi bo'lim" title="Yangi bo'lim" @click="spaceForm = {}"><UiIcon name="plus" :size="15" /></button></div>
        <div class="sl">
          <button type="button" class="spc" :class="{ on: space === 'all' }" @click="space = 'all'"><span class="si"><UiIcon name="book" :size="16" /></span><b>Hammasi</b><i v-if="todo('all')" class="dot">{{ todo('all') }}</i><small v-else>{{ arts.length }}</small></button>
          <button v-for="s in sideSpaces" :key="s.id" type="button" class="spc" :class="{ on: space === s.id }" @click="space = s.id">
            <span class="si">{{ s.icon || '📘' }}</span><b>{{ s.name }}</b><i v-if="todo(s.id)" class="dot" :title="`${todo(s.id)} tasi bilan tanishmagansiz`">{{ todo(s.id) }}</i><small v-else>{{ inKey(s.id).length }}</small></button>
          <button v-if="orphan && W.orphan" type="button" class="spc" :class="{ on: space === 0 }" @click="space = 0"><span class="si"><UiIcon name="archive" :size="16" /></span><b>Bo'limsiz</b><small>{{ orphan }}</small></button>
        </div>
        <button v-if="can && freePresets.length" type="button" class="tpl" @click="openPresets()"><UiIcon name="spark" :size="14" /> Tayyor bo'limlar</button>

        <div class="sh th"><b>Mavzular</b></div>
        <p v-if="space === 'all'" class="mut">Mavzularni ko'rish uchun bo'lim tanlang.</p>
        <label v-if="space !== 'all' && allTopics.length > 6" class="tsr"><UiIcon name="search" :size="14" /><input v-model="tq" type="search" placeholder="Mavzu qidirish" aria-label="Mavzu qidirish" /></label>
        <div v-if="space !== 'all'" class="tl">
          <button v-for="t in topics" :key="t" type="button" class="tpc" :class="{ on: picked.includes(t) }" :aria-pressed="picked.includes(t)" @click="toggle(t)">
            <i :style="{ background: catColor(t) }"></i><b>{{ t }}</b><UiIcon v-if="picked.includes(t)" name="check" :size="14" /><small v-else>{{ topicCounts[t] ?? 0 }}</small></button>
          <button v-if="topicCounts['']" type="button" class="tpc" :class="{ on: picked.includes('') }" :aria-pressed="picked.includes('')" @click="toggle('')">
            <i></i><b>Mavzusiz</b><UiIcon v-if="picked.includes('')" name="check" :size="14" /><small v-else>{{ topicCounts[''] }}</small></button>
          <p v-if="!topics.length && !topicCounts['']" class="mut">{{ tq ? 'Topilmadi' : 'Hali mavzu yo\'q' }}</p>
        </div>
      </aside>

      <!-- qidiruv va standartlar ro'yxati -->
      <section class="main">
        <header class="mh">
          <span class="mi">{{ head.icon }}</span>
          <div class="mt"><h1>{{ head.title }}</h1><p v-if="head.desc">{{ head.desc }}</p></div>
          <div class="ma">
            <UiButton v-if="can && sp" size="s" variant="ghost" @click="spaceForm = { ...sp }"><UiIcon name="edit" :size="14" /> Bo'lim</UiButton>
            <UiButton v-if="can" size="s" variant="brand" @click="newArticle()"><UiIcon name="plus" :size="14" /> {{ W.One }}</UiButton>
          </div>
        </header>

        <form class="find" role="search" @submit.prevent>
          <UiIcon name="search" :size="18" /><input v-model="q" type="search" placeholder="Nimani qidiryapsiz?" :aria-label="`${W.title}dan qidirish`" />
        </form>
        <p class="fh">Qidiruv {{ space === 'all' ? 'hamma bo\'limlar' : `shu bo'limdagi hamma ${W.many}` }} bo'yicha — tanlangan mavzudan qat'i nazar.</p>

        <div class="bar">
          <b>{{ q.trim() ? 'Qidiruv natijasi' : "So'nggi yangilanishlar" }}</b><span class="cnt">{{ shown.length }} ta</span>
          <div v-if="nWait || nDraft" class="seg">
            <button type="button" :class="{ on: flt === 'all' }" @click="flt = 'all'">Hammasi</button>
            <button v-if="nWait" type="button" :class="{ on: flt === 'wait' }" @click="flt = 'wait'">Kutilmoqda <em>{{ nWait }}</em></button>
            <button v-if="can && nDraft" type="button" :class="{ on: flt === 'draft' }" @click="flt = 'draft'">Qoralama <em>{{ nDraft }}</em></button>
          </div>
        </div>
        <div v-if="picked.length && !q.trim()" class="sel">
          <button v-for="t in picked" :key="t" type="button" class="chip" :aria-label="`${t || 'Mavzusiz'} — olib tashlash`" @click="toggle(t)">{{ t || 'Mavzusiz' }} <UiIcon name="x" :size="12" /></button>
          <button type="button" class="rst" @click="picked = []">Tanlovni tozalash</button>
        </div>

        <div class="rows">
          <article v-for="x in shown" :key="x.id" class="row" :class="{ need: needsMe(x), th: thumb(x) }" tabindex="0" @click="open(x)" @keydown.enter="open(x)">
            <img v-if="thumb(x)" class="tm" :src="thumb(x)!" alt="" loading="lazy" referrerpolicy="no-referrer" @error="($event.target as HTMLImageElement).style.display = 'none'" />
            <div class="r1"><b>{{ x.title }}</b><time>{{ fmtDate(x.updated_at) }}</time></div>
            <p v-if="lead(x)" class="r0">{{ lead(x) }}</p>
            <div class="r2">
              <em :style="{ '--cc': catColor(x.category) }"><i></i>{{ x.category || 'Mavzusiz' }}</em>
              <small v-if="space === 'all' && spaceOf(x)">{{ spaceOf(x).name }}</small>
              <small class="v">v{{ x.version }}</small>
              <span v-if="x.is_draft" class="tg dr">Qoralama</span>
              <span v-else-if="needsMe(x)" class="tg nw">{{ x.prev_acked ? 'Yangilandi' : 'Yangi' }}</span>
              <button v-if="can && !x.is_draft" type="button" class="ak" :class="ackTone(x)" :title="waitN(x) ? `${waitN(x)} kishi hali tanishmagan` : 'Hamma tanishgan'" @click.stop="open(x, 'who')">{{ x.acked }}/{{ x.audience }} tanishgan</button>
              <span v-else-if="x.acked_at" class="ak ok">✓ tanishgansiz</span>
            </div>
          </article>
        </div>
        <UiEmpty v-if="!shown.length && !inSpace.length" :title="can ? `Bu bo'limda hali ${W.one} yo'q` : `Bu bo'limda sizga tegishli ${W.one} yo'q`" :text="can ? `Birinchi ${W.one}ni yozing: qisqa va aniq.` : ''">
          <UiButton v-if="can" variant="brand" @click="newArticle()"><UiIcon name="plus" :size="15" /> {{ W.One }} yozish</UiButton></UiEmpty>
        <UiEmpty v-else-if="!shown.length" title="Topilmadi" text="Boshqa so'z bilan qidiring yoki mavzu tanlovini tozalang." />
      </section>
    </div>

    <KbArticleForm v-if="can && meta" :value="artForm" :meta="meta" :spaces="spaces" :kind="kind" @close="artForm = null" @saved="onArtSaved" @removed="onArtRemoved" />
    <KbSpaceForm v-if="can" :kind="kind" :value="spaceForm" :counts="spaceCounts" :total="spaceForm?.id ? inKey(spaceForm.id).length : 0"
      :can-up="spaceIdx > 0" :can-down="spaceIdx >= 0 && spaceIdx < spaces.length - 1" @close="spaceForm = null" @saved="onSpaceSaved" @removed="onSpaceRemoved" @move="moveSpace" />

    <!-- TAYYOR BO'LIMLAR -->
    <UiDrawer :open="presetOpen" title="Tayyor bo'limlar" width="620px" no-guard @close="presetOpen = false">
      <p class="pi">{{ W.presetIntro }}</p>
      <div class="pl">
        <button v-for="p in presets" :key="p.code" type="button" class="pp" :class="{ on: chosen.includes(p.code), was: p.added }" :disabled="p.added" :aria-pressed="chosen.includes(p.code)" @click="pick(p.code)">
          <span class="pic">{{ p.icon }}</span>
          <span class="pt"><b>{{ p.name }}</b><small>{{ p.description }}</small><small class="tp2">{{ p.topics.join(' · ') }} — {{ p.samples }} ta namuna</small></span>
          <span class="pc">{{ p.added ? "Qo'shilgan" : chosen.includes(p.code) ? '✓' : '' }}</span>
        </button>
      </div>
      <div class="ps"><UiToggle v-model="withSamples" :label="`Namunaviy ${W.many} bilan`" /><small>Namunalar qoralama bo'lib qo'shiladi: xodimlar ko'rmaydi. Tahrirlab, «E'lon qilish»ni bosganingizdan keyin ko'rinadi.</small></div>
      <template #footer>
        <span style="flex: 1"></span><UiButton variant="ghost" @click="presetOpen = false">Bekor</UiButton>
        <UiButton variant="brand" :loading="adding" :disabled="!chosen.length" @click="addPresets">{{ chosen.length ? `${chosen.length} ta bo'limni qo'shish` : "Bo'lim tanlang" }}</UiButton>
      </template>
    </UiDrawer>
  </div>
</template>

<style scoped>
/* ustun kengliklari shrift o'lchamiga bog'liq (em) — TV zichligida matn bilan birga kengayadi */
.kb { font-size: var(--fs-b); display: grid; grid-template-columns: minmax(0, 16.5em) minmax(0, 1fr); gap: 14px; align-items: start; }
.side, .main, .page { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; }
/* chap ustun */
.side { position: sticky; top: 12px; padding: 6px 0 10px; }
.sh { display: flex; justify-content: space-between; align-items: center; padding: 10px 14px 6px; } .sh b { font-size: var(--fs-s); font-weight: 800; }
.th { margin-top: 6px; border-top: 1px solid var(--line-2); padding-top: 12px; }
.add { width: 30px; height: 30px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); cursor: pointer; display: grid; place-items: center; color: var(--ink); }
.add:hover { border-color: var(--accent); color: var(--accent); }
.sl, .tl { display: flex; flex-direction: column; }
.spc, .tpc { display: grid; grid-template-columns: 1.9em minmax(0, 1fr) auto; gap: 8px; align-items: center; width: 100%; padding: 9px 14px; border: 0; border-left: 3px solid transparent; background: transparent; font: inherit; text-align: left; cursor: pointer; color: var(--ink); }
.tpc { grid-template-columns: 10px minmax(0, 1fr) auto; padding: 8px 14px 8px 17px; color: var(--ink-2); }
.spc b, .tpc b { font-size: var(--fs-s); font-weight: 600; overflow-wrap: anywhere; line-height: 1.3; }
.spc small, .tpc small { color: var(--muted); font-weight: 700; font-size: var(--fs-xs); }
.spc:hover, .tpc:hover { background: var(--surface-2); }
.spc.on { background: var(--accent-tint); border-left-color: var(--accent); } .spc.on b { font-weight: 800; }
.tpc.on { background: var(--accent-tint); color: var(--ink); } .tpc.on b { font-weight: 800; } .tpc.on svg { color: var(--accent); }
.si { font-size: 1.25em; line-height: 1; text-align: center; }
.tpc i { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
.dot { font-style: normal; min-width: 1.8em; height: 1.8em; padding: 0 .5em; border-radius: 99px; background: var(--accent); color: #fff; font-size: var(--fs-xs); font-weight: 800; display: inline-grid; place-items: center; }
.tpl { display: flex; align-items: center; justify-content: center; gap: 6px; margin: 8px 14px 4px; padding: 9px 10px; width: calc(100% - 28px); border-radius: 10px; border: 1px dashed color-mix(in srgb, var(--accent) 55%, var(--line)); background: transparent; color: var(--accent); font: inherit; font-weight: 700; font-size: var(--fs-s); cursor: pointer; }
.tpl:hover { background: var(--accent-tint); }
.tsr { display: flex; align-items: center; gap: 6px; margin: 2px 14px 6px; padding: 0 10px; min-height: 34px; border-radius: 9px; border: 1px solid var(--line); color: var(--muted); }
.tsr input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-size: var(--fs-s); }
.mut { color: var(--muted); font-size: var(--fs-s); margin: 4px 14px; }
/* o'rta ustun */
.main { padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.mh { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.mi { width: 1.95em; height: 1.95em; border-radius: 14px; background: var(--accent-tint); display: grid; place-items: center; flex-shrink: 0; font-size: 1.7em; line-height: 1; }
.mt { flex: 1 1 160px; min-width: 0; } .mt h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-xl); line-height: 1.2; letter-spacing: -.02em; overflow-wrap: anywhere; } .mt p { margin: 2px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.ma { display: flex; gap: 8px; flex-wrap: wrap; }
.find { display: flex; align-items: center; gap: 10px; min-height: 48px; padding: 0 14px; border-radius: 14px; border: 1px solid var(--line); background: var(--surface-2); color: var(--muted); transition: border-color .2s, box-shadow .2s; }
.find:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); background: var(--surface); }
.find input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-size: var(--fs-b); }
.fh { margin: -6px 2px 0; font-size: var(--fs-s); color: var(--muted); line-height: 1.4; }
.bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; border-top: 1px solid var(--line-2); margin-top: 2px; padding-top: 12px; }
.bar > b { font-size: var(--fs-s); font-weight: 800; } .cnt { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.seg { margin-left: auto; display: flex; gap: 2px; padding: 3px; background: var(--surface-3); border-radius: 10px; }
.seg button { border: 0; background: transparent; padding: 5px 10px; border-radius: 8px; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); cursor: pointer; white-space: nowrap; display: inline-flex; gap: 5px; align-items: center; }
.seg button.on { background: var(--surface); color: var(--ink); box-shadow: 0 1px 3px rgba(0, 0, 0, .12); } .seg em { font-style: normal; color: var(--accent); }
.sel { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.chip { display: inline-flex; align-items: center; gap: 6px; min-height: 30px; padding: 0 10px; border-radius: 8px; border: 1px solid color-mix(in srgb, var(--accent) 45%, var(--line)); background: var(--accent-tint); color: var(--ink); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; }
.rst { margin-left: auto; border: 0; background: transparent; color: var(--muted); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; padding: 6px 2px; } .rst:hover { color: var(--ink); }
.rows { display: flex; flex-direction: column; margin: 0 -16px; }
.row { display: flex; flex-direction: column; gap: 6px; padding: 13px 16px; border-top: 1px solid var(--line-2); border-left: 3px solid transparent; cursor: pointer; outline: 0; transition: background-color .2s; }
.row:hover, .row:focus-visible { background: var(--surface-2); } .row.on { background: var(--accent-tint); border-left-color: var(--accent); }
.r1 { display: flex; align-items: baseline; gap: 10px; } .r1 b { flex: 1; min-width: 0; font-size: var(--fs-b); font-weight: 700; line-height: 1.3; overflow-wrap: anywhere; }
.row.need .r1 b { font-weight: 800; }
.r1 time { font-size: var(--fs-s); color: var(--muted); white-space: nowrap; }
.r2 { display: flex; align-items: center; gap: 6px 8px; flex-wrap: wrap; font-size: var(--fs-s); color: var(--muted); }
.r2 em { --cc: var(--muted); font-style: normal; display: inline-flex; align-items: center; gap: 5px; font-weight: 700; color: var(--ink-2); }
.r2 em i { width: 7px; height: 7px; border-radius: 50%; background: var(--cc); }
.r2 small { font-size: var(--fs-s); } .r2 .v { font-family: var(--font-mono); font-size: var(--fs-xs); }
.tg { font-size: var(--fs-xs); font-weight: 800; padding: 1px 7px; border-radius: 6px; }
.tg.nw { color: #fff; background: var(--accent); } .tg.dr { color: var(--ink-2); border: 1px dashed var(--muted); }
.ak { margin-left: auto; border: 0; background: transparent; padding: 2px 0; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--ok); white-space: nowrap; }
button.ak { cursor: pointer; } button.ak:hover { text-decoration: underline; } .ak.bad { color: var(--danger); } .ak.mid { color: var(--ink-2); }
/* ro'yxatdagi rasm va qisqa matn */
.row { position: relative; } .row.th { padding-right: calc(16px + 7.2em); min-height: 6.4em; }
.tm { position: absolute; right: 16px; top: 13px; width: 6.4em; height: 4.8em; object-fit: cover; border-radius: 10px; background: var(--surface-3); }
.r0 { margin: -2px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.4; display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; }
/* standart ichida */
.art { font-size: var(--fs-b); display: flex; flex-direction: column; gap: 12px; }
.ab { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; position: sticky; top: calc(var(--topbar-h) + 6px); z-index: 3; padding: 8px 10px; border-radius: 14px; background: color-mix(in srgb, var(--surface) 88%, transparent); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); border: 1px solid var(--line); box-shadow: var(--shadow-s); }
.bk { display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 14px 0 10px; border-radius: 10px; border: 1px solid var(--line); background: var(--surface); font: inherit; font-weight: 800; font-size: var(--fs-s); color: var(--ink); cursor: pointer; }
.bk:hover { border-color: var(--accent); color: var(--accent); }
.crumbs { flex: 1 1 200px; min-width: 0; color: var(--muted); font-size: var(--fs-s); font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .crumbs span:last-child { color: var(--ink-2); }
.pn { display: flex; gap: 6px; } .pn button { min-height: 40px; padding: 0 12px; border-radius: 10px; border: 1px solid var(--line); background: var(--surface); font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); cursor: pointer; }
.pn button:hover:not(:disabled) { border-color: var(--accent); color: var(--ink); } .pn button:disabled { opacity: .4; cursor: default; }
.page { padding: clamp(18px, 3vw, 44px) clamp(18px, 5vw, 72px); }
/* tayyor bo'limlar */
.pi { margin: 0; color: var(--ink-2); font-size: var(--fs-s); line-height: 1.5; }
.pl { display: flex; flex-direction: column; gap: 8px; }
.pp { display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 10px 12px; border-radius: 14px; border: 1px solid var(--line); background: var(--surface); font: inherit; text-align: left; cursor: pointer; color: var(--ink); }
.pp.on { border-color: var(--accent); background: var(--accent-tint); } .pp.was { opacity: .55; cursor: default; }
.pic { width: 40px; height: 40px; border-radius: 12px; background: var(--surface-2); display: grid; place-items: center; font-size: 22px; }
.pt { display: flex; flex-direction: column; gap: 1px; min-width: 0; } .pt b { font-size: var(--fs-s); } .pt small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; } .pt .tp2 { color: var(--ink-2); }
.pc { font-size: var(--fs-s); font-weight: 800; color: var(--accent); min-width: 18px; text-align: right; white-space: nowrap; }
.ps { display: flex; flex-direction: column; gap: 4px; padding: 12px; border-radius: 12px; background: var(--surface-2); border: 1px solid var(--line-2); } .ps small { font-size: var(--fs-s); color: var(--muted); line-height: 1.4; }

@media (max-width: 1100px) { .kb { grid-template-columns: minmax(0, 15em) minmax(0, 1fr); } }
@media (max-width: 720px) {
  .kb { grid-template-columns: minmax(0, 1fr); }
  .side { position: static; padding: 4px 0 8px; }
  .sh { padding: 8px 12px 4px; } .th { margin-top: 4px; padding-top: 8px; }
  .sl, .tl { flex-direction: row; overflow-x: auto; gap: 6px; padding: 4px 12px; scrollbar-width: none; } .sl::-webkit-scrollbar, .tl::-webkit-scrollbar { display: none; }
  .spc, .tpc { width: auto; flex-shrink: 0; display: inline-flex; gap: 6px; border: 1px solid var(--line); border-radius: 99px; padding: 7px 12px; min-height: 38px; }
  .spc b, .tpc b { white-space: nowrap; }
  .spc.on, .tpc.on { border-color: var(--accent); }
  .tpl { margin: 6px 12px 2px; width: calc(100% - 24px); } .tsr { margin: 2px 12px 4px; } .mut { margin: 4px 12px; }
  .main { padding: 12px; } .rows { margin: 0 -12px; } .row { padding: 12px; } .row.th { padding-right: calc(12px + 5.6em); } .tm { right: 12px; top: 12px; width: 5em; height: 3.8em; }
  .pn button { padding: 0 10px; } .crumbs { display: none; } .ab { top: calc(var(--topbar-h) + 4px); }
  .page { padding: 16px 14px; }
  .seg { margin-left: 0; }
}
</style>
