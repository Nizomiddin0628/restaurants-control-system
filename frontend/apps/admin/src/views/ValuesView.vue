<script setup lang="ts">
/**
 * Kompaniya qadriyatlari (v64, sherik so'rovi): har kompaniyaning ichki qonun-qoidalari bitta joyda.
 *   • Qadriyatlar — missiya, vizyon, qadriyatlar kartalari («shunday qilamiz / qilmaymiz»), madaniyat;
 *   • Ichki qoidalar — korporativ kodeks, ichki mehnat tartibi, rag'bat va javobgarlik … (baza ko'rinishi, «Tanishdim» bilan);
 *   • Hujjatlar xaritasi (rahbarga) — kompaniyaning 12 ta asosiy hujjati qayerda yuritiladi va qanchasi tayyor.
 * Rahbar (training.manage) hammasini tahrirlaydi; bo'sh bo'lsa — «Namuna bilan boshlash».
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiEmpty, UiIcon, UiInput, toast } from '@restopos/ui'
import KbView from '@/views/KbView.vue'
import { fmtDate } from '@/components/training/upload'

type Tab = 'values' | 'rules' | 'map'
type Card = { icon: string; title: string; text: string; do: string[]; dont: string[] }
const route = useRoute(), router = useRouter()
const D = ref<any>(null)
const tab = ref<Tab>(['rules', 'map'].includes(String(route.query.tab)) ? (route.query.tab as Tab) : 'values')
const can = computed<boolean>(() => !!D.value?.can_manage)
const C = computed<any>(() => D.value?.culture ?? {})
const lines = computed<string[]>(() => String(C.value.culture || '').split('\n').map(x => x.trim()).filter(Boolean))
const rules = computed<any[]>(() => (D.value?.rules?.articles ?? []).filter((a: any) => !a.is_draft))
const todo = computed(() => rules.value.filter(a => a.must_ack && !a.acked_at).length)
const mine = computed(() => rules.value.filter(a => a.must_ack))
const map = computed<any[]>(() => D.value?.map ?? [])
const mapOk = computed(() => map.value.filter(m => m.tone === 'ok').length)
const TABS = computed(() => [
  { v: 'values' as Tab, label: 'Qadriyatlar' },
  { v: 'rules' as Tab, label: 'Ichki qoidalar', n: todo.value },
  ...(can.value ? [{ v: 'map' as Tab, label: 'Hujjatlar xaritasi' }] : []),
])

async function load() { D.value = await api.get('/training/values') }
watch(tab, (t) => { router.replace({ query: t === 'values' ? {} : { ...(t === 'rules' && route.query.space ? { space: route.query.space } : {}), tab: t } }) })
watch(() => route.query.tab, (t) => { if (t && t !== tab.value && ['values', 'rules', 'map'].includes(String(t))) tab.value = t as Tab })
onMounted(load)

// ---------- namuna bilan boshlash
const starting = ref(false)
async function start() {
  starting.value = true
  try {
    const r = await api.post<any>('/training/values/template')
    toast(r.articles ? `Namuna qo'yildi va ${r.articles} ta ichki qoida qoralama bo'lib qo'shildi — o'zingizga moslang` : "Namuna qo'yildi — o'zingizga moslang")
    await load()
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { starting.value = false }
}

// ---------- tahrirlash
const F = ref<any>(null)
const saving = ref(false)
function edit() {
  const c = C.value
  F.value = { slogan: c.slogan || '', mission: c.mission || '', vision: c.vision || '', culture: c.culture || '',
    values: (c.values?.length ? c.values : [{ icon: '', title: '', text: '', do: [], dont: [] }]).map((v: Card) => ({ ...v, doT: (v.do || []).join('\n'), dontT: (v.dont || []).join('\n') })) }
}
const addCard = () => F.value.values.push({ icon: '⭐', title: '', text: '', doT: '', dontT: '' })
function moveCard(i: number, d: number) { const a = F.value.values, j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]] }
const split = (t: string) => String(t || '').split('\n').map(x => x.trim()).filter(Boolean)
async function save() {
  const f = F.value
  if (!f.mission.trim() && !f.values.some((v: any) => v.title.trim())) { toast('Missiya yoki kamida bitta qadriyatni yozing', 'danger'); return }
  saving.value = true
  try {
    await api.put('/training/values', { slogan: f.slogan, mission: f.mission, vision: f.vision, culture: f.culture,
      values: f.values.filter((v: any) => v.title.trim()).map((v: any) => ({ icon: v.icon || '', title: v.title, text: v.text || '', do: split(v.doT), dont: split(v.dontT) })) })
    toast('Saqlandi'); F.value = null; await load()
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { saving.value = false }
}
</script>

<template>
  <div class="vw">
    <template v-if="D">
      <!-- tepada: shior, missiya, vizyon -->
      <section class="hero" :class="{ blank: !C.filled }">
        <div class="hl">
          <span class="eb">🧭 Kompaniya qadriyatlari</span>
          <h1>{{ C.slogan || 'Biz kimmiz va nima uchun ishlaymiz' }}</h1>
          <div v-if="C.filled" class="mv">
            <div><span class="mk">🎯 Missiya</span><p>{{ C.mission || '—' }}</p></div>
            <div><span class="mk">🔭 Vizyon</span><p>{{ C.vision || '—' }}</p></div>
          </div>
          <p v-else class="hp">Har kompaniyaning ichki qonunlari bo'ladi: missiya, qadriyatlar, korporativ kodeks, ichki mehnat tartibi. Ular shu yerda bitta joyda saqlanadi va har xodim «Tanishdim» deb tasdiqlaydi.</p>
        </div>
        <div class="ha">
          <template v-if="can">
            <UiButton v-if="C.filled" size="s" variant="secondary" @click="edit()"><UiIcon name="edit" :size="14" /> Tahrirlash</UiButton>
            <small v-if="C.updated_at" class="up">Yangilangan: {{ fmtDate(C.updated_at) }}{{ C.updated_by ? ` · ${C.updated_by}` : '' }}</small>
          </template>
          <button v-if="mine.length" type="button" class="ack" :class="{ todo }" @click="tab = 'rules'">
            <b>{{ todo ? `${todo} ta qoida` : '✓ Hammasi' }}</b><small>{{ todo ? 'bilan hali tanishmagansiz' : `${mine.length} ta ichki qoida bilan tanishgansiz` }}</small>
          </button>
        </div>
      </section>

      <nav class="tabs" role="tablist">
        <button v-for="t in TABS" :key="t.v" type="button" role="tab" :aria-selected="tab === t.v" :class="{ on: tab === t.v }" @click="tab = t.v">{{ t.label }}<i v-if="t.n">{{ t.n }}</i></button>
      </nav>

      <!-- QADRIYATLAR -->
      <template v-if="tab === 'values'">
        <UiEmpty v-if="!C.filled" :title="can ? 'Qadriyatlar hali yozilmagan' : 'Rahbar qadriyatlarni hali yozmagan'"
          :text="can ? 'Namuna bilan boshlang: missiya, vizyon, 6 ta qadriyat va ichki qoidalarning tayyor bo\'limlari qo\'shiladi. Keyin o\'zingizga moslaysiz.' : 'Yozilgach shu yerda chiqadi.'">
          <template v-if="can">
            <UiButton variant="brand" :loading="starting" @click="start()"><UiIcon name="spark" :size="15" /> Namuna bilan boshlash</UiButton>
            <UiButton variant="ghost" @click="edit()"><UiIcon name="edit" :size="15" /> O'zim yozaman</UiButton>
          </template>
        </UiEmpty>
        <template v-else>
          <div class="cards">
            <article v-for="(v, i) in C.values" :key="i" class="vc">
              <header><span class="vi">{{ v.icon || '⭐' }}</span><h2>{{ v.title }}</h2></header>
              <p v-if="v.text" class="vt">{{ v.text }}</p>
              <ul v-if="v.do?.length" class="ls yes"><li v-for="(x, k) in v.do" :key="k">{{ x }}</li></ul>
              <ul v-if="v.dont?.length" class="ls no"><li v-for="(x, k) in v.dont" :key="k">{{ x }}</li></ul>
            </article>
          </div>
          <section v-if="lines.length" class="cul">
            <h2>Madaniyatimiz — qanday ishlaymiz</h2>
            <ol><li v-for="(x, k) in lines" :key="k">{{ x }}</li></ol>
          </section>
        </template>
      </template>

      <!-- ICHKI QOIDALAR (baza ko'rinishi) -->
      <KbView v-else-if="tab === 'rules'" kind="values" embedded />

      <!-- HUJJATLAR XARITASI -->
      <section v-else class="map">
        <header class="mh">
          <div><h2>Kompaniyaning 12 ta asosiy hujjati</h2>
            <p>Tavsiya etilgan tartib: avval falsafa va qadriyatlar, keyin korporativ kodeks va ichki mehnat tartibi, so'ng standartlar, nazorat, o'qitish va rag'bat tizimi. Har biri RestoPOS'ning qaysi bo'limida yuritilishi ko'rsatilgan.</p></div>
          <div class="pr"><b>{{ mapOk }}/{{ map.length }}</b><small>tayyor</small><span class="bar"><i :style="{ width: `${map.length ? (100 * mapOk) / map.length : 0}%` }"></i></span></div>
        </header>
        <RouterLink v-for="m in map" :key="m.n" :to="m.route" class="mr">
          <span class="nn">{{ m.n }}</span>
          <span class="mt"><b>{{ m.title }}</b><small>{{ m.desc }}</small></span>
          <span class="st" :class="m.tone">{{ m.label }}</span>
          <UiIcon name="chevron" :size="15" class="go" />
        </RouterLink>
      </section>
    </template>

    <!-- TAHRIRLASH -->
    <UiDrawer :open="!!F" title="Kompaniya qadriyatlari" width="760px" @close="F = null">
      <div v-if="F" class="ed">
        <UiInput v-model="F.slogan" label="Shior (bir jumla)" placeholder="Masalan: Milliy ta'm — zamonaviy xizmat" />
        <label class="ta"><span>🎯 Missiya — nima uchun ishlaymiz</span><textarea v-model="F.mission" rows="3" placeholder="Har bir mehmonga…"></textarea></label>
        <label class="ta"><span>🔭 Vizyon — qayerga intilamiz</span><textarea v-model="F.vision" rows="2" placeholder="Shahrimizdagi eng…"></textarea></label>
        <div class="sh"><b>Qadriyatlar</b><small>Har qadriyat: nomi, qisqa izohi va amalda qanday ko'rinishi — «shunday qilamiz» va «shunday qilmaymiz» (har qator — bitta misol).</small></div>
        <div v-for="(v, i) in F.values" :key="i" class="ve">
          <div class="vr">
            <input v-model="v.icon" class="em" maxlength="4" aria-label="Belgi (emoji)" />
            <input v-model="v.title" class="tt" placeholder="Qadriyat nomi" aria-label="Qadriyat nomi" />
            <button type="button" :disabled="i === 0" aria-label="Yuqoriga" title="Yuqoriga" @click="moveCard(i, -1)">↑</button>
            <button type="button" :disabled="i === F.values.length - 1" aria-label="Pastga" title="Pastga" @click="moveCard(i, 1)">↓</button>
            <button type="button" aria-label="O'chirish" title="O'chirish" @click="F.values.splice(i, 1)"><UiIcon name="x" :size="14" /></button>
          </div>
          <textarea v-model="v.text" rows="2" placeholder="Qisqa izoh: bu qadriyat bizda nimani anglatadi" aria-label="Izoh"></textarea>
          <div class="dd">
            <label><span class="okl">✓ Shunday qilamiz</span><textarea v-model="v.doT" rows="3" placeholder="Har qatorda bitta misol"></textarea></label>
            <label><span class="nol">✕ Shunday qilmaymiz</span><textarea v-model="v.dontT" rows="3" placeholder="Har qatorda bitta misol"></textarea></label>
          </div>
        </div>
        <button type="button" class="addv" @click="addCard()"><UiIcon name="plus" :size="15" /> Qadriyat qo'shish</button>
        <label class="ta"><span>Madaniyat — qanday ishlaymiz (har qator — bitta band)</span><textarea v-model="F.culture" rows="5"></textarea></label>
      </div>
      <template #footer>
        <span style="flex: 1"></span><UiButton variant="ghost" @click="F = null">Bekor</UiButton>
        <UiButton variant="brand" :loading="saving" @click="save()">Saqlash</UiButton>
      </template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.vw { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
/* tepada */
.hero { display: flex; gap: 16px; align-items: flex-start; flex-wrap: wrap; padding: 22px 24px; border-radius: var(--radius-l); background: var(--grad); color: #fff; box-shadow: var(--shadow-s); }
.hero.blank { background: var(--surface); color: var(--ink); border: 1px solid var(--line); }
.hl { flex: 1 1 26em; min-width: 0; display: flex; flex-direction: column; gap: 10px; }
.eb { font-size: var(--fs-xs); font-weight: 800; letter-spacing: .08em; text-transform: uppercase; opacity: .85; }
.hero h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); line-height: 1.2; letter-spacing: -.02em; overflow-wrap: anywhere; }
.mv { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 18em), 1fr)); gap: 12px; }
.mv > div { background: rgba(255, 255, 255, .14); border-radius: 14px; padding: 12px 14px; }
.mk { font-size: var(--fs-xs); font-weight: 800; text-transform: uppercase; letter-spacing: .06em; opacity: .9; }
.mv p { margin: 4px 0 0; font-size: var(--fs-b); line-height: 1.45; font-weight: 600; }
.hp { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.5; max-width: 52em; }
.ha { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; margin-left: auto; }
.up { font-size: var(--fs-xs); opacity: .8; }
.ack { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; padding: 10px 14px; border-radius: 12px; border: 1px solid rgba(255, 255, 255, .35); background: rgba(255, 255, 255, .12); color: inherit; font: inherit; cursor: pointer; text-align: left; }
.hero.blank .ack { border-color: var(--line); background: var(--surface-2); }
.ack b { font-size: var(--fs-b); } .ack small { font-size: var(--fs-xs); opacity: .85; }
.ack.todo { background: #fff; color: var(--danger); border-color: #fff; }
/* tablar */
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--danger); color: #fff; border-radius: 99px; padding: 1px 7px; }
/* qadriyatlar */
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 19em), 1fr)); gap: 14px; }
.vc { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 16px 18px; display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.vc header { display: flex; align-items: center; gap: 10px; }
.vi { width: 2.2em; height: 2.2em; border-radius: 12px; background: var(--accent-tint); display: grid; place-items: center; font-size: 1.35em; flex-shrink: 0; }
.vc h2 { margin: 0; font-family: var(--font-display); font-size: var(--fs-l); line-height: 1.25; overflow-wrap: anywhere; }
.vt { margin: 0; color: var(--ink-2); font-size: var(--fs-s); line-height: 1.5; }
.ls { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 5px; }
.ls li { position: relative; padding-left: 1.5em; font-size: var(--fs-s); line-height: 1.4; }
.ls li::before { position: absolute; left: 0; top: 0; font-weight: 800; }
.ls.yes li::before { content: '✓'; color: var(--ok); } .ls.no li::before { content: '✕'; color: var(--danger); }
.ls.no li { color: var(--ink-2); }
.cul { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); padding: 16px 18px; }
.cul h2 { margin: 0 0 8px; font-size: var(--fs-b); font-weight: 800; }
.cul ol { margin: 0; padding-left: 1.4em; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22em), 1fr)); gap: 6px 24px; }
.cul li { font-size: var(--fs-s); line-height: 1.45; }
/* xarita */
.map { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); overflow: hidden; }
.mh { display: flex; gap: 16px; align-items: flex-start; flex-wrap: wrap; padding: 16px 18px; border-bottom: 1px solid var(--line-2); }
.mh > div:first-child { flex: 1 1 24em; min-width: 0; }
.mh h2 { margin: 0; font-size: var(--fs-l); font-family: var(--font-display); } .mh p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 56em; }
.pr { display: grid; grid-template-columns: auto auto; gap: 2px 8px; align-items: baseline; min-width: 10em; }
.pr b { font-size: var(--fs-xl); font-family: var(--font-display); } .pr small { color: var(--muted); font-size: var(--fs-s); }
.bar { grid-column: 1 / -1; height: 6px; border-radius: 99px; background: var(--surface-3); overflow: hidden; } .bar i { display: block; height: 100%; background: var(--grad); border-radius: 99px; }
.mr { display: grid; grid-template-columns: 2.2em minmax(0, 1fr) auto auto; gap: 12px; align-items: center; padding: 12px 18px; border-top: 1px solid var(--line-2); color: var(--ink); text-decoration: none; }
.mr:first-of-type { border-top: 0; } .mr:hover { background: var(--surface-2); }
.nn { width: 2em; height: 2em; border-radius: 10px; background: var(--surface-3); display: grid; place-items: center; font-weight: 800; font-size: var(--fs-s); }
.mt { display: flex; flex-direction: column; min-width: 0; } .mt b { font-size: var(--fs-b); } .mt small { color: var(--muted); font-size: var(--fs-s); }
.st { font-size: var(--fs-xs); font-weight: 800; padding: 3px 10px; border-radius: 99px; white-space: nowrap; }
.st.ok { background: var(--ok-tint); color: var(--ok); } .st.part { background: var(--warn-tint); color: var(--warn-ink); } .st.empty { background: var(--surface-3); color: var(--muted); }
.go { color: var(--muted); transform: rotate(-90deg); }
/* tahrirlash */
.ed { display: flex; flex-direction: column; gap: 14px; }
.ta { display: flex; flex-direction: column; gap: 6px; } .ta span, .dd span { font-size: var(--fs-s); font-weight: 700; }
.ed textarea, .ve input { width: 100%; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); color: var(--ink); font: inherit; font-size: var(--fs-s); padding: 9px 11px; resize: vertical; }
.ed textarea:focus, .ve input:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.sh { display: flex; flex-direction: column; gap: 2px; margin-top: 4px; } .sh b { font-size: var(--fs-b); } .sh small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.ve { border: 1px solid var(--line); border-radius: 14px; padding: 12px; display: flex; flex-direction: column; gap: 8px; background: var(--surface-2); }
.vr { display: grid; grid-template-columns: 3.2em minmax(0, 1fr) repeat(3, 2.4em); gap: 6px; align-items: center; }
.vr .em { text-align: center; font-size: 1.15em; padding: 6px 4px; } .vr .tt { font-weight: 700; }
.vr button { height: 2.4em; border: 1px solid var(--line); border-radius: 9px; background: var(--surface); color: var(--ink); cursor: pointer; font: inherit; display: grid; place-items: center; }
.vr button:disabled { opacity: .4; cursor: default; }
.dd { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15em), 1fr)); gap: 8px; } .dd label { display: flex; flex-direction: column; gap: 4px; }
.okl { color: var(--ok); } .nol { color: var(--danger); }
.addv { display: flex; align-items: center; justify-content: center; gap: 6px; padding: 10px; border-radius: 12px; border: 1px dashed color-mix(in srgb, var(--accent) 55%, var(--line)); background: transparent; color: var(--accent); font: inherit; font-weight: 700; cursor: pointer; }
.addv:hover { background: var(--accent-tint); }
@media (max-width: 700px) {
  .hero { padding: 18px 16px; } .ha { align-items: stretch; width: 100%; margin-left: 0; } .ack { width: 100%; }
  .mr { grid-template-columns: 2.2em minmax(0, 1fr) auto; padding: 12px 14px; } .mr .go { display: none; }
  .mr .st { grid-column: 2 / -1; justify-self: start; }
}
</style>
