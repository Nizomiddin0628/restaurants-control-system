<script setup lang="ts">
/**
 * Chek-listlar — kundalik nazorat markazi.
 *   Xodim: bugungi chek-listlarim (katta kartalar) → bajarish ekrani.
 *   Rahbar: «Nazorat» — bugungi bajarilish, 7 kunlik dinamika, filiallar kesimi, jonli ro'yxat, diqqat talab qiladiganlar,
 *           so'nggi foto-hisobotlar; «Tarix»; «Shablonlar» — bandlar, jadval, kim bajaradi, tayyor shablonlar.
 * Chek-listlar Kanban doskaga tushmaydi; muammodan vazifa ochilsa — o'sha «Vazifalar»da kuzatiladi.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiSelect, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { useUi } from '@/stores/ui'
import ClTemplateForm from '@/components/checklists/ClTemplateForm.vue'
import { STATUS, dayLong, dayShort, pctTone, type ClStatus } from '@/components/checklists/cl'

type Tab = 'control' | 'mine' | 'history' | 'templates'
const route = useRoute(), router = useRouter(), auth = useAuth(), ui = useUi()
const H = ref<any>(null)
const tab = ref<Tab>((route.query.tab as Tab) || 'control')
const can = computed(() => H.value?.can ?? {})

async function load() {
  H.value = await api.get('/checklists/home', ui.branch ? { branch_id: ui.branch } : {})
  if (!can.value.monitor) tab.value = 'mine'
  else if (tab.value === 'templates' && !can.value.manage) tab.value = 'control'
}
onMounted(async () => { await load(); if (tab.value === 'history') loadHistory(); if (tab.value === 'templates') loadMeta() })
watch(() => ui.branch, () => { load(); if (tab.value === 'history') loadHistory() })
watch(tab, (v) => { router.replace({ query: v === 'control' ? {} : { tab: v } }); if (v === 'history') loadHistory(); if (v === 'templates') loadMeta() })

const open = (id: number) => router.push(`/checklists/${id}`)
const st = (s: string) => STATUS[s as ClStatus] ?? STATUS.todo
const k = computed(() => H.value?.kpi ?? {})
const trendMax = 100
const todayBar = computed(() => {
  const x = k.value, n = x.runs || 1
  return [['done', x.completed - x.late_done], ['late_done', x.late_done], ['progress', x.progress], ['todo', x.todo], ['overdue', x.overdue]]
    .filter(([, v]) => (v as number) > 0).map(([key, v]) => ({ key: key as ClStatus, v: v as number, w: (100 * (v as number)) / n }))
})
const nextUp = computed(() => (H.value?.mine ?? []).filter((r: any) => !r.completed_at))

// ---------- tarix
const hist = ref<any[] | null>(null)
const hDays = ref(7)
const hTpl = ref<string | number>('')
async function loadHistory() {
  hist.value = null
  hist.value = await api.get('/checklists/history', { days: hDays.value, ...(ui.branch ? { branch_id: ui.branch } : {}), ...(hTpl.value ? { template_id: hTpl.value } : {}) })
}
watch([hDays, hTpl], loadHistory)
const histDays = computed(() => {
  const g: { date: string; rows: any[]; pct: number }[] = []
  for (const r of hist.value ?? []) { let d = g.find(x => x.date === r.date); if (!d) g.push((d = { date: r.date, rows: [], pct: 0 })); d.rows.push(r) }
  for (const d of g) { const t = d.rows.reduce((a, r) => a + r.total, 0), dn = d.rows.reduce((a, r) => a + r.done, 0); d.pct = t ? Math.round((100 * dn) / t) : 0 }
  return g
})
const tplOpts = computed(() => [{ value: '', label: 'Barcha chek-listlar' }, ...(H.value?.templates ?? []).map((t: any) => ({ value: t.id, label: t.name }))])

// ---------- shablonlar
const meta = ref<any>(null)
const stds = ref<{ id: number; title: string }[]>([])
async function loadMeta() {
  if (meta.value || !can.value.manage) return
  meta.value = await api.get('/checklists/meta')
  if (auth.hasModule('training')) { try { stds.value = (await api.get<any>('/training/kb')).articles.filter((a: any) => !a.is_draft).map((a: any) => ({ id: a.id, title: a.title })) } catch { /* bilimlar bazasisiz ham ishlaydi */ } }
}
const form = ref<any>(null)
async function editTpl(t?: any) { await loadMeta(); form.value = t ? { id: t.id } : {} }
async function onSaved() { form.value = null; await load() }
const presetOpen = ref(false)
const chosen = ref<string[]>([])
const adding = ref(false)
function openPresets() { chosen.value = (H.value.presets ?? []).filter((p: any) => !p.added).map((p: any) => p.code); presetOpen.value = true }
const pick = (c: string) => { chosen.value = chosen.value.includes(c) ? chosen.value.filter(x => x !== c) : [...chosen.value, c] }
async function addPresets() {
  adding.value = true
  try { const r = await api.post<{ added: number }>('/checklists/presets', { codes: chosen.value }); toast(`${r.added} ta chek-list qo'shildi — bugundan filiallarda chiqadi`); presetOpen.value = false; await load(); tab.value = 'templates' }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { adding.value = false }
}
</script>

<template>
  <div v-if="H" class="cl">
    <header class="hd">
      <div class="ht"><h1>{{ can.monitor ? 'Chek-listlar' : 'Bugungi chek-listlarim' }}</h1><p>{{ dayLong(H.today) }}<template v-if="can.monitor"> · ochilish, yopilish, tozalik va sifat nazorati filiallar bo'yicha</template></p></div>
      <div v-if="can.manage" class="ha">
        <UiButton v-if="(H.presets ?? []).some((p: any) => !p.added)" variant="ghost" @click="openPresets"><UiIcon name="spark" :size="15" /> Tayyor shablonlar</UiButton>
        <UiButton variant="brand" @click="editTpl()"><UiIcon name="plus" :size="15" /> Chek-list</UiButton>
      </div>
    </header>

    <!-- hali shablon yo'q -->
    <UiEmpty v-if="!H.has_templates" title="Hali chek-list yo'q"
      :text="can.manage ? 'Chek-list — har kuni takrorlanadigan ishlar ro\'yxati: ochilish, yopilish, tozalik, sifat. Xodim telefonda galochka qo\'yadi, kerak joyda rasm yuklaydi, siz esa filiallar bo\'yicha bajarilishini ko\'rasiz. Tayyor shablonlardan boshlash eng tez yo\'l.' : 'Rahbar chek-list qo\'shsa, shu yerda har kuni chiqadi.'">
      <template v-if="can.manage"><UiButton variant="brand" @click="openPresets"><UiIcon name="spark" :size="15" /> Tayyor shablonlardan boshlash</UiButton><UiButton variant="ghost" @click="editTpl()"><UiIcon name="plus" :size="15" /> O'zim tuzaman</UiButton></template>
    </UiEmpty>

    <template v-else>
      <nav v-if="can.monitor" class="tabs" role="tablist">
        <button :class="{ on: tab === 'control' }" @click="tab = 'control'">Nazorat</button>
        <button v-if="H.mine.length" :class="{ on: tab === 'mine' }" @click="tab = 'mine'">Mening chek-listlarim <i v-if="nextUp.length">{{ nextUp.length }}</i></button>
        <button :class="{ on: tab === 'history' }" @click="tab = 'history'">Tarix</button>
        <button v-if="can.manage" :class="{ on: tab === 'templates' }" @click="tab = 'templates'">Shablonlar <i>{{ H.templates?.length }}</i></button>
      </nav>

      <!-- ============ NAZORAT ============ -->
      <template v-if="tab === 'control' && can.monitor">
        <section class="kpi">
          <div class="k"><span class="kl">Bajarilish darajasi</span><b :class="pctTone(k.percent)">{{ k.percent ?? '—' }}<small v-if="k.percent != null">%</small></b><small>bugungi bandlar</small></div>
          <div class="k"><span class="kl">Bajarilgan chek-listlar</span><b>{{ k.completed }}<small>/{{ k.runs }}</small></b><small>{{ k.late_done ? `${k.late_done} tasi kechikib` : 'hammasi vaqtida' }}</small></div>
          <div class="k" :class="{ bad: k.overdue }"><span class="kl">Kechikkan</span><b>{{ k.overdue }}</b><small>muddati o'tdi, tugallanmagan</small></div>
          <div class="k" :class="{ warn: k.problems }"><span class="kl">Muammolar</span><b>{{ k.problems }}</b><small>bugun belgilangan</small></div>
        </section>

        <div class="g3">
          <section class="card wide">
            <h2>Bajarilish dinamikasi <small>oxirgi 7 kun, bandlar ulushi</small></h2>
            <div class="trend" role="img" :aria-label="'7 kunlik bajarilish: ' + H.trend.map((d: any) => `${dayShort(d.date)} ${d.percent ?? 0}%`).join(', ')">
              <div v-for="(d, i) in H.trend" :key="d.date" class="tb" :class="{ now: i === H.trend.length - 1 }">
                <span class="tv">{{ d.percent == null ? '—' : d.percent + '%' }}</span>
                <span class="tt"><i :class="pctTone(d.percent)" :style="{ height: ((d.percent ?? 0) / trendMax) * 100 + '%' }"></i></span>
                <small>{{ i === H.trend.length - 1 ? 'bugun' : dayShort(d.date) }}</small>
              </div>
            </div>
          </section>
          <section class="card">
            <h2>Bugun holati <small>{{ k.runs }} ta chek-list</small></h2>
            <div class="stack"><i v-for="s in todayBar" :key="s.key" :class="s.key" :style="{ width: s.w + '%' }"></i></div>
            <ul class="lg"><li v-for="s in todayBar" :key="s.key"><i :class="s.key"></i>{{ st(s.key).label }} <b>{{ s.v }}</b></li></ul>
          </section>
          <section class="card">
            <h2>Diqqat talab qiladi</h2>
            <p v-if="!H.attention.length" class="ok-t"><UiIcon name="check" :size="16" /> Hammasi joyida — kechikkan chek-list ham, takrorlanayotgan muammo ham yo'q.</p>
            <button v-for="(a, i) in H.attention" :key="i" type="button" class="at" :class="a.tone" @click="a.run_id ? open(a.run_id) : a.branch_id ? ui.setBranch(a.branch_id) : null">
              <i></i><span>{{ a.text }}</span></button>
          </section>
        </div>

        <div class="g2">
          <section class="card">
            <h2>Bugungi chek-listlar <small>jonli</small></h2>
            <button v-for="r in H.runs" :key="r.id" type="button" class="rr" @click="open(r.id)">
              <span class="ri">{{ r.icon }}</span>
              <span class="rn"><b>{{ r.name }}</b><small>{{ r.branch?.name }} · {{ r.due }} gacha<template v-if="r.completed_by"> · {{ r.completed_by }}</template></small></span>
              <span class="rp"><span class="bar"><i :class="r.status" :style="{ width: r.percent + '%' }"></i></span><small>{{ r.done }}/{{ r.total }}</small></span>
              <UiChip :tone="st(r.status).tone">{{ st(r.status).label }}</UiChip>
            </button>
            <p v-if="!H.runs.length" class="mut">Bugun chek-list yo'q.</p>
          </section>
          <section class="card">
            <h2>Filiallar kesimida <small>oxirgi 7 kun</small></h2>
            <button v-for="b in H.by_branch" :key="b.id" type="button" class="br" @click="ui.setBranch(b.id)">
              <span class="bn"><b>{{ b.name }}</b><small>bugun {{ b.today_done }}/{{ b.today_total }} bajarildi<template v-if="b.overdue"> · <em>{{ b.overdue }} kechikkan</em></template></small></span>
              <span class="bp" :class="pctTone(b.percent)"><b>{{ b.percent }}%</b></span>
              <span class="bar full"><i :class="pctTone(b.percent)" :style="{ width: b.percent + '%' }"></i></span>
            </button>
            <p v-if="ui.branch" class="mut">Bitta filial ko'rsatilmoqda. <a href="#" @click.prevent="ui.setBranch(null)">Barcha filiallar</a></p>
          </section>
        </div>

        <section class="card">
          <h2>So'nggi foto-hisobotlar</h2>
          <div v-if="H.photos.length" class="pg">
            <button v-for="p in H.photos" :key="p.id" type="button" class="pf" :title="`${p.run} · ${p.text}`" @click="open(p.run_id)">
              <video v-if="p.kind === 'video'" :src="p.url" preload="metadata" muted playsinline></video><img v-else :src="p.url" :alt="p.text" loading="lazy" />
              <span><b>{{ p.branch }}</b>{{ p.text }}</span>
            </button>
          </div>
          <p v-else class="mut">Hali rasm yuklanmagan. 📷 belgili bandlar rasm bilan tasdiqlanadi — rasmlar shu yerda chiqadi.</p>
        </section>
      </template>

      <!-- ============ MENING CHEK-LISTLARIM ============ -->
      <template v-if="tab === 'mine'">
        <div v-if="H.mine.length" class="mine">
          <button v-for="r in H.mine" :key="r.id" type="button" class="mc" :class="r.status" @click="open(r.id)">
            <span class="mh"><span class="ri">{{ r.icon }}</span><span class="rn"><b>{{ r.name }}</b><small :class="{ late: r.status === 'overdue' }">⏰ {{ r.due }} gacha<template v-if="H.branches.length > 1"> · {{ r.branch?.name }}</template></small></span>
              <UiChip :tone="st(r.status).tone">{{ st(r.status).label }}</UiChip></span>
            <span class="mp"><span class="bar"><i :class="r.status" :style="{ width: r.percent + '%' }"></i></span><b>{{ r.done }}/{{ r.total }}</b><small>{{ r.percent }}%</small></span>
            <span class="go">{{ r.completed_at ? 'Ko\'rish' : r.done ? 'Davom ettirish' : 'Bajarishni boshlash' }} <UiIcon name="chevron" :size="14" style="transform: rotate(-90deg)" /></span>
          </button>
        </div>
        <UiEmpty v-else title="Bugun sizga chek-list yo'q" text="Rahbar sizning lavozimingizga chek-list biriktirsa, shu yerda har kuni chiqadi." />
      </template>

      <!-- ============ TARIX ============ -->
      <template v-if="tab === 'history'">
        <div class="hf">
          <div class="seg"><button v-for="d in [7, 14, 30]" :key="d" type="button" :class="{ on: hDays === d }" @click="hDays = d">{{ d }} kun</button></div>
          <UiSelect v-model="hTpl" :options="tplOpts" />
        </div>
        <p v-if="hist === null" class="mut">Yuklanmoqda…</p>
        <section v-for="d in histDays" :key="d.date" class="card">
          <h2>{{ dayLong(d.date) }} <small :class="pctTone(d.pct)">{{ d.pct }}% bajarilgan</small></h2>
          <button v-for="r in d.rows" :key="r.id" type="button" class="rr" @click="open(r.id)">
            <span class="ri">{{ r.icon }}</span>
            <span class="rn"><b>{{ r.name }}</b><small>{{ r.branch?.name }} · {{ r.due }} gacha<template v-if="r.completed"> · tugatildi {{ r.completed }}</template><template v-if="r.problems"> · <em>{{ r.problems }} muammo</em></template></small></span>
            <span class="rp"><span class="bar"><i :class="r.status" :style="{ width: r.percent + '%' }"></i></span><small>{{ r.percent }}%</small></span>
            <UiChip :tone="st(r.status).tone">{{ st(r.status).label }}</UiChip>
          </button>
        </section>
        <UiEmpty v-if="hist && !hist.length" title="Bu davrda chek-list yo'q" />
      </template>

      <!-- ============ SHABLONLAR ============ -->
      <template v-if="tab === 'templates' && can.manage">
        <div class="tg">
          <button v-for="t in H.templates" :key="t.id" type="button" class="tc" @click="editTpl(t)">
            <span class="mh"><span class="ri">{{ t.icon }}</span><span class="rn"><b>{{ t.name }}</b><small>{{ t.schedule }}</small></span><UiIcon name="edit" :size="15" /></span>
            <span class="tm"><span>👥 {{ t.who }}</span><span>☑️ {{ t.items_count }} ta band<template v-if="t.photos"> · 📷 {{ t.photos }}</template></span>
              <span>🏬 {{ t.branch_ids.length ? `${t.branch_ids.length} ta filial` : 'Barcha filiallar' }}</span><span v-if="t.responsible">👁 Nazorat: {{ t.responsible }}</span></span>
          </button>
          <button type="button" class="tc add" @click="editTpl()"><UiIcon name="plus" :size="20" /><b>Yangi chek-list</b><small>bandlar, jadval va kim bajarishini belgilang</small></button>
        </div>
      </template>
    </template>

    <ClTemplateForm v-if="can.manage" :value="form" :meta="meta" :standards="stds" @close="form = null" @saved="onSaved" />

    <UiDrawer :open="presetOpen" title="Tayyor shablonlar" width="600px" no-guard @close="presetOpen = false">
      <p class="pi">Restoranlarda eng ko'p ishlatiladigan chek-listlar. Qo'shgach bandlari, vaqti va kim bajarishini o'zingizga moslab o'zgartirasiz.</p>
      <button v-for="p in H.presets" :key="p.code" type="button" class="pp" :class="{ on: chosen.includes(p.code), was: p.added }" :disabled="p.added" :aria-pressed="chosen.includes(p.code)" @click="pick(p.code)">
        <span class="ri">{{ p.icon }}</span><span class="rn"><b>{{ p.name }}</b><small>{{ p.description }} · {{ p.items }} ta band · {{ p.due }} gacha</small></span>
        <span class="pc">{{ p.added ? "Qo'shilgan" : chosen.includes(p.code) ? '✓' : '' }}</span>
      </button>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="presetOpen = false">Bekor</UiButton>
        <UiButton variant="brand" :loading="adding" :disabled="!chosen.length" @click="addPresets">{{ chosen.length ? `${chosen.length} ta qo'shish` : 'Tanlang' }}</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.cl { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 260px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; } .ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; }
.ha { display: flex; gap: 8px; flex-wrap: wrap; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; gap: 6px; align-items: center; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--accent); color: #fff; border-radius: 99px; padding: 1px 7px; }
/* ko'rsatkichlar */
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12em), 1fr)); gap: 10px; }
@media (max-width: 600px) { .kpi { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .k { padding: 12px; } .k b { font-size: var(--fs-2xl); } }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.kl { font-size: var(--fs-s); color: var(--ink-2); font-weight: 700; }
.k b { font: 700 var(--fs-3xl)/1.1 var(--font-display); letter-spacing: -.02em; } .k b small { font-size: .5em; color: var(--muted); margin-left: 2px; }
.k > small { font-size: var(--fs-s); color: var(--muted); }
.k.bad b { color: var(--danger); } .k.warn b { color: var(--warn); }
.ok { color: var(--ok); } .low { color: var(--danger); } .mid { color: var(--ink); }
.g3 { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr) minmax(0, 1fr); gap: 14px; align-items: stretch; }
.g2 { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr); gap: 14px; align-items: start; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 14px 16px; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.card h2 { margin: 0 0 4px; font-size: var(--fs-l); font-weight: 800; letter-spacing: -.01em; display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; } .card h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; }
.mut { margin: 0; color: var(--muted); font-size: var(--fs-s); } .mut a { color: var(--accent); font-weight: 700; }
/* 7 kun */
.trend { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; align-items: end; min-height: 11em; flex: 1; }
.tb { display: flex; flex-direction: column; align-items: center; gap: 4px; height: 100%; min-height: 11em; }
.tv { font-size: var(--fs-s); font-weight: 800; } .tb small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .tb.now small { color: var(--accent); }
.tt { flex: 1; width: 100%; max-width: 3.6em; border-radius: 10px; background: var(--surface-3); display: flex; align-items: flex-end; overflow: hidden; }
.tt i { display: block; width: 100%; border-radius: 10px; background: var(--accent); transition: height .8s cubic-bezier(.2, .8, .2, 1); }
.tt i.ok { background: var(--ok); } .tt i.low { background: var(--danger); } .tt i.mid { background: var(--accent); }
/* bugun holati */
.stack { display: flex; height: 14px; border-radius: 7px; overflow: hidden; background: var(--surface-3); gap: 2px; }
.stack i, .lg i { display: block; background: var(--muted); } .stack i { height: 100%; }
.done { --c: var(--ok); } .late_done { --c: var(--warn); } .overdue { --c: var(--danger); } .progress { --c: var(--accent); } .todo { --c: var(--line); }
.stack i.done, .lg i.done { background: var(--ok); } .stack i.late_done, .lg i.late_done { background: var(--warn); } .stack i.overdue, .lg i.overdue { background: var(--danger); }
.stack i.progress, .lg i.progress { background: var(--accent); } .stack i.todo, .lg i.todo { background: color-mix(in srgb, var(--muted) 45%, var(--surface-3)); }
.lg { list-style: none; margin: 4px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; font-size: var(--fs-s); color: var(--ink-2); }
.lg li { display: flex; align-items: center; gap: 8px; } .lg li i { width: 10px; height: 10px; border-radius: 3px; flex-shrink: 0; } .lg b { margin-left: auto; color: var(--ink); }
/* diqqat */
.at { display: flex; gap: 10px; align-items: flex-start; width: 100%; padding: 9px 10px; border-radius: 12px; border: 0; background: var(--surface-2); font: inherit; font-size: var(--fs-s); text-align: left; color: var(--ink); cursor: pointer; line-height: 1.4; }
.at i { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; margin-top: .45em; background: var(--info); } .at.bad i { background: var(--danger); } .at.warn i { background: var(--warn); }
.at:hover { background: var(--surface-3); }
.ok-t { margin: 0; display: flex; gap: 8px; align-items: flex-start; color: var(--ok); font-size: var(--fs-s); line-height: 1.45; }
/* ro'yxatlar */
.rr, .br { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 4px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; text-align: left; color: var(--ink); cursor: pointer; }
.rr:hover, .br:hover { background: var(--surface-2); }
.ri { width: 2.1em; height: 2.1em; border-radius: 11px; background: var(--surface-2); display: grid; place-items: center; flex-shrink: 0; font-size: 1.15em; line-height: 1; }
.rn { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .rn b { overflow-wrap: anywhere; font-size: var(--fs-b); } .rn small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; } .rn em { color: var(--danger); font-style: normal; font-weight: 700; } .rn .late { color: var(--danger); font-weight: 700; }
.rp { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; width: 6em; flex-shrink: 0; } .rp small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.bar { display: block; width: 100%; height: 7px; border-radius: 4px; background: var(--surface-3); overflow: hidden; }
.bar i { display: block; height: 100%; border-radius: inherit; background: var(--accent); }
.bar i.done, .bar i.ok { background: var(--ok); } .bar i.late_done { background: var(--warn); } .bar i.overdue, .bar i.low { background: var(--danger); }
.br { flex-wrap: wrap; row-gap: 6px; } .bn { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .bn small { font-size: var(--fs-s); color: var(--muted); } .bn em { color: var(--danger); font-style: normal; font-weight: 700; }
.bp b { font: 700 var(--fs-xl)/1 var(--font-display); } .bar.full { flex-basis: 100%; }
/* foto */
.pg { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 9.5em), 1fr)); gap: 10px; }
.pf { position: relative; aspect-ratio: 4 / 3; border-radius: 14px; overflow: hidden; border: 0; padding: 0; background: var(--surface-3); cursor: pointer; }
.pf img, .pf video { width: 100%; height: 100%; object-fit: cover; display: block; transition: transform .4s; } .pf:hover img { transform: scale(1.04); }
.pf span { position: absolute; inset: auto 0 0 0; padding: 18px 8px 6px; background: linear-gradient(transparent, rgba(0, 0, 0, .72)); color: #fff; font-size: var(--fs-xs); text-align: left; line-height: 1.3; display: flex; flex-direction: column; }
/* mening chek-listlarim */
.mine { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 22em), 1fr)); gap: 12px; }
.mc, .tc { display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); font: inherit; text-align: left; color: var(--ink); cursor: pointer; transition: transform .25s cubic-bezier(.2, .8, .2, 1), border-color .25s; }
.mc:hover, .tc:hover { transform: translateY(-2px); border-color: var(--accent); }
.mc.overdue { border-color: color-mix(in srgb, var(--danger) 50%, var(--line)); } .mc.done, .mc.late_done { opacity: .85; }
.mh { display: flex; align-items: center; gap: 12px; }
.mp { display: flex; align-items: center; gap: 10px; } .mp .bar { flex: 1; height: 10px; border-radius: 5px; } .mp small { color: var(--muted); font-weight: 700; font-size: var(--fs-s); }
.go { align-self: stretch; display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 46px; border-radius: 12px; background: var(--accent); color: #fff; font-weight: 800; font-size: var(--fs-b); }
.mc.done .go, .mc.late_done .go { background: var(--surface-2); color: var(--ink-2); }
/* tarix */
.hf { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; } .hf > :last-child { flex: 0 1 20em; min-width: 12em; }
.seg { display: flex; gap: 4px; padding: 4px; background: var(--surface-3); border-radius: 12px; }
.seg button { min-height: 36px; padding: 0 14px; border: 0; border-radius: 9px; background: transparent; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; white-space: nowrap; }
.seg button.on { background: var(--surface); color: var(--ink); box-shadow: 0 1px 3px rgba(0, 0, 0, .12); }
/* shablonlar */
.tg { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 22em), 1fr)); gap: 12px; }
.tm { display: flex; flex-direction: column; gap: 4px; font-size: var(--fs-s); color: var(--ink-2); }
.tc.add { align-items: center; justify-content: center; text-align: center; border-style: dashed; color: var(--accent); gap: 6px; min-height: 9em; box-shadow: none; } .tc.add small { color: var(--muted); font-size: var(--fs-s); }
/* tayyor shablonlar */
.pi { margin: 0; color: var(--ink-2); font-size: var(--fs-s); line-height: 1.5; }
.pp { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 12px; border-radius: 14px; border: 1px solid var(--line); background: var(--surface); font: inherit; text-align: left; cursor: pointer; color: var(--ink); }
.pp.on { border-color: var(--accent); background: var(--accent-tint); } .pp.was { opacity: .55; cursor: default; }
.pc { font-size: var(--fs-s); font-weight: 800; color: var(--accent); white-space: nowrap; }
@media (max-width: 1280px) { .g3 { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .g3 .wide { grid-column: 1 / -1; } }
@media (max-width: 1024px) { .g2 { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 640px) {
  .g3 { grid-template-columns: minmax(0, 1fr); }
  .rr { flex-wrap: wrap; row-gap: 6px; } .rr .rp { order: 3; flex-basis: calc(100% - 3em); width: auto; margin-left: 3em; align-items: stretch; } .rr .rp small { align-self: flex-end; }
  .trend { gap: 4px; } .tv { font-size: var(--fs-xs); }
}
</style>
