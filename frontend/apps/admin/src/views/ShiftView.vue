<script setup lang="ts">
/**
 * Smena boshqaruvi — smena menejeri ekrani (Dodo IS uslubida, bizning HR jadvali va davomati ustiga):
 * Bugun (kim keldi, kim kechikdi, kim qayerda, soatlar bo'yicha qamrov) · Jadval (hafta) · Topshirish (smena topshirish-qabul qilish) · Davomat (oy, intizom).
 * Filial: yuqoridagi tanlagich; «Barcha filiallar» bo'lsa — sahifa ichida filial tanlanadi.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, toast } from '@restopos/ui'
import { useUi } from '@/stores/ui'
import ShiftToday from '@/components/shift/ShiftToday.vue'
import ShiftWeek from '@/components/shift/ShiftWeek.vue'
import ShiftHandover from '@/components/shift/ShiftHandover.vue'
import ShiftReport from '@/components/shift/ShiftReport.vue'

type Tab = 'today' | 'week' | 'handover' | 'report'
const TABS: { v: Tab; label: string }[] = [{ v: 'today', label: 'Bugun' }, { v: 'week', label: 'Jadval' }, { v: 'handover', label: 'Topshirish' }, { v: 'report', label: 'Davomat' }]
const route = useRoute(), router = useRouter(), ui = useUi()
const meta = ref<any>(null), local = ref<number | null>(null), openHo = ref<number | null>(null)
const tab = ref<Tab>((TABS.some(t => t.v === route.query.tab) ? route.query.tab : 'today') as Tab)
const bid = computed<number | null>(() => (ui.branch ? Number(ui.branch) : local.value ?? meta.value?.branches[0]?.id ?? null))
const pickBranch = computed(() => !ui.branch && (meta.value?.branches.length ?? 0) > 1)
const wk = ref<any>(null)

async function loadMeta() { try { meta.value = await api.get('/shift/meta') } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } }
onMounted(loadMeta)
watch(tab, (v) => router.replace({ query: v === 'today' ? {} : { tab: v } }))
function openWaiting(w: any) { tab.value = 'handover'; openHo.value = null; setTimeout(() => { openHo.value = w.id }, 0) }

// ---------- joylar va smena turlari
const S = ref<any>(null), busy = ref(false)
const kindOpts = computed(() => (meta.value?.kinds ?? []).map((k: any) => ({ value: k.code, label: k.label })))
async function openSettings() {
  try { S.value = { stations: await api.get('/shift/stations', { branch_id: bid.value }), templates: JSON.parse(JSON.stringify(meta.value.settings.templates)), late: meta.value.settings.late_alert_min, absent: meta.value.settings.absent_after_min, add: null } }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function saveStation(s: any) {
  busy.value = true
  try { const r = await api[s.id ? 'put' : 'post'](s.id ? `/shift/stations/${s.id}` : '/shift/stations', { ...s, branch_id: bid.value, need: Number(s.need || 0) }); Object.assign(s, r); if (!s.id) s.id = r.id; S.value.add = null; S.value.stations = await api.get('/shift/stations', { branch_id: bid.value }); toast('Saqlandi') }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function delStation(s: any) {
  if (!confirm(`«${s.name}» o'chirilsinmi?`)) return
  try { await api.del(`/shift/stations/${s.id}`); S.value.stations = await api.get('/shift/stations', { branch_id: bid.value }) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function saveSettings() {
  busy.value = true
  try { meta.value.settings = await api.put('/shift/settings', { templates: S.value.templates, late_alert_min: Number(S.value.late || 0), absent_after_min: Number(S.value.absent || 60) }); toast('Saqlandi'); S.value = null; wk.value?.load?.() }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
</script>

<template>
  <div v-if="meta" class="sv">
    <header class="hd">
      <div class="ht"><h1>Smena boshqaruvi</h1><p>Bugun kim ishda, kim kechikdi va kim qaysi joyda; hafta jadvali; smenani topshirish-qabul qilish va davomat. Kechikkan xodim haqida rahbarga Telegram'da o'zi xabar boradi.</p></div>
    </header>
    <button v-for="w in meta.waiting" :key="w.id" type="button" class="bn" @click="openWaiting(w)">
      <span class="bi"><UiIcon name="repeat" :size="16" /></span><span class="bt"><b>{{ w.from }} sizga smenani topshirdi</b><small>{{ w.branch }} · {{ w.kind.toLowerCase() }} — ko'rib, qabul qiling</small></span>
      <span class="go">Ko'rish <UiIcon name="chevron" :size="14" style="transform: rotate(-90deg)" /></span>
    </button>
    <div v-if="pickBranch" class="brs" role="tablist" aria-label="Filial"><button v-for="b in meta.branches" :key="b.id" type="button" role="tab" :aria-selected="bid === b.id" :class="{ on: bid === b.id }" @click="local = b.id">{{ b.name }}</button></div>
    <nav class="tabs" role="tablist">
      <button v-for="t in TABS" :key="t.v" type="button" role="tab" :aria-selected="tab === t.v" :class="{ on: tab === t.v }" @click="tab = t.v">{{ t.label }}<i v-if="t.v === 'handover' && meta.waiting.length">{{ meta.waiting.length }}</i></button>
    </nav>
    <UiEmpty v-if="!bid" title="Filial yo'q" text="Avval «Filiallar» bo'limida filial qo'shing." />
    <template v-else>
      <ShiftToday v-if="tab === 'today'" :key="'t' + bid" :branch-id="bid" :meta="meta" />
      <ShiftWeek v-else-if="tab === 'week'" ref="wk" :key="'w' + bid" :branch-id="bid" :meta="meta" @settings="openSettings" />
      <ShiftHandover v-else-if="tab === 'handover'" :key="'h' + bid" :branch-id="bid" :meta="meta" :open-id="openHo" @changed="loadMeta" />
      <ShiftReport v-else :key="'r' + bid" :branch-id="bid" />
    </template>

    <UiDrawer :open="!!S" title="Joylar va smena turlari" width="560px" no-guard @close="S = null">
      <div v-if="S" class="dw">
        <div class="lb">Ish joylari <small>— «kerak» — ish vaqtida kamida necha kishi turishi</small></div>
        <div v-for="s in S.stations" :key="s.id" class="sr" :class="{ off: !s.is_active }">
          <UiInput v-model="s.name" :aria-label="`${s.name}: nomi`" />
          <UiSelect v-model="s.kind" :options="kindOpts" />
          <UiInput v-model="s.need" type="number" :aria-label="`${s.name}: kerak`" suffix="kishi" />
          <button type="button" class="ib" title="Saqlash" :aria-label="`${s.name}: saqlash`" :disabled="busy" @click="saveStation(s)"><UiIcon name="check" :size="15" /></button>
          <button type="button" class="ib" title="O'chirish" :aria-label="`${s.name}: o'chirish`" @click="delStation(s)"><UiIcon name="trash" :size="15" /></button>
        </div>
        <div v-if="S.add" class="sr">
          <UiInput v-model="S.add.name" placeholder="Masalan: Bar" aria-label="Yangi joy nomi" />
          <UiSelect v-model="S.add.kind" :options="kindOpts" />
          <UiInput v-model="S.add.need" type="number" aria-label="Kerak" suffix="kishi" />
          <button type="button" class="ib" title="Qo'shish" aria-label="Qo'shish" :disabled="busy" @click="saveStation(S.add)"><UiIcon name="check" :size="15" /></button>
          <button type="button" class="ib" title="Bekor" aria-label="Bekor" @click="S.add = null"><UiIcon name="x" :size="15" /></button>
        </div>
        <UiButton v-else size="s" variant="ghost" @click="S.add = { id: 0, name: '', kind: 'other', need: 1, is_active: true }"><UiIcon name="plus" :size="14" /> Joy qo'shish</UiButton>
        <div class="lb">Smena turlari <small>— jadvalda bir bosishda qo'yiladi</small></div>
        <div v-for="(t, i) in S.templates" :key="i" class="tr3"><UiInput v-model="t.name" :aria-label="`${i + 1}-tur nomi`" /><UiInput v-model="t.start" type="time" :aria-label="`${t.name}: boshlanadi`" /><UiInput v-model="t.end" type="time" :aria-label="`${t.name}: tugaydi`" />
          <button type="button" class="ib" title="Olib tashlash" :aria-label="`${t.name}: olib tashlash`" @click="S.templates.splice(i, 1)"><UiIcon name="x" :size="15" /></button></div>
        <UiButton v-if="S.templates.length < 8" size="s" variant="ghost" @click="S.templates.push({ name: '', start: '12:00', end: '21:00' })"><UiIcon name="plus" :size="14" /> Smena turi qo'shish</UiButton>
        <div class="two"><UiInput v-model="S.late" type="number" label="Kechikish xabari" suffix="daqiqadan keyin" hint="0 — xabar yuborilmaydi" /><UiInput v-model="S.absent" type="number" label="«Kelmadi» hisoblanadi" suffix="daqiqadan keyin" /></div>
        <UiButton variant="brand" :disabled="busy" @click="saveSettings">Smena turlari va xabarlarni saqlash</UiButton>
      </div>
    </UiDrawer>
  </div>
</template>

<style scoped>
.sv { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.bn { display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-radius: var(--radius-l); background: var(--danger-tint); border: 1px solid color-mix(in srgb, var(--danger) 40%, var(--line)); font: inherit; color: var(--ink); text-align: left; cursor: pointer; }
.bi { font-size: 1.5em; } .bt { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .bt small { color: var(--ink-2); font-size: var(--fs-s); }
.go { display: inline-flex; align-items: center; gap: 4px; font-weight: 800; font-size: var(--fs-s); color: var(--accent); white-space: nowrap; }
.brs { display: flex; gap: 6px; flex-wrap: wrap; }
.brs button { border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; padding: 8px 14px; border-radius: 999px; cursor: pointer; }
.brs button.on { background: var(--accent); border-color: var(--accent); color: #fff; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--danger); color: #fff; border-radius: 99px; padding: 1px 7px; }
.dw { display: flex; flex-direction: column; gap: 10px; }
.lb { font-size: var(--fs-s); font-weight: 800; color: var(--ink-2); margin-top: 4px; } .lb small { color: var(--muted); font-weight: 600; }
.sr { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1.2fr) minmax(0, .9fr) auto auto; gap: 6px; align-items: center; } .sr.off { opacity: .55; }
.tr3 { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) minmax(0, 1fr) auto; gap: 6px; align-items: center; }
.ib { width: 2.4em; height: 2.4em; flex-shrink: 0; border: 0; border-radius: 10px; background: transparent; color: var(--muted); cursor: pointer; display: grid; place-items: center; } .ib:hover { background: var(--surface-3); color: var(--ink); }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 6px; }
@media (max-width: 560px) { .sr { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto auto; } .sr > :nth-child(3) { grid-column: 1 / 3; grid-row: 2; } .two { grid-template-columns: 1fr; } }
</style>
