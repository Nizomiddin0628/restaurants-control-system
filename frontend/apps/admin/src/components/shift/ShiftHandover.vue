<script setup lang="ts">
/**
 * Smena topshirish-qabul qilish: topshiruvchi ko'rsatkichlarni (o'zi yig'iladi) ko'radi, bandlarni belgilaydi, izoh yozadi va
 * «Topshirish» ni bosadi → qabul qiluvchiga Telegram xabar → u «Qabul qildim» deydi. Ro'yxat — filialdagi oxirgi dalolatlar.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiSelect, money, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { dmy, dmyHm, hm } from '@/utils/dt'

const props = defineProps<{ branchId: number; meta: any; openId?: number | null }>()
const emit = defineEmits<{ (e: 'changed'): void }>()
const a = useAuth()
const L = ref<any>(null), form = ref<any>(null), view = ref<any>(null), busy = ref(false), acceptNote = ref('')
const can = computed(() => props.meta?.can?.manage)
const ST: Record<string, 'neutral' | 'warn' | 'ok'> = { draft: 'neutral', sent: 'warn', accepted: 'ok' }
const recvOpts = computed(() => (L.value?.receivers ?? []).map((u: any) => ({ value: u.id, label: u.name })))
async function load() { try { L.value = await api.get('/shift/handovers', { branch_id: props.branchId }) } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } }
onMounted(async () => { await load(); if (props.openId) show({ id: props.openId }) })
watch(() => props.branchId, load)
watch(() => props.openId, (v) => { if (v) show({ id: v }) })

async function start() {
  busy.value = true
  try {
    const p = await api.get<any>('/shift/handovers/preview', { branch_id: props.branchId })
    const h = new Date().getHours()
    form.value = { id: 0, kind: h >= 21 || h < 6 ? 'close' : 'change', to_user_id: L.value?.receivers[0]?.id ?? '', items: p.items, note: '', next_note: '', snapshot: p.snapshot }
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function submit(send: boolean) {
  busy.value = true
  const f = form.value
  try {
    const body = { branch_id: props.branchId, kind: f.kind, to_user_id: f.to_user_id || null, items: f.items, note: f.note, next_note: f.next_note, send }
    f.id ? await api.put(`/shift/handovers/${f.id}`, body) : await api.post('/shift/handovers', body)
    toast(send ? 'Smena topshirildi — qabul qilish kutilmoqda' : 'Qoralama saqlandi'); form.value = null; await load(); emit('changed')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function show(h: any) { try { view.value = await api.get(`/shift/handovers/${h.id}`); acceptNote.value = '' } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }
function editDraft() { const v = view.value; form.value = { id: v.id, kind: v.kind, to_user_id: v.to_id ?? '', items: JSON.parse(JSON.stringify(v.items)), note: v.note, next_note: v.next_note, snapshot: v.snapshot }; view.value = null }
async function accept() {
  busy.value = true
  try { view.value = await api.post(`/shift/handovers/${view.value.id}/accept`, { note: acceptNote.value }); toast('Smena qabul qilindi'); await load(); emit('changed') }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function del() {
  if (!confirm('Qoralama o\'chirilsinmi?')) return
  try { await api.del(`/shift/handovers/${view.value.id}`); view.value = null; await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const mine = (v: any) => v?.to_id === a.me?.id
const own = (v: any) => v?.from_id === a.me?.id
defineExpose({ load })
/** «Qiyma — 2 kg tayyorlash kerak; Xamir — muddati o'tgan 0,5 kg» */
function prepText(p: any): string {
  const n = (x: number) => String(Math.round(x * 10) / 10).replace('.', ',')
  return (p.short ?? []).map((r: any) => {
    const why = [r.to_make > 0 ? `${n(r.to_make)} ${r.unit} tayyorlash kerak` : '', r.expired > 0 ? `muddati o'tgan ${n(r.expired)} ${r.unit}` : ''].filter(Boolean)
    return `${r.name} — ${why.join(', ')}`
  }).join('; ')
}
</script>

<template>
  <div v-if="L" class="hv">
    <div class="ab">
      <p>Smena tugaganda rahbar navbatdagiga holatni topshiradi: savdo, kim ishladi, kamchiliklar, keyingi smenaga topshiriq. Ko'rsatkichlar o'zi yig'iladi — faqat bandlarni belgilab, izoh yozasiz.</p>
      <UiButton v-if="can" variant="brand" :disabled="busy" @click="start"><UiIcon name="repeat" :size="15" /> Smenani topshirish</UiButton>
    </div>
    <UiEmpty v-if="!L.rows.length" title="Hali topshirish yo'q" text="Birinchi smenani topshiring — dalolat shu yerda saqlanadi." />
    <section v-else class="card ls">
      <button v-for="h in L.rows" :key="h.id" type="button" class="rw" @click="show(h)">
        <span class="ic" :class="h.kind">{{ h.kind === 'close' ? '🌙' : '🔄' }}</span>
        <span class="fm"><b>{{ h.kind_label }} · {{ h.from ?? '—' }} → {{ h.to ?? '—' }}</b><small>{{ h.sent_at ? dmyHm(h.sent_at) : dmy(h.date) }}<template v-if="h.sales != null"> · savdo {{ money(h.sales) }}</template><template v-if="h.accepted_at"> · qabul {{ hm(h.accepted_at) }}</template></small></span>
        <UiChip v-if="h.problems" tone="danger">{{ h.problems }} muammo</UiChip>
        <UiChip :tone="h.status === 'sent' && h.to_id === a.me?.id ? 'danger' : ST[h.status]">{{ h.status === 'sent' && h.to_id === a.me?.id ? 'Sizdan qabul kutilmoqda' : h.status_label }}</UiChip>
      </button>
    </section>

    <!-- yangi / qoralama -->
    <UiDrawer :open="!!form" :title="form?.id ? 'Qoralama' : 'Smenani topshirish'" width="640px" no-guard @close="form = null">
      <div v-if="form" class="dw">
        <div class="per"><button type="button" :class="{ on: form.kind === 'change' }" @click="form.kind = 'change'">🔄 Smena almashuvi</button><button type="button" :class="{ on: form.kind === 'close' }" @click="form.kind = 'close'">🌙 Kunni yopish</button></div>
        <UiSelect v-model="form.to_user_id" :options="recvOpts" label="Kimga topshiriladi" />
        <div class="lb">Hozirgi holat <small>o'zi yig'ildi</small></div>
        <div class="snp">
          <div v-if="form.snapshot.sales"><span>Savdo</span><b>{{ money(form.snapshot.sales.total) }}</b><small>{{ form.snapshot.sales.orders }} chek · o'rtacha {{ money(form.snapshot.sales.avg) }}<template v-if="form.snapshot.sales.cash_expected != null"><br />kassada {{ money(form.snapshot.sales.cash_expected) }} bo'lishi kerak</template></small></div>
          <div><span>Xodimlar</span><b>{{ form.snapshot.staff.came ?? form.snapshot.staff.working }} / {{ form.snapshot.staff.planned }}</b><small>keldi · hozir ishda {{ form.snapshot.staff.working }} · {{ form.snapshot.staff.late }} kechikkan · {{ form.snapshot.staff.absent }} kelmagan</small></div>
          <div v-if="form.snapshot.delivery"><span>Yetkazish</span><b>{{ form.snapshot.delivery.done }}</b><small>o'rtacha {{ form.snapshot.delivery.avg_min ?? '—' }} daq · 40+ daq: {{ form.snapshot.delivery.late }}</small></div>
          <div v-if="form.snapshot.guest"><span>Mehmonlar</span><b>{{ form.snapshot.guest.avg ?? '—' }} ★</b><small>{{ form.snapshot.guest.count }} fikr · {{ form.snapshot.guest.low }} past baho</small></div>
          <div v-if="form.snapshot.checklists"><span>Chek-listlar</span><b>{{ form.snapshot.checklists.done }} / {{ form.snapshot.checklists.total }}</b><small>bugun bajarilgan</small></div>
          <div v-if="form.snapshot.tasks"><span>Vazifalar</span><b>{{ form.snapshot.tasks.open }}</b><small>ochiq · {{ form.snapshot.tasks.overdue }} kechikkan</small></div>
        </div>
        <p v-if="form.snapshot.staff.absent_names.length" class="nt">Kelmaganlar: {{ form.snapshot.staff.absent_names.join(', ') }}</p>
        <p v-if="form.snapshot.stop_list?.length" class="nt">Stop-listda: {{ form.snapshot.stop_list.join(', ') }}</p>
        <p v-if="form.snapshot.low_stock?.length" class="nt">Kam qolgan: {{ form.snapshot.low_stock.join(', ') }}</p>
        <div class="lb">Tekshiruv</div>
        <div v-for="it in form.items" :key="it.code" class="it" :class="{ bad: it.ok === false }">
          <span>{{ it.label }}</span>
          <span class="yn"><button type="button" :class="{ on: it.ok === true }" @click="it.ok = true">✓ Joyida</button><button type="button" class="no" :class="{ on: it.ok === false }" @click="it.ok = false">Muammo</button></span>
          <!-- v67: zagotovka bandi yonida — ishlab chiqarish rejasidan haqiqiy holat -->
          <p v-if="it.code === 'prep' && form.snapshot.prep" class="pq" :class="{ ok: form.snapshot.prep.ok }">
            <template v-if="form.snapshot.prep.ok">✓ Reja bo'yicha {{ form.snapshot.prep.total }} ta yarim tayyorning hammasi yetarli</template>
            <template v-else>Diqqat: {{ prepText(form.snapshot.prep) }}
              <button v-if="it.ok !== false" type="button" @click="it.ok = false; it.note = prepText(form.snapshot.prep)">Muammo deb yozish</button>
              <RouterLink to="/production">Ishlab chiqarish →</RouterLink></template>
          </p>
          <input v-if="it.ok === false" v-model="it.note" type="text" placeholder="Nima muammo?" :aria-label="`${it.label}: muammo`" />
        </div>
        <label class="tl">Smenada nima bo'ldi<textarea v-model="form.note" rows="3" placeholder="Masalan: tushlikda tirband bo'ldi, banket buyurtmasi olindi"></textarea></label>
        <label class="tl">Keyingi smenaga<textarea v-model="form.next_note" rows="2" placeholder="Masalan: 20:00 dagi bronni tekshiring"></textarea></label>
        <div class="acts"><UiButton variant="brand" :disabled="busy" @click="submit(true)"><UiIcon name="check" :size="15" /> Topshirish</UiButton><UiButton variant="ghost" :disabled="busy" @click="submit(false)">Qoralama saqlash</UiButton></div>
      </div>
    </UiDrawer>

    <!-- ko'rish / qabul qilish -->
    <UiDrawer :open="!!view" :title="view ? `${view.kind_label} · ${view.branch.name}` : ''" width="600px" no-guard @close="view = null">
      <div v-if="view" class="dw">
        <div class="sth"><UiChip :tone="ST[view.status]">{{ view.status_label }}</UiChip><span>{{ view.from }} → {{ view.to ?? '—' }}</span><small>{{ view.sent_at ? dmyHm(view.sent_at) : dmy(view.date) }}</small></div>
        <div class="snp">
          <div v-if="view.snapshot.sales"><span>Savdo</span><b>{{ money(view.snapshot.sales.total) }}</b><small>{{ view.snapshot.sales.orders }} chek · o'rtacha {{ money(view.snapshot.sales.avg) }}<template v-if="view.snapshot.sales.cash_expected != null"><br />kassada {{ money(view.snapshot.sales.cash_expected) }}</template></small></div>
          <div v-if="view.snapshot.staff"><span>Xodimlar</span><b>{{ view.snapshot.staff.came ?? view.snapshot.staff.working }} / {{ view.snapshot.staff.planned }}</b><small>keldi · {{ view.snapshot.staff.late }} kechikkan · {{ view.snapshot.staff.absent }} kelmagan</small></div>
          <div v-if="view.snapshot.delivery"><span>Yetkazish</span><b>{{ view.snapshot.delivery.done }}</b><small>o'rtacha {{ view.snapshot.delivery.avg_min ?? '—' }} daq</small></div>
          <div v-if="view.snapshot.guest"><span>Mehmonlar</span><b>{{ view.snapshot.guest.avg ?? '—' }} ★</b><small>{{ view.snapshot.guest.count }} fikr · {{ view.snapshot.guest.low }} past</small></div>
        </div>
        <ul class="its"><li v-for="it in view.items" :key="it.code" :class="{ bad: it.ok === false }"><span>{{ it.ok === false ? '⚠' : it.ok ? '✓' : '·' }} {{ it.label }}</span><small v-if="it.note">{{ it.note }}</small>
          <small v-if="it.code === 'prep' && view.snapshot.prep" :class="{ okt: view.snapshot.prep.ok }">Tizim bo'yicha: {{ view.snapshot.prep.ok ? 'hammasi yetarli' : 'diqqat — ' + prepText(view.snapshot.prep) }}</small></li></ul>
        <p v-if="view.note" class="cm"><b>Nima bo'ldi:</b> {{ view.note }}</p>
        <p v-if="view.next_note" class="cm nx"><b>Keyingi smenaga:</b> {{ view.next_note }}</p>
        <p v-if="view.accept_note" class="cm"><b>Qabul qiluvchi izohi:</b> {{ view.accept_note }}</p>
        <template v-if="view.status === 'sent' && mine(view)">
          <label class="tl">Izoh (ixtiyoriy)<textarea v-model="acceptNote" rows="2" placeholder="Masalan: kamchilikni o'zim tekshiraman"></textarea></label>
          <UiButton variant="brand" :disabled="busy" @click="accept"><UiIcon name="check" :size="15" /> Qabul qildim</UiButton>
        </template>
        <p v-else-if="view.status === 'sent'" class="mt">{{ view.to }} qabul qilishi kutilmoqda.</p>
        <div v-if="view.status === 'draft' && own(view)" class="acts"><UiButton variant="brand" @click="editDraft">Davom ettirish</UiButton><UiButton variant="ghost" @click="del">O'chirish</UiButton></div>
      </div>
    </UiDrawer>
  </div>
</template>

<style scoped>
.pq { grid-column: 1 / -1; margin: 2px 0 0; font-size: var(--fs-s); color: var(--danger); font-weight: 600; line-height: 1.45; }
.pq.ok { color: var(--ok); }
.pq button, .pq a { margin-left: 8px; border: 0; background: transparent; padding: 0; font: inherit; font-weight: 800; color: var(--accent); cursor: pointer; text-decoration: underline; }
.okt { color: var(--ok); }
.hv { display: flex; flex-direction: column; gap: 12px; }
.ab { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; } .ab p { flex: 1 1 320px; margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; max-width: 62em; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; display: flex; flex-direction: column; }
.rw { display: flex; align-items: center; gap: 10px; width: 100%; padding: 11px 16px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; color: var(--ink); text-align: left; cursor: pointer; flex-wrap: wrap; }
.rw:first-child { border-top: 0; } .rw:hover { background: var(--surface-2); }
.ic { width: 2.3em; height: 2.3em; border-radius: 12px; background: var(--accent-tint); display: grid; place-items: center; flex-shrink: 0; } .ic.close { background: var(--surface-3); }
.fm { flex: 1 1 14em; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .fm b { font-weight: 700; overflow-wrap: anywhere; } .fm small { font-size: var(--fs-s); color: var(--muted); }
.dw { display: flex; flex-direction: column; gap: 12px; }
.per { display: inline-flex; gap: 4px; padding: 3px; border-radius: 12px; background: var(--surface-2); align-self: flex-start; flex-wrap: wrap; }
.per button { border: 0; background: transparent; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); padding: 8px 12px; border-radius: 9px; cursor: pointer; } .per button.on { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
.lb { font-size: var(--fs-s); font-weight: 800; color: var(--ink-2); } .lb small { color: var(--muted); font-weight: 600; }
.snp { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 9.5em), 1fr)); gap: 8px; }
.snp div { display: flex; flex-direction: column; gap: 2px; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); min-width: 0; }
.snp span { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; } .snp b { font: 700 var(--fs-l)/1.2 var(--font-display); } .snp small { font-size: var(--fs-xs); color: var(--muted); line-height: 1.35; }
.nt { margin: 0; font-size: var(--fs-s); color: var(--ink-2); padding: 8px 12px; border-radius: 10px; background: var(--surface-2); overflow-wrap: anywhere; }
.it { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; padding: 8px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); font-weight: 600; }
.it input { grid-column: 1 / -1; min-height: 2.6em; border-radius: 10px; border: 1px solid var(--danger); background: var(--surface); color: var(--ink); font: inherit; padding: 0 12px; }
.yn { display: inline-flex; gap: 4px; } .yn button { border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; padding: 7px 10px; border-radius: 10px; cursor: pointer; white-space: nowrap; }
.yn button.on { background: var(--ok-tint); border-color: var(--ok); color: var(--ok); } .yn button.no.on { background: var(--danger-tint); border-color: var(--danger); color: var(--danger); }
.tl { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); }
.tl textarea { border: 1px solid var(--line); border-radius: 12px; background: var(--surface); color: var(--ink); font: inherit; font-weight: 500; padding: 10px 12px; resize: vertical; }
.acts { display: flex; gap: 8px; flex-wrap: wrap; }
.sth { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); } .sth small { color: var(--muted); }
.its { list-style: none; margin: 0; padding: 0; } .its li { display: flex; flex-direction: column; gap: 2px; padding: 7px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); } .its li:first-child { border-top: 0; }
.its li.bad span { color: var(--danger); font-weight: 700; } .its small { color: var(--muted); padding-left: 1.3em; }
.cm { margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); line-height: 1.45; overflow-wrap: anywhere; font-size: var(--fs-s); } .cm.nx { background: var(--accent-tint); }
.mt { margin: 0; color: var(--muted); font-size: var(--fs-s); }
@media (max-width: 640px) { .rw { padding: 11px 12px; } .acts > :deep(*) { flex: 1 1 auto; } }
</style>
