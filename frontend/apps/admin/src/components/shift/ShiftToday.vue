<script setup lang="ts">
/**
 * Bugungi smena — smena menejerining asosiy ekrani:
 * ko'rsatkichlar, joylar bo'yicha vaqt chizig'i (reja ↔ haqiqat, kechikish, tanaffus, hozirgi vaqt chizig'i),
 * soatlar bo'yicha odamlar va buyurtmalar, joylar qamrovi, chaqirsa bo'ladigan xodimlar. 30 soniyada o'zi yangilanadi.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, money, toast } from '@restopos/ui'
import { hm } from '@/utils/dt'
import { KIND, KIND_ORDER, STATUS, dur } from './sh'

const props = defineProps<{ branchId: number; meta: any }>()
const B = ref<any>(null), sel = ref<any>(null), busy = ref(false), absentOpen = ref(false), subOpen = ref(false)
const can = computed(() => props.meta?.can?.manage)
const k = computed(() => B.value?.kpi ?? {})
const T0 = 7, T1 = 24
const dayStart = computed(() => (B.value ? new Date(B.value.day_start).getTime() : Date.now()))
const pct = (v: string | number | Date) => Math.max(0, Math.min(100, ((new Date(v).getTime() - dayStart.value) / 3.6e6 - T0) / (T1 - T0) * 100))
const nowPct = computed(() => (B.value ? pct(B.value.now) : 0))
const ticks = [8, 10, 12, 14, 16, 18, 20, 22]
const groups = computed(() => {
  const g: Record<string, { key: string; title: string; icon: string; st: any; rows: any[] }> = {}
  for (const p of B.value?.people ?? []) {
    const key = p.station ? `s${p.station.id}` : `k${p.kind}`
    const st = p.station ? (B.value.stations as any[]).find((s: any) => s.id === p.station.id) : null
    g[key] ??= { key, title: p.station?.name ?? KIND[p.kind]?.label ?? 'Boshqa', icon: KIND[st?.kind ?? p.kind]?.icon ?? '📌', st, rows: [] }
    g[key].rows.push(p)
  }
  const ord = (x: any) => { const s = x.st; return s ? KIND_ORDER.indexOf(s.kind) * 100 + (B.value.stations as any[]).indexOf(s) : 900 }
  return Object.values(g).sort((a, b) => ord(a) - ord(b))
})
const hmax = computed(() => Math.max(1, ...(B.value?.hours ?? []).map((h: any) => Math.max(h.planned, h.fact ?? 0))))
const omax = computed(() => Math.max(1, ...(B.value?.hours ?? []).map((h: any) => h.orders ?? 0)))
const hasOrders = computed(() => (B.value?.hours ?? []).some((h: any) => h.orders != null))
const line = computed(() => (B.value?.hours ?? []).map((h: any, i: number, a: any[]) => h.orders == null ? null : `${(i + 0.5) * (100 / a.length)},${40 - (h.orders / omax.value) * 36}`).filter(Boolean).join(' '))
const freeFor = computed(() => (B.value?.free ?? []).slice().sort((a: any, b: any) => Number(b.kind === sel.value?.kind) - Number(a.kind === sel.value?.kind)))

async function load() { try { B.value = await api.get('/shift/board', { branch_id: props.branchId }); if (sel.value) sel.value = B.value.people.find((p: any) => p.id === sel.value.id) ?? null } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } }
let timer: any = null
onMounted(() => { load(); timer = setInterval(() => { if (document.visibilityState === 'visible') load() }, 30000) })
onBeforeUnmount(() => clearInterval(timer))
watch(() => props.branchId, load)

function open(p: any) { sel.value = p; absentOpen.value = false; subOpen.value = false }
async function act(path: string, body?: any, msg?: string) {
  busy.value = true
  try { await api.post(`/shift/people/${sel.value.id}/${path}`, body); if (msg) toast(msg); absentOpen.value = false; subOpen.value = false; await load() }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function replace(f: any) { busy.value = true; try { await api.post(`/shift/people/${sel.value.id}/replace`, { by_employee_id: f.id, reason: 'noshow' }); toast(`${f.name} chaqirildi`); subOpen.value = false; await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false } }
const lateTxt = (p: any) => (p.status === 'late' ? `${p.late_min} daq kechikmoqda` : p.late_min ? `${p.late_min} daq kechikdi` : '')
defineExpose({ load })
</script>

<template>
  <div v-if="B" class="st">
    <section class="kpi">
      <div class="k hero"><span class="kl">Hozir ishda</span><b>{{ k.working }}<small> / {{ k.planned }}</small></b><small>{{ k.on_break ? `${k.on_break} kishi tanaffusda` : 'rejadagilardan' }}</small></div>
      <div class="k" :class="{ bad: k.late }"><span class="kl">Kechikkanlar</span><b>{{ k.late }}</b><small>{{ k.late ? 'bugun' : 'hamma o\'z vaqtida' }}</small></div>
      <div class="k" :class="{ bad: k.absent }"><span class="kl">Kelmadi</span><b>{{ k.absent }}</b><small>{{ k.absent ? 'o\'rniga odam kerakmi?' : 'yo\'q' }}</small></div>
      <div class="k"><span class="kl">Ish soati</span><b>{{ String(k.fact_hours).replace('.', ',') }}<small> / {{ String(k.plan_hours).replace('.', ',') }}</small></b><small>ishlandi / rejada</small></div>
      <div v-if="k.sales != null" class="k"><span class="kl">Savdo bugun</span><b>{{ money(k.sales) }}</b><small>{{ k.orders }} ta chek</small></div>
      <div v-if="k.per_hour" class="k"><span class="kl">1 ish soatiga</span><b>{{ money(k.per_hour) }}</b><small>so'm savdo (unumdorlik)</small></div>
    </section>

    <div class="lay">
      <section class="card tl">
        <h2>Bugungi smena <small>chiziq — reja, to'q rang — haqiqatda ishlagan vaqt</small></h2>
        <UiEmpty v-if="!B.people.length" title="Bugun bu filialda smena rejalashtirilmagan" text="«Jadval» tabida xodimlarga smena qo'ying — shu yerda kim keldi, kim kechikdi ko'rinadi." />
        <template v-else>
          <div class="tr hd"><span></span><div class="tk"><i v-for="h in ticks" :key="h" :style="{ left: ((h - T0) / (T1 - T0) * 100) + '%' }">{{ h }}:00</i></div></div>
          <div v-for="g in groups" :key="g.key" class="grp">
            <div class="gh"><span>{{ g.icon }} {{ g.title }}</span><small v-if="g.st">hozir {{ g.st.now }}<template v-if="g.st.need"> · kerak {{ g.st.need }}</template></small>
              <UiChip v-if="g.st?.tone === 'bad'" tone="danger">odam yetmayapti</UiChip></div>
            <button v-for="p in g.rows" :key="p.id" type="button" class="tr row" :class="p.status" @click="open(p)">
              <span class="nm"><b>{{ p.name }}</b><small>{{ p.position }}<template v-if="p.plan"> · {{ hm(p.plan.start) }}–{{ hm(p.plan.end) }}</template></small>
                <span class="sc"><UiChip :tone="STATUS[p.status]?.tone">{{ STATUS[p.status]?.label }}</UiChip><em v-if="lateTxt(p)">{{ lateTxt(p) }}</em><em v-if="p.covers">{{ p.covers }} o'rniga</em></span></span>
              <span class="track">
                <i v-if="p.plan" class="pl" :style="{ left: pct(p.plan.start) + '%', width: (pct(p.plan.end) - pct(p.plan.start)) + '%' }"></i>
                <i v-if="p.plan && p.in && p.late_min" class="lg" :style="{ left: pct(p.plan.start) + '%', width: (pct(p.in) - pct(p.plan.start)) + '%' }"></i>
                <i v-if="p.plan && p.status === 'late'" class="lg" :style="{ left: pct(p.plan.start) + '%', width: (nowPct - pct(p.plan.start)) + '%' }"></i>
                <i v-for="(s, i) in p.spans" :key="'s' + i" class="ac" :style="{ left: pct(s.in) + '%', width: (pct(s.out ?? B.now) - pct(s.in)) + '%' }"></i>
                <i v-for="(b, i) in p.breaks" :key="'b' + i" class="bk" :style="{ left: pct(b.start) + '%', width: Math.max(0.6, pct(b.end ?? B.now) - pct(b.start)) + '%' }"></i>
                <i class="now" :style="{ left: nowPct + '%' }"></i>
              </span>
            </button>
          </div>
          <p class="lg2"><span><i class="pl"></i> reja</span><span><i class="ac"></i> ishladi</span><span><i class="lg"></i> kechikish</span><span><i class="bk"></i> tanaffus</span><span><i class="nw"></i> hozir</span></p>
        </template>
      </section>

      <aside class="sd">
        <section class="card">
          <h2>Soatlar bo'yicha <small>odamlar{{ hasOrders ? ' va buyurtmalar' : '' }}</small></h2>
          <div class="hc">
            <div class="bars"><span v-for="h in B.hours" :key="h.hour" class="hb" :title="`${h.hour}:00 — rejada ${h.planned}, ishda ${h.fact ?? '—'}${h.orders != null ? ', buyurtma ' + h.orders : ''}`">
              <i class="p" :style="{ height: (h.planned / hmax * 100) + '%' }"></i><i v-if="h.fact != null" class="f" :style="{ height: (h.fact / hmax * 100) + '%' }"></i></span></div>
            <svg v-if="hasOrders" class="ol" viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><polyline :points="line" /></svg>
          </div>
          <div class="hx"><span>{{ B.hours[0]?.hour }}:00</span><span>15:00</span><span>23:00</span></div>
          <p class="lg2"><span><i class="p"></i> rejada</span><span><i class="f"></i> ishda</span><span v-if="hasOrders"><i class="o"></i> buyurtmalar</span></p>
        </section>
        <section class="card">
          <h2>Joylar <small>hozir / kerak</small></h2>
          <div v-for="s in B.stations" :key="s.id" class="cv" :class="s.tone"><span>{{ KIND[s.kind]?.icon }} {{ s.name }}</span><b>{{ s.now }}<small v-if="s.need"> / {{ s.need }}</small></b></div>
        </section>
        <section v-if="B.last_handover" class="card ho">
          <h2>Oxirgi topshirish</h2>
          <p><b>{{ B.last_handover.kind_label }}</b> · {{ B.last_handover.from }} → {{ B.last_handover.to }}<br /><small>{{ B.last_handover.sent_at ? hm(B.last_handover.sent_at) : '' }} · {{ B.last_handover.status_label }}<template v-if="B.last_handover.problems"> · {{ B.last_handover.problems }} ta muammo</template></small></p>
        </section>
      </aside>
    </div>

    <UiDrawer :open="!!sel" :title="sel?.name ?? ''" width="500px" no-guard @close="sel = null">
      <div v-if="sel" class="dw">
        <div class="sth"><UiChip :tone="STATUS[sel.status]?.tone">{{ STATUS[sel.status]?.label }}</UiChip><span>{{ sel.position }}</span><a v-if="sel.phone" :href="`tel:${sel.phone}`" class="tel"><UiIcon name="headset" :size="14" /> {{ sel.phone }}</a></div>
        <dl class="pp">
          <div><dt>Reja</dt><dd>{{ sel.plan ? `${hm(sel.plan.start)}–${hm(sel.plan.end)}` : 'rejada yo\'q' }}</dd></div>
          <div><dt>Keldi</dt><dd>{{ sel.in ? hm(sel.in) : '—' }}<small v-if="sel.late_min">{{ lateTxt(sel) }}</small></dd></div>
          <div><dt>Ketdi</dt><dd>{{ sel.out ? hm(sel.out) : '—' }}</dd></div>
          <div><dt>Ishladi</dt><dd>{{ dur(sel.worked_min) }}</dd></div>
          <div v-if="sel.breaks.length"><dt>Tanaffus</dt><dd>{{ sel.breaks.map((b: any) => `${hm(b.start)}–${b.end ? hm(b.end) : 'hozir'}`).join(', ') }}</dd></div>
          <div v-if="sel.absence_label"><dt>Sabab</dt><dd>{{ sel.absence_label }}</dd></div>
        </dl>
        <template v-if="can">
          <div class="lb">Joyi</div>
          <div class="chips"><button v-for="s in B.stations" :key="s.id" type="button" :class="{ on: sel.station?.id === s.id }" :disabled="busy" @click="act('station', { station_id: s.id }, `${sel.name} → ${s.name}`)">{{ s.name }}</button></div>
          <div class="acts">
            <UiButton v-if="['soon', 'later', 'late', 'absent', 'left'].includes(sel.status)" variant="brand" :disabled="busy" @click="act('in', undefined, 'Keldi deb belgilandi')"><UiIcon name="check" :size="15" /> Keldi</UiButton>
            <UiButton v-if="sel.status === 'work'" variant="secondary" :disabled="busy" @click="act('break', undefined, 'Tanaffus boshlandi')">☕ Tanaffusga</UiButton>
            <UiButton v-if="sel.status === 'break'" variant="brand" :disabled="busy" @click="act('break', undefined, 'Tanaffus tugadi')">Tanaffusdan qaytdi</UiButton>
            <UiButton v-if="sel.status === 'work' || sel.status === 'break'" variant="ghost" :disabled="busy" @click="act('out', undefined, 'Ketdi deb belgilandi')"><UiIcon name="logout" :size="15" /> Ketdi</UiButton>
            <UiButton v-if="['late', 'soon', 'later'].includes(sel.status) || (sel.status === 'absent' && !sel.absence)" variant="ghost" :disabled="busy" @click="absentOpen = !absentOpen">Kelmadi</UiButton>
            <UiButton v-if="sel.status === 'absent' && sel.absence" variant="ghost" :disabled="busy" @click="act('present', undefined, 'Sabab olib tashlandi')">Sababni olib tashlash</UiButton>
            <UiButton v-if="['late', 'absent'].includes(sel.status)" variant="ghost" :disabled="busy" @click="subOpen = !subOpen"><UiIcon name="users" :size="15" /> O'rniga chaqirish</UiButton>
          </div>
          <div v-if="absentOpen" class="chips"><span class="lb">Sababi:</span><button v-for="r in meta.absence" :key="r.code" type="button" :disabled="busy" @click="act('absent', { reason: r.code }, 'Belgilandi')">{{ r.label }}</button></div>
          <div v-if="subOpen" class="sub">
            <div class="lb">Bugun ishlamayotganlar — kim chiqsin?</div>
            <p v-if="!freeFor.length" class="mt">Bu filialda bugun bo'sh xodim yo'q.</p>
            <button v-for="f in freeFor" :key="f.id" type="button" class="fb" :disabled="busy" @click="replace(f)"><span><b>{{ f.name }}</b><small>{{ f.position }}<template v-if="f.kind === sel.kind"> · shu ishni biladi</template></small></span><UiIcon name="plus" :size="15" /></button>
          </div>
        </template>
      </div>
    </UiDrawer>
  </div>
</template>

<style scoped>
.st { display: flex; flex-direction: column; gap: 14px; }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; } .k b small { font-size: .55em; color: var(--muted); font-weight: 700; }
.k > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero > small, .k.hero b small { color: rgba(255, 255, 255, .85); }
.k.bad b { color: var(--danger); }
.lay { display: grid; grid-template-columns: minmax(0, 1fr) minmax(16em, 21em); gap: 14px; align-items: start; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; display: flex; flex-direction: column; padding-bottom: 10px; }
.card h2 { margin: 0; padding: 12px 16px 8px; font-size: var(--fs-l); font-weight: 800; display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; } .card h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; }
.tr { display: grid; grid-template-columns: minmax(11em, 15em) minmax(0, 1fr); gap: 12px; align-items: center; padding: 6px 16px; }
.tr.hd { padding-top: 0; padding-bottom: 2px; }
.tk { position: relative; height: 1.4em; } .tk i { position: absolute; transform: translateX(-50%); font-style: normal; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; white-space: nowrap; }
.grp { border-top: 1px solid var(--line-2); padding: 4px 0; }
.gh { display: flex; align-items: center; gap: 8px; padding: 6px 16px 2px; font-size: var(--fs-s); font-weight: 800; flex-wrap: wrap; } .gh small { color: var(--muted); font-weight: 700; }
.row { width: 100%; border: 0; background: transparent; font: inherit; color: var(--ink); text-align: left; cursor: pointer; border-radius: 10px; }
.row:hover { background: var(--surface-2); }
.nm { display: flex; flex-direction: column; gap: 2px; min-width: 0; } .nm b { font-weight: 700; overflow-wrap: anywhere; line-height: 1.25; } .nm small { font-size: var(--fs-xs); color: var(--muted); }
.sc { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-top: 2px; } .sc em { font-style: normal; font-size: var(--fs-xs); font-weight: 700; color: var(--danger); }
.row.absent .nm b, .row.left .nm b { color: var(--ink-2); }
.track { position: relative; height: 1.9em; border-radius: 8px; background: var(--surface-2); overflow: hidden; }
.track i { position: absolute; top: 0; bottom: 0; border-radius: 6px; }
.pl { top: .35em !important; bottom: .35em !important; border: 1.5px dashed color-mix(in srgb, var(--accent) 65%, transparent); background: color-mix(in srgb, var(--accent) 8%, transparent); }
.ac { top: .3em !important; bottom: .3em !important; background: var(--grad); }
.row.left .ac { background: color-mix(in srgb, var(--accent) 55%, var(--surface-3)); }
.lg { top: .3em !important; bottom: .3em !important; background: repeating-linear-gradient(135deg, color-mix(in srgb, var(--danger) 55%, transparent) 0 5px, transparent 5px 9px); }
.bk { top: .3em !important; bottom: .3em !important; background: repeating-linear-gradient(90deg, var(--surface) 0 3px, color-mix(in srgb, var(--info) 70%, var(--surface)) 3px 6px); }
.now { width: 2px; border-radius: 0 !important; background: var(--danger); }
.lg2 { display: flex; gap: 12px; flex-wrap: wrap; margin: 8px 16px 0; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.lg2 span { display: inline-flex; align-items: center; gap: 5px; } .lg2 i { display: inline-block; width: 1.6em; height: .8em; border-radius: 4px; }
.lg2 i.pl { position: static; border: 1.5px dashed var(--accent); } .lg2 i.ac { background: var(--grad); } .lg2 i.lg { background: repeating-linear-gradient(135deg, var(--danger) 0 3px, transparent 3px 6px); }
.lg2 i.bk { background: repeating-linear-gradient(90deg, var(--surface-3) 0 3px, var(--info) 3px 6px); } .lg2 i.nw { width: 2px; background: var(--danger); }
.lg2 i.p { background: color-mix(in srgb, var(--accent) 25%, var(--surface-3)); } .lg2 i.f { background: var(--accent); } .lg2 i.o { height: 2px; background: var(--danger); }
.sd { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.hc { position: relative; height: 8em; margin: 4px 16px 0; }
.bars { position: absolute; inset: 0; display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 3px; align-items: end; }
.hb { position: relative; height: 100%; display: flex; align-items: flex-end; justify-content: center; }
.hb i { position: absolute; bottom: 0; width: 100%; border-radius: 3px 3px 0 0; } .hb .p { background: color-mix(in srgb, var(--accent) 22%, var(--surface-3)); } .hb .f { width: 55%; background: var(--accent); }
.ol { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; } .ol polyline { fill: none; stroke: var(--danger); stroke-width: 1.4; vector-effect: non-scaling-stroke; }
.hx { display: flex; justify-content: space-between; margin: 4px 16px 0; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.cv { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; padding: 7px 16px; border-top: 1px solid var(--line-2); font-size: var(--fs-s); }
.cv:first-of-type { border-top: 0; } .cv span { min-width: 0; overflow-wrap: anywhere; } .cv b { font-size: var(--fs-b); white-space: nowrap; } .cv b small { color: var(--muted); }
.cv.bad { background: var(--danger-tint); } .cv.bad b { color: var(--danger); }
.ho p { margin: 0; padding: 0 16px; font-size: var(--fs-s); line-height: 1.5; } .ho small { color: var(--muted); }
.dw { display: flex; flex-direction: column; gap: 12px; }
.sth { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: var(--fs-s); color: var(--ink-2); font-weight: 700; }
.tel { margin-left: auto; display: inline-flex; align-items: center; gap: 4px; color: var(--accent); text-decoration: none; font-weight: 800; }
.pp { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 0; }
.pp div { padding: 9px 12px; border-radius: 12px; background: var(--surface-2); min-width: 0; } .pp dt { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .pp dd { margin: 2px 0 0; font-weight: 800; overflow-wrap: anywhere; } .pp dd small { display: block; font-weight: 700; color: var(--danger); font-size: var(--fs-s); }
.lb { font-size: var(--fs-s); font-weight: 800; color: var(--ink-2); }
.chips { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.chips button { border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--fs-s); font-weight: 700; padding: 7px 12px; border-radius: 10px; cursor: pointer; }
.chips button.on { border-color: var(--accent); background: var(--accent-tint); color: var(--accent); }
.acts { display: flex; gap: 8px; flex-wrap: wrap; }
.sub { display: flex; flex-direction: column; gap: 6px; }
.fb { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 12px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; cursor: pointer; text-align: left; }
.fb span { display: flex; flex-direction: column; gap: 2px; min-width: 0; } .fb small { color: var(--muted); font-size: var(--fs-s); } .fb:hover { border-color: var(--accent); }
.mt { color: var(--muted); margin: 0; font-size: var(--fs-s); }
@media (max-width: 1100px) { .lay { grid-template-columns: minmax(0, 1fr); } .sd { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 17em), 1fr)); } }
@media (max-width: 640px) {
  .tr { grid-template-columns: minmax(0, 1fr); gap: 6px; padding: 8px 12px; } .tr.hd .tk { margin-top: 2px; } .tr.hd > span { display: none; }
  .tk i:nth-child(even) { display: none; } .gh { padding: 6px 12px 0; } .acts > :deep(*) { flex: 1 1 auto; }
}
</style>
