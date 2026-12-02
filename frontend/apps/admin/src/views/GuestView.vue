<script setup lang="ts">
/**
 * Mehmonlar fikri — stoldagi QR kod orqali baho va fikr.
 * Umumiy (o'rtacha baho, taqsimot, filiallar) · Fikrlar · Shikoyatlar (yangi → ishda → hal qilindi, vazifa) · QR kodlar (chop etish).
 */
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, UiToggle, toast } from '@restopos/ui'
import { useUi } from '@/stores/ui'
import { dmHm, dmyHm } from '@/utils/dt'

type Tab = 'overview' | 'all' | 'complaints' | 'qr'
const TABS: { v: Tab; label: string }[] = [{ v: 'overview', label: 'Umumiy' }, { v: 'all', label: 'Fikrlar' }, { v: 'complaints', label: 'Shikoyatlar' }, { v: 'qr', label: 'QR kodlar' }]
const ST: Record<string, 'danger' | 'warn' | 'ok'> = { new: 'danger', work: 'warn', done: 'ok' }
const route = useRoute(), router = useRouter(), ui = useUi()
const meta = ref<any>(null), H = ref<any>(null)
const tab = ref<Tab>((TABS.some(t => t.v === route.query.tab) ? route.query.tab : 'overview') as Tab)
const days = ref(30)
const rows = ref<any[]>([]), total = ref(0), q = ref(''), fRating = ref(0), onlyOpen = ref(true)
const points = ref<any[]>([])
const sel = ref<any>(null), res = ref(''), busy = ref(false)
const addFb = ref<any>(null), addPt = ref<any>(null), conf = ref<any>(null)
const bq = () => (ui.branch ? { branch_id: ui.branch } : {})
const can = computed(() => meta.value?.can ?? { manage: false })
const stars = (n: number) => '★'.repeat(n) + '☆'.repeat(5 - n)
const fx = (v?: number | null) => (v == null ? '—' : String(v).replace('.', ','))
const branchOpts = computed(() => (meta.value?.branches ?? []).map((b: any) => ({ value: b.id, label: b.name })))
const kindOpts = computed(() => (meta.value?.kinds ?? []).map((k: any) => ({ value: k.code, label: k.label })))
const maxDay = computed(() => Math.max(1, ...(H.value?.days ?? []).map((d: any) => d.count)))
const trend = computed(() => { const h = H.value; if (!h?.avg || !h.prev_avg) return null; const d = +(h.avg - h.prev_avg).toFixed(2); return d ? { up: d > 0, text: `${d > 0 ? '+' : ''}${fx(d)}` } : null })
const byBranch = computed(() => { const m: Record<string, any[]> = {}; for (const p of points.value) (m[p.branch] ??= []).push(p); return Object.entries(m) })

async function load() {
  if (!meta.value) meta.value = await api.get('/guest/meta')
  H.value = await api.get('/guest/home', { ...bq(), days: days.value })
}
async function loadTab() {
  if (tab.value === 'all' || tab.value === 'complaints') {
    const kind = tab.value === 'complaints' ? (onlyOpen.value ? 'open' : 'complaints') : 'all'
    const r = await api.get<any>('/guest/list', { ...bq(), kind, ...(fRating.value ? { rating: fRating.value } : {}), ...(q.value.trim() ? { q: q.value.trim() } : {}), limit: 100 })
    rows.value = r.rows; total.value = r.total
  } else if (tab.value === 'qr') points.value = await api.get('/guest/points', bq())
}
onMounted(async () => { try { await load(); await loadTab() } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } })
watch(() => ui.branch, async () => { await load(); loadTab() })
watch(days, load)
watch(tab, (v) => { router.replace({ query: v === 'overview' ? {} : { tab: v } }); fRating.value = 0; q.value = ''; loadTab() })
let qt: any = null
watch([q, fRating, onlyOpen], () => { clearTimeout(qt); qt = setTimeout(loadTab, 250) })

function open(f: any) { sel.value = f; res.value = f.resolution ?? '' }
function patch(f: any) { sel.value = f; const i = rows.value.findIndex(x => x.id === f.id); if (i >= 0) rows.value[i] = f; load() }
async function setStatus(status: string) {
  busy.value = true
  try { patch(await api.patch(`/guest/item/${sel.value.id}`, { status, resolution: res.value })); toast(status === 'done' ? 'Shikoyat yopildi' : 'Saqlandi'); if (status === 'done') { sel.value = null; loadTab() } }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function makeTask() {
  busy.value = true
  try { patch(await api.post(`/guest/item/${sel.value.id}/task`)); toast('Vazifa ochildi') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
function newFb() { addFb.value = { branch_id: ui.branch || meta.value?.branches[0]?.id, rating: 0, comment: '', name: '', phone: '', place: '', source: 'staff' } }
async function saveFb() {
  if (!addFb.value.rating) { toast('Bahoni tanlang', 'danger'); return }
  try { await api.post('/guest/item', addFb.value); addFb.value = null; toast('Fikr yozildi'); await load(); loadTab() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
function newPt() { addPt.value = { branch_id: ui.branch || meta.value?.branches[0]?.id, label: '', kind: 'table' } }
async function savePt() {
  try { await api.post('/guest/points', addPt.value); addPt.value = null; toast('QR kod qo\'shildi'); await load(); loadTab() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function fromTables() {
  const b = ui.branch || meta.value?.branches[0]?.id
  try { const r = await api.post<any>('/guest/points/from-tables', { branch_id: b }); toast(r.created ? `${r.created} ta stolga QR yaratildi` : 'Hamma stolda QR bor', r.created ? 'ok' : 'info'); await load(); loadTab() }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function togglePt(p: any) {
  try { Object.assign(p, await api.patch(`/guest/points/${p.id}`, { is_active: !p.is_active })) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function delPt(p: any) {
  if (!confirm(`«${p.label}» QR kodi o'chirilsinmi? Chop etilgan qog'oz ishlamay qoladi.`)) return
  try { const r = await api.del<any>(`/guest/points/${p.id}`); toast(r.deactivated ? 'Fikrlari bor — o\'chirib qo\'yildi' : 'O\'chirildi', 'info'); await load(); loadTab() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function copy(p: any) { try { await navigator.clipboard.writeText(p.url); toast('Havola nusxalandi') } catch { toast(p.url, 'info') } }
function printQr() { const u = router.resolve({ path: '/print/guest-qr', query: ui.branch ? { branch_id: String(ui.branch) } : {} }); globalThis.open(u.href, '_blank') }
function openConf() { conf.value = { ...meta.value.settings } }
async function saveConf() {
  try { meta.value.settings = await api.put('/guest/settings', conf.value); conf.value = null; toast('Saqlandi') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
</script>

<template>
  <div v-if="H" class="gx">
    <header class="hd">
      <div class="ht"><h1>Mehmonlar fikri</h1>
        <p>Har stolda QR kod turadi: mehmon telefoni bilan o'qib, baho va fikr qoldiradi. Past baho darhol rahbarga boradi — shikoyat hal qilinmaguncha ochiq turadi.</p></div>
      <div class="hb">
        <UiButton v-if="can.manage" variant="ghost" @click="openConf"><UiIcon name="sliders" :size="15" /> Sozlama</UiButton>
        <UiButton v-if="can.manage" variant="secondary" @click="newFb"><UiIcon name="plus" :size="15" /> Fikr yozish</UiButton>
        <UiButton variant="brand" @click="printQr"><UiIcon name="eye" :size="15" /> QR chop etish</UiButton>
      </div>
    </header>

    <nav class="tabs" role="tablist">
      <button v-for="t in TABS" :key="t.v" type="button" role="tab" :aria-selected="tab === t.v" :class="{ on: tab === t.v }" @click="tab = t.v">{{ t.label }}
        <i v-if="t.v === 'complaints' && H.open">{{ H.open }}</i></button>
    </nav>

    <!-- ============ UMUMIY ============ -->
    <template v-if="tab === 'overview'">
      <UiEmpty v-if="!H.count && !H.points" title="Hali QR kod yo'q"
        :text="can.manage ? 'Avval har stolga QR kod yarating va chop eting. Mehmon uni telefon kamerasi bilan o\'qib, bir daqiqada baho qoldiradi.' : 'Rahbar QR kodlarni yaratgach, fikrlar shu yerda ko\'rinadi.'">
        <UiButton v-if="can.manage" variant="brand" @click="tab = 'qr'"><UiIcon name="plus" :size="15" /> QR kodlarni yaratish</UiButton>
      </UiEmpty>
      <template v-else>
        <div class="per" role="group" aria-label="Davr">
          <button v-for="d in [7, 30, 90]" :key="d" type="button" :class="{ on: days === d }" @click="days = d">{{ d }} kun</button>
        </div>
        <section class="kpi">
          <div class="k hero"><span class="kl">O'rtacha baho</span><b>{{ fx(H.avg) }}<small> / 5</small></b>
            <small>{{ H.count }} ta fikr<template v-if="trend"> · oldingi davrdan {{ trend.text }}</template></small></div>
          <div class="k ok"><span class="kl">5 yulduz</span><b>{{ H.five_pct }}<small>%</small></b><small>eng yuqori baho berganlar</small></div>
          <div class="k" :class="{ warn: H.low_pct > 15 }"><span class="kl">Past baho (1–3)</span><b>{{ H.low }}</b><small>{{ H.low_pct }}% — shikoyat sifatida ko'riladi</small></div>
          <div class="k" :class="{ bad: H.open }"><span class="kl">Ochiq shikoyat</span><b>{{ H.open }}</b><small>{{ H.open ? `${H.new} tasi hali ko'rilmagan` : 'hammasi hal qilingan' }}</small></div>
          <div class="k"><span class="kl">Hal qilish vaqti</span><b>{{ fx(H.resolve_hours) }}<small v-if="H.resolve_hours != null"> soat</small></b><small>shikoyat kelgandan yopilguncha, o'rtacha</small></div>
        </section>

        <section v-if="H.urgent.length" class="card">
          <h2>Javob kutayotgan shikoyatlar <small>eng yangisi yuqorida</small></h2>
          <button v-for="f in H.urgent" :key="f.id" type="button" class="fr" @click="open(f)">
            <span class="rt lo">{{ f.rating }}</span>
            <span class="fm"><b>{{ f.comment || 'Izohsiz past baho' }}</b><small>{{ f.branch?.name }}<template v-if="f.place"> · {{ f.place }}</template> · {{ dmHm(f.at) }}<template v-if="f.phone"> · {{ f.name }} {{ f.phone }}</template></small></span>
            <UiChip :tone="ST[f.status]">{{ f.status_label }}</UiChip>
          </button>
          <button type="button" class="more" @click="tab = 'complaints'">Hamma shikoyatlar <UiIcon name="chevron" :size="14" style="transform: rotate(-90deg)" /></button>
        </section>

        <div class="g2">
          <section class="card">
            <h2>Baholar taqsimoti</h2>
            <div v-for="d in H.dist" :key="d.rating" class="ds">
              <span class="st" :class="{ lo: d.rating <= 3 }">{{ d.rating }} ★</span>
              <span class="bar"><i :class="{ lo: d.rating <= 3 }" :style="{ width: d.pct + '%' }"></i></span>
              <b>{{ d.count }}</b><small>{{ d.pct }}%</small>
            </div>
          </section>
          <section class="card">
            <h2>Yo'nalishlar bo'yicha <small>mehmon alohida baholagan</small></h2>
            <div v-for="a in H.aspects" :key="a.code" class="ds as">
              <span class="st">{{ a.label }}</span>
              <span class="bar"><i :class="{ lo: a.avg != null && a.avg < 4 }" :style="{ width: (a.avg ? a.avg * 20 : 0) + '%' }"></i></span>
              <b>{{ fx(a.avg) }}</b><small>{{ a.count }} ta</small>
            </div>
          </section>
          <section class="card wide">
            <h2>Filiallar <small>o'rtacha baho bo'yicha</small></h2>
            <div v-for="(b, i) in H.branches" :key="b.id" class="br">
              <span class="no">{{ i + 1 }}</span>
              <span class="fm"><b>{{ b.name }}</b><small>{{ b.count }} ta fikr · {{ b.low }} ta past baho · {{ b.points }} ta QR<template v-if="!b.points"> — QR hali chop etilmagan</template></small></span>
              <UiChip v-if="b.open" tone="danger">{{ b.open }} ochiq</UiChip>
              <span class="bv" :class="{ lo: b.avg != null && b.avg < 4, hi: b.avg >= 4.5 }">{{ fx(b.avg) }}</span>
            </div>
          </section>
          <section class="card wide">
            <h2>Kunlar bo'yicha <small>ustun — fikrlar soni, to'q qismi — past baho</small></h2>
            <div class="dg" :style="{ gridTemplateColumns: `repeat(${H.days.length}, minmax(0, 1fr))` }">
              <span v-for="d in H.days" :key="d.date" class="dc" :title="`${d.date.slice(8)}.${d.date.slice(5, 7)}: ${d.count} ta fikr, o'rtacha ${fx(d.avg)}`">
                <i :style="{ height: Math.round(100 * d.count / maxDay) + '%' }"><u v-if="d.low" :style="{ height: Math.round(100 * d.low / d.count) + '%' }"></u></i>
              </span>
            </div>
            <div class="dl"><span>{{ H.days[0]?.date.slice(8) }}.{{ H.days[0]?.date.slice(5, 7) }}</span><span>bugun</span></div>
          </section>
          <section v-if="H.latest.length" class="card wide">
            <h2>So'nggi izohlar</h2>
            <button v-for="f in H.latest" :key="f.id" type="button" class="fr" @click="open(f)">
              <span class="rt" :class="{ lo: f.complaint }">{{ f.rating }}</span>
              <span class="fm"><b>{{ f.comment }}</b><small>{{ f.branch?.name }}<template v-if="f.place"> · {{ f.place }}</template> · {{ dmHm(f.at) }}</small></span>
            </button>
          </section>
        </div>
      </template>
    </template>

    <!-- ============ FIKRLAR / SHIKOYATLAR ============ -->
    <template v-else-if="tab === 'all' || tab === 'complaints'">
      <div class="tb">
        <label class="sr"><UiIcon name="search" :size="16" /><input v-model="q" type="search" placeholder="Izoh, ism, telefon, stol…" aria-label="Qidirish" /></label>
        <div v-if="tab === 'all'" class="per"><button type="button" :class="{ on: !fRating }" @click="fRating = 0">Hammasi</button>
          <button v-for="n in [5, 4, 3, 2, 1]" :key="n" type="button" :class="{ on: fRating === n }" @click="fRating = n">{{ n }} ★</button></div>
        <div v-else class="per"><button type="button" :class="{ on: onlyOpen }" @click="onlyOpen = true">Ochiq</button><button type="button" :class="{ on: !onlyOpen }" @click="onlyOpen = false">Hammasi</button></div>
        <span class="cnt">{{ total }} ta</span>
      </div>
      <UiEmpty v-if="!rows.length" :title="tab === 'complaints' && onlyOpen ? 'Ochiq shikoyat yo\'q' : 'Hech narsa topilmadi'"
        :text="tab === 'complaints' && onlyOpen ? 'Hamma shikoyatlarga javob berilgan.' : 'Filtrni o\'zgartirib ko\'ring.'" />
      <section v-else class="card ls">
        <button v-for="f in rows" :key="f.id" type="button" class="fr" @click="open(f)">
          <span class="rt" :class="{ lo: f.complaint }">{{ f.rating }}</span>
          <span class="fm"><b :class="{ mt: !f.comment }">{{ f.comment || 'Izohsiz' }}</b>
            <small>{{ f.branch?.name }}<template v-if="f.place"> · {{ f.place }}</template> · {{ dmHm(f.at) }}<template v-if="f.source !== 'qr'"> · {{ f.source_label.toLowerCase() }}</template><template v-if="f.phone"> · {{ f.name }} {{ f.phone }}</template></small></span>
          <UiChip v-if="f.task_id" tone="info">vazifa</UiChip>
          <UiChip v-if="f.complaint" :tone="ST[f.status]">{{ f.status_label }}</UiChip>
        </button>
      </section>
    </template>

    <!-- ============ QR KODLAR ============ -->
    <template v-else>
      <div class="ab">
        <p>Har joyga alohida QR: fikr qaysi stoldan kelgani ko'rinadi. Chop etib, stol ustiga yoki menyu ichiga qo'ying. QR o'chirilsa, qog'ozdagi kod ishlamay qoladi.</p>
        <UiButton v-if="can.manage && meta.has_tables" variant="secondary" @click="fromTables"><UiIcon name="sofa" :size="15" /> Stollardan yaratish</UiButton>
        <UiButton v-if="can.manage" variant="brand" @click="newPt"><UiIcon name="plus" :size="15" /> QR qo'shish</UiButton>
      </div>
      <UiEmpty v-if="!points.length" title="QR kod hali yo'q" text="«Stollardan yaratish» zal xaritasidagi har stolga bittadan QR qiladi. Kassa yoki yetkazib berish paketi uchun qo'lda qo'shing." />
      <section v-for="[bn, ps] in byBranch" :key="bn" class="card">
        <h2>{{ bn }} <small>{{ ps.length }} ta QR</small></h2>
        <div class="pg">
          <div v-for="p in ps" :key="p.id" class="pt" :class="{ off: !p.is_active }">
            <span class="fm"><b>{{ p.label }}</b><small>{{ p.kind_label }} · {{ p.count ? `${p.count} ta fikr · ${fx(p.avg)} ★` : 'hali fikr yo\'q' }}</small></span>
            <button type="button" class="ib" title="Havolani nusxalash" :aria-label="`${p.label}: havolani nusxalash`" @click="copy(p)"><UiIcon name="paperclip" :size="15" /></button>
            <template v-if="can.manage">
              <UiToggle :model-value="p.is_active" :aria-label="`${p.label} — yoqilgan`" @update:model-value="togglePt(p)" />
              <button type="button" class="ib" title="O'chirish" :aria-label="`${p.label}: o'chirish`" @click="delPt(p)"><UiIcon name="trash" :size="15" /></button>
            </template>
          </div>
        </div>
      </section>
    </template>

    <!-- fikr kartasi -->
    <UiDrawer :open="!!sel" :title="sel?.complaint ? 'Shikoyat' : 'Mehmon fikri'" width="520px" no-guard @close="sel = null">
      <div v-if="sel" class="dw">
        <div class="big" :class="{ lo: sel.complaint }">{{ stars(sel.rating) }}<b>{{ sel.rating }} / 5</b></div>
        <p class="cm" :class="{ mt: !sel.comment }">{{ sel.comment || 'Mehmon izoh yozmagan.' }}</p>
        <dl class="pp">
          <div><dt>Filial</dt><dd>{{ sel.branch?.name ?? '—' }}</dd></div>
          <div><dt>Joy</dt><dd>{{ sel.place || '—' }}</dd></div>
          <div><dt>Vaqt</dt><dd>{{ dmyHm(sel.at) }}</dd></div>
          <div><dt>Qayerdan</dt><dd>{{ sel.source_label }}</dd></div>
          <div v-for="a in meta.aspects.filter((x: any) => sel.aspects[x.code])" :key="a.code"><dt>{{ a.label }}</dt><dd>{{ sel.aspects[a.code] }} ★</dd></div>
        </dl>
        <a v-if="sel.phone" class="call" :href="`tel:${sel.phone}`"><UiIcon name="headset" :size="16" /> {{ sel.name || 'Mehmon' }} · {{ sel.phone }} — qo'ng'iroq qilish</a>
        <template v-if="sel.complaint">
          <div class="sth"><b>Holat</b><UiChip :tone="ST[sel.status]">{{ sel.status_label }}</UiChip>
            <RouterLink v-if="sel.task_id" :to="`/tasks?open=${sel.task_id}`" class="tk"><UiIcon name="check" :size="14" /> Vazifani ochish</RouterLink></div>
          <template v-if="can.manage">
            <label class="tl">Nima qilindi<textarea v-model="res" rows="4" placeholder="Masalan: mehmonga qo'ng'iroq qilindi, uzr so'raldi; ofitsiant bilan gaplashildi"></textarea></label>
            <div class="acts">
              <UiButton v-if="sel.status !== 'done'" variant="brand" :disabled="busy" @click="setStatus('done')"><UiIcon name="check" :size="15" /> Hal qilindi</UiButton>
              <UiButton v-if="sel.status === 'new'" variant="secondary" :disabled="busy" @click="setStatus('work')">Ishga oldim</UiButton>
              <UiButton v-if="sel.status === 'done'" variant="secondary" :disabled="busy" @click="setStatus('work')">Qayta ochish</UiButton>
              <UiButton v-if="!sel.task_id && meta.has_tasks" variant="ghost" :disabled="busy" @click="makeTask"><UiIcon name="flag" :size="15" /> Vazifa ochish</UiButton>
            </div>
          </template>
          <p v-else-if="sel.resolution" class="cm">{{ sel.resolution }}</p>
          <small v-if="sel.resolved_at" class="mt">Yopdi: {{ sel.resolved_by ?? '—' }} · {{ dmyHm(sel.resolved_at) }}</small>
        </template>
      </div>
    </UiDrawer>

    <!-- xodim yozadi -->
    <UiDrawer :open="!!addFb" title="Fikr yozish" width="480px" no-guard @close="addFb = null">
      <div v-if="addFb" class="dw">
        <p class="mt">Mehmon og'zaki aytgan yoki telefon qilgan fikrni shu yerga yozing — hisobotga qo'shiladi, past baho shikoyat bo'lib ochiladi.</p>
        <div class="pick" role="radiogroup" aria-label="Baho"><button v-for="n in [1, 2, 3, 4, 5]" :key="n" type="button" :class="{ on: addFb.rating >= n }" :aria-label="`${n} yulduz`" @click="addFb.rating = n">★</button></div>
        <UiSelect v-model="addFb.branch_id" :options="branchOpts" label="Filial" />
        <UiSelect v-model="addFb.source" :options="[{ value: 'staff', label: 'Zalda aytdi' }, { value: 'phone', label: 'Telefon qildi' }]" label="Qanday keldi" />
        <UiInput v-model="addFb.place" label="Joy" placeholder="Stol 5" />
        <label class="tl">Mehmon nima dedi<textarea v-model="addFb.comment" rows="4"></textarea></label>
        <UiInput v-model="addFb.name" label="Ismi" />
        <UiInput v-model="addFb.phone" label="Telefoni" placeholder="+998 90 123 45 67" />
        <UiButton variant="brand" @click="saveFb">Saqlash</UiButton>
      </div>
    </UiDrawer>

    <UiDrawer :open="!!addPt" title="Yangi QR kod" width="440px" no-guard @close="addPt = null">
      <div v-if="addPt" class="dw">
        <UiSelect v-model="addPt.branch_id" :options="branchOpts" label="Filial" />
        <UiSelect v-model="addPt.kind" :options="kindOpts" label="Turi" />
        <UiInput v-model="addPt.label" label="Joy nomi" placeholder="Stol 5, Kassa, VIP xona" />
        <UiButton variant="brand" @click="savePt">Qo'shish</UiButton>
      </div>
    </UiDrawer>

    <UiDrawer :open="!!conf" title="Sozlama" width="460px" no-guard @close="conf = null">
      <div v-if="conf" class="dw">
        <UiToggle v-model="conf.notify_low" label="Past baho (1–3) kelganda rahbarlarga Telegram xabar" />
        <UiInput v-model="conf.review_url" label="Xaritadagi sahifangiz havolasi" placeholder="https://" />
        <p class="mt">4–5 yulduz bergan mehmonga «Xaritada ham sharh qoldirish» tugmasi ko'rsatiladi. Bo'sh qoldirsangiz — tugma chiqmaydi.</p>
        <UiButton variant="brand" @click="saveConf">Saqlash</UiButton>
      </div>
    </UiDrawer>
  </div>
</template>

<style scoped>
.gx { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.hb { display: flex; gap: 8px; flex-wrap: wrap; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--danger); color: #fff; border-radius: 99px; padding: 1px 7px; }
.per { display: inline-flex; gap: 4px; padding: 3px; border-radius: 12px; background: var(--surface-2); align-self: flex-start; flex-wrap: wrap; }
.per button { border: 0; background: transparent; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); padding: 6px 12px; border-radius: 9px; cursor: pointer; white-space: nowrap; }
.per button.on { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; } .k b small { font-size: .55em; color: var(--muted); font-weight: 700; }
.k > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero > small, .k.hero b small { color: rgba(255, 255, 255, .85); }
.k.ok b { color: var(--ok); } .k.warn b { color: var(--warn-ink); } .k.bad b { color: var(--danger); }
.g2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; align-items: start; } .g2 .wide { grid-column: 1 / -1; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 6px 0 10px; min-width: 0; display: flex; flex-direction: column; }
.card h2 { margin: 0; padding: 12px 16px 8px; font-size: var(--fs-l); font-weight: 800; letter-spacing: -.01em; display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.card h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; }
.card.ls { padding: 0; } .card.ls .fr:first-child { border-top: 0; }
.fr { display: flex; align-items: center; gap: 12px; width: 100%; padding: 11px 16px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; text-align: left; cursor: pointer; color: var(--ink); min-width: 0; }
.fr:hover { background: var(--surface-2); }
.rt { width: 2.3em; height: 2.3em; flex-shrink: 0; border-radius: 12px; display: grid; place-items: center; font: 800 var(--fs-l)/1 var(--font-display); background: var(--accent-tint); color: var(--accent); }
.rt.lo { background: var(--danger-tint); color: var(--danger); }
.fm { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; } .fm b { font-weight: 700; line-height: 1.35; overflow-wrap: anywhere; } .fm small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; overflow-wrap: anywhere; }
.mt { color: var(--muted); font-weight: 600; margin: 0; font-size: var(--fs-s); line-height: 1.45; }
.more { align-self: flex-start; margin: 6px 12px 0; border: 0; background: transparent; font: inherit; font-size: var(--fs-s); font-weight: 800; color: var(--accent); cursor: pointer; display: inline-flex; align-items: center; gap: 4px; padding: 6px 4px; }
.ds { display: grid; grid-template-columns: 3.2em minmax(0, 1fr) 2.6em 3em; gap: 10px; align-items: center; padding: 6px 16px; font-size: var(--fs-s); }
.ds.as { grid-template-columns: 5.5em minmax(0, 1fr) 2.6em 3.4em; }
.ds .st { font-weight: 800; white-space: nowrap; } .ds .st.lo { color: var(--danger); } .ds b { text-align: right; } .ds small { color: var(--muted); text-align: right; white-space: nowrap; }
.bar { height: 10px; border-radius: 5px; background: var(--surface-3); overflow: hidden; } .bar i { display: block; height: 100%; background: var(--grad); border-radius: 5px; min-width: 2px; } .bar i.lo { background: var(--danger); }
.br { display: flex; align-items: center; gap: 12px; padding: 11px 16px; border-top: 1px solid var(--line-2); min-width: 0; }
.no { width: 1.9em; height: 1.9em; border-radius: 50%; background: var(--surface-3); display: grid; place-items: center; font-weight: 800; font-size: var(--fs-s); color: var(--muted); flex-shrink: 0; }
.bv { font: 700 var(--fs-xl)/1 var(--font-display); flex-shrink: 0; } .bv.lo { color: var(--danger); } .bv.hi { color: var(--ok); }
.dg { display: grid; gap: 3px; height: 7em; padding: 4px 16px 0; align-items: end; }
.dc { height: 100%; display: flex; align-items: flex-end; min-width: 0; }
.dc i { display: flex; align-items: flex-end; width: 100%; min-height: 2px; background: var(--accent); border-radius: 3px 3px 0 0; overflow: hidden; opacity: .85; } .dc u { display: block; width: 100%; background: var(--danger); }
.dl { display: flex; justify-content: space-between; padding: 4px 16px 0; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.tb { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; } .cnt { font-size: var(--fs-s); color: var(--muted); font-weight: 700; margin-left: auto; }
.sr { flex: 1 1 14em; min-width: 0; display: flex; align-items: center; gap: 8px; padding: 0 12px; min-height: 2.9em; border-radius: 12px; background: var(--surface); border: 1px solid var(--line); color: var(--muted); }
.sr input { flex: 1; min-width: 0; border: 0; background: transparent; font: inherit; color: var(--ink); outline: 0; }
.ab { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; } .ab p { flex: 1 1 320px; margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; max-width: 62em; }
.pg { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 17em), 1fr)); gap: 8px; padding: 4px 16px 8px; }
.pt { display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); min-width: 0; } .pt.off { opacity: .55; }
.ib { width: 2.4em; height: 2.4em; flex-shrink: 0; border: 0; border-radius: 10px; background: transparent; color: var(--muted); cursor: pointer; display: grid; place-items: center; } .ib:hover { background: var(--surface-3); color: var(--ink); }
.dw { display: flex; flex-direction: column; gap: 12px; }
.big { display: flex; align-items: baseline; gap: 10px; font-size: var(--fs-2xl); letter-spacing: .08em; color: var(--accent); } .big.lo { color: var(--danger); } .big b { font: 700 var(--fs-l)/1 var(--font-display); letter-spacing: 0; color: var(--ink); }
.cm { margin: 0; padding: 12px 14px; border-radius: 12px; background: var(--surface-2); line-height: 1.5; overflow-wrap: anywhere; white-space: pre-line; }
.pp { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 8em), 1fr)); gap: 8px; margin: 0; }
.pp div { padding: 9px 12px; border-radius: 12px; background: var(--surface-2); min-width: 0; } .pp dt { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .pp dd { margin: 2px 0 0; font-weight: 800; overflow-wrap: anywhere; }
.call { display: flex; align-items: center; gap: 8px; padding: 12px 14px; border-radius: 12px; background: var(--accent-tint); color: var(--accent); font-weight: 800; text-decoration: none; overflow-wrap: anywhere; }
.sth { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-top: 6px; border-top: 1px solid var(--line); }
.tk { margin-left: auto; display: inline-flex; align-items: center; gap: 4px; font-weight: 800; font-size: var(--fs-s); color: var(--accent); text-decoration: none; }
.tl { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); }
.tl textarea { border: 1px solid var(--line); border-radius: 12px; background: var(--surface); color: var(--ink); font: inherit; font-weight: 500; padding: 10px 12px; resize: vertical; min-height: 6em; }
.acts { display: flex; gap: 8px; flex-wrap: wrap; }
.pick { display: flex; gap: 4px; } .pick button { border: 0; background: transparent; font-size: 2.4em; line-height: 1; color: var(--surface-3); cursor: pointer; padding: 2px 4px; } .pick button.on { color: var(--accent); }
@media (max-width: 900px) { .g2 { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 640px) {
  .hb { width: 100%; } .hb > :deep(*) { flex: 1 1 auto; }
  .fr { padding: 11px 12px; gap: 10px; flex-wrap: wrap; } .fr .fm { flex-basis: calc(100% - 3.4em); }
  .cnt { margin-left: 0; } .acts > :deep(*) { flex: 1 1 100%; }
}
</style>
