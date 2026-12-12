<script setup lang="ts">
/**
 * Yetkazib berish kassasi — kassir/operator uchun bitta ekran:
 *   Buyurtmalar (taxta: tayyorlanmoqda → tayyor → yo'lda; kuryerlar navbati; kunlik vaqt ko'rsatkichlari; yopilmagan cheklar)
 *   Yangi buyurtma (telefon orqali: mijozni raqami bo'yicha topish, manzil, taomlar) · Tarix · Kuryerlar.
 * Taxta har 20 soniyada o'zi yangilanadi.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, UiToggle, money, t, toast } from '@restopos/ui'
import { useUi } from '@/stores/ui'
import { hm } from '@/utils/dt'

type Tab = 'board' | 'new' | 'history' | 'couriers'
const TABS: { v: Tab; label: string }[] = [{ v: 'board', label: 'Buyurtmalar' }, { v: 'new', label: 'Yangi buyurtma' }, { v: 'history', label: 'Tarix' }, { v: 'couriers', label: 'Kuryerlar' }]
const ST: Record<string, 'accent' | 'ok' | 'info' | 'neutral' | 'danger'> = { cooking: 'accent', ready: 'ok', way: 'info', done: 'neutral', cancelled: 'danger' }
const TR: Record<string, string> = { foot: '🚶', bike: '🚲', moto: '🛵', car: '🚗' }
const GROUPS = [{ s: 'queue', title: 'Navbatda' }, { s: 'way', title: "Yo'lda" }, { s: 'back', title: 'Qaytmoqda' }, { s: 'break', title: 'Tanaffusda' }, { s: 'off', title: 'Ishda emas' }]
const route = useRoute(), router = useRouter(), ui = useUi()
const meta = ref<any>(null), B = ref<any>(null), Hs = ref<any>(null), all = ref<any[]>([])
const tab = ref<Tab>((TABS.some(x => x.v === route.query.tab) ? route.query.tab : 'board') as Tab)
const sel = ref<any>(null), busy = ref(false), reason = ref(''), cancelling = ref(false)
const day = ref(''), hq = ref('')
const edit = ref<any>(null)
const bq = () => (ui.branch ? { branch_id: ui.branch } : {})
const can = computed(() => meta.value?.can ?? { manage: false, pay: false })
const s = computed(() => B.value?.stats ?? {})
const byState = computed(() => GROUPS.map(g => ({ ...g, list: (B.value?.couriers ?? []).filter((c: any) => c.state === g.s) })).filter(g => g.list.length))
const forSel = computed(() => (B.value?.couriers ?? []).filter((c: any) => sel.value && c.branch_id === sel.value.branch?.id && ['queue', 'back', 'way'].includes(c.state))
  .sort((a: any, b: any) => ['queue', 'back', 'way'].indexOf(a.state) - ['queue', 'back', 'way'].indexOf(b.state)))
const left = (o: any) => (o.left_min >= 0 ? `${o.left_min} daq qoldi` : `${-o.left_min} daq kechikdi`)
const tone = (o: any) => (o.left_min < 0 ? 'bad' : o.left_min <= 10 ? 'warn' : '')
const itemsText = (o: any) => o.items.map((i: any) => `${i.qty} × ${i.name}`).join(', ')
const branchOpts = computed(() => (meta.value?.branches ?? []).map((b: any) => ({ value: b.id, label: b.name })))

async function loadBoard() { B.value = await api.get('/delivery/board', bq()); if (sel.value) { const f = [...B.value.orders, ...B.value.unclosed].find((o: any) => o.id === sel.value.id); if (f) sel.value = f } }
async function loadTab() {
  if (tab.value === 'history') Hs.value = await api.get('/delivery/history', { ...bq(), ...(day.value ? { day: day.value } : {}), ...(hq.value.trim() ? { q: hq.value.trim() } : {}) })
  else if (tab.value === 'couriers') all.value = await api.get('/delivery/couriers', bq())
  else if (tab.value === 'new') await loadMenu()
}
let timer: any = null
onMounted(async () => {
  try { meta.value = await api.get('/delivery/meta'); await loadBoard(); await loadTab() } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') }
  timer = setInterval(() => { if (document.visibilityState === 'visible' && tab.value === 'board') loadBoard().catch(() => {}) }, 20000)
})
onBeforeUnmount(() => clearInterval(timer))
watch(() => ui.branch, async () => { await loadBoard(); loadTab() })
watch(tab, (v) => { router.replace({ query: v === 'board' ? {} : { tab: v } }); loadTab(); if (v === 'board') loadBoard() })
let ht: any = null
watch([day, hq], () => { clearTimeout(ht); ht = setTimeout(loadTab, 250) })

function open(o: any) { sel.value = o; cancelling.value = false; reason.value = '' }
async function act(path: string, body?: any, msg?: string, close = false) {
  busy.value = true
  try { sel.value = await api.post(`/delivery/orders/${sel.value.id}/${path}`, body); if (msg) toast(msg); await loadBoard(); if (tab.value === 'history') loadTab(); if (close) sel.value = null }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function setState(c: any, state: string) {
  try { await api.post(`/delivery/couriers/${c.id}/state`, { state }); await loadBoard(); if (tab.value === 'couriers') loadTab() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
function newCourier() { edit.value = { id: 0, name: '', phone: '', branch_id: ui.branch || meta.value?.branches[0]?.id, transport: 'moto', is_active: true } }
async function saveCourier() {
  const c = edit.value
  try { c.id ? await api.put(`/delivery/couriers/${c.id}`, c) : await api.post('/delivery/couriers', c); edit.value = null; toast('Saqlandi'); await loadBoard(); loadTab() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}

// ---------- yangi buyurtma (operator)
const menu = ref<any[]>([]), cat = ref<number | null>(null), mq = ref('')
const F = ref<any>({ phone: '', name: '', address: '', landmark: '', note: '', pay_method: 'cash', change_from: '' })
const cart = ref<{ p: any; qty: number }[]>([]), known = ref<any>(null), saving = ref(false)
async function loadMenu() { if (menu.value.length) return; try { const m = await api.get<any>('/pos/menu'); menu.value = m.categories; cat.value = m.categories[0]?.id ?? null } catch { toast('Taomnoma ochilmadi — kassa ruxsati kerak', 'danger') } }
const prods = computed(() => {
  const q = mq.value.trim().toLowerCase(), allp = menu.value.flatMap((c: any) => c.products)
  return q ? allp.filter((p: any) => t(p.name, ui.lang).toLowerCase().includes(q)) : (menu.value.find((c: any) => c.id === cat.value)?.products ?? allp)
})
const sum = computed(() => cart.value.reduce((x, i) => x + i.p.price * i.qty, 0))
function add(p: any) { if (p.in_stop_list) { toast('Bu taom hozir yo\'q (stop-list)', 'danger'); return } const i = cart.value.find(x => x.p.id === p.id); i ? i.qty++ : cart.value.push({ p, qty: 1 }) }
function dec(i: any) { i.qty > 1 ? i.qty-- : cart.value.splice(cart.value.indexOf(i), 1) }
let pt: any = null
watch(() => F.value.phone, (v) => {
  clearTimeout(pt); known.value = null
  if (String(v).replace(/\D/g, '').length < 9) return
  pt = setTimeout(async () => { try { const k = await api.get<any>('/delivery/customer', { phone: v }); known.value = k; if (k.name && !F.value.name) F.value.name = k.name } catch { /* topilmasa — yangi mijoz */ } }, 350)
})
function useAddr(a: any) { F.value.address = a.address; F.value.landmark = a.landmark }
async function submit() {
  saving.value = true
  try {
    const o = await api.post<any>('/delivery/orders', { ...F.value, change_from: Number(F.value.change_from || 0), branch_id: ui.branch || meta.value?.branches[0]?.id, items: cart.value.map(i => ({ product_id: i.p.id, qty: i.qty })) })
    toast(`Buyurtma №${o.number} qabul qilindi — ${hm(o.promised_at)} gacha`)
    F.value = { phone: '', name: '', address: '', landmark: '', note: '', pay_method: 'cash', change_from: '' }; cart.value = []; known.value = null; tab.value = 'board'
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { saving.value = false }
}
</script>

<template>
  <div v-if="B" class="dv">
    <header class="hd">
      <div class="ht"><h1>Yetkazib berish</h1><p>Buyurtma qaysi bosqichda, kuryerlardan kim navbatda va kim yo'lda — bitta ekranda. Mijozga va'da: {{ meta.settings.promise_min }} daqiqa.</p></div>
      <div class="hb"><UiButton v-if="can.manage" variant="brand" @click="tab = 'new'"><UiIcon name="plus" :size="15" /> Yangi buyurtma</UiButton></div>
    </header>

    <section class="kpi">
      <div class="k ok"><span class="kl">30 daqiqagacha</span><b>{{ s.fast_pct }}<small>%</small></b></div>
      <div class="k"><span class="kl">30–40 daqiqa</span><b>{{ s.mid_pct }}<small>%</small></b></div>
      <div class="k" :class="{ bad: s.slow_pct > 15 }"><span class="kl">40 daqiqadan ko'p</span><b>{{ s.slow_pct }}<small>%</small></b></div>
      <div class="k hero"><span class="kl">O'rtacha vaqt</span><b>{{ s.avg_min ?? '—' }}<small v-if="s.avg_min != null"> daq</small></b></div>
      <div class="k"><span class="kl">Bugun yetkazildi</span><b>{{ s.count }}</b></div>
      <div class="k" :class="{ bad: s.late }"><span class="kl">Hozir yo'lda va navbatda</span><b>{{ s.active }}</b><small v-if="s.late">{{ s.late }} tasi kechikmoqda</small></div>
    </section>

    <nav class="tabs" role="tablist">
      <button v-for="x in TABS" :key="x.v" type="button" role="tab" :aria-selected="tab === x.v" :class="{ on: tab === x.v }" @click="tab = x.v">{{ x.label }}
        <i v-if="x.v === 'board' && B.orders.length">{{ B.orders.length }}</i></button>
    </nav>

    <!-- ============ TAXTA ============ -->
    <div v-if="tab === 'board'" class="bd">
      <aside class="cr">
        <section v-for="g in byState" :key="g.s" class="cg" :class="g.s">
          <h3>{{ g.title }} <small>{{ g.list.length }}</small></h3>
          <div v-for="(c, i) in g.list" :key="c.id" class="cc">
            <span class="av">{{ g.s === 'queue' ? i + 1 : TR[c.transport] }}</span>
            <span class="fm"><b>{{ c.name }}</b>
              <small v-if="g.s === 'way'">№{{ c.orders.join(', №') }}<template v-if="c.back_min != null"> · {{ c.back_min > 0 ? `${c.back_min} daqiqadan keyin qaytadi` : 'qaytishi kerak edi' }}</template></small>
              <small v-else-if="g.s === 'back'">{{ c.back_min > 0 ? `${c.back_min} daqiqadan keyin keladi` : 'yetib keldi' }}</small>
              <small v-else>{{ TR[c.transport] }} {{ c.since_min }} daq · bugun {{ c.done_today }} ta</small></span>
            <template v-if="can.manage">
              <button v-if="g.s === 'queue'" type="button" class="ib" title="Tanaffusga" :aria-label="`${c.name}: tanaffusga`" @click="setState(c, 'break')">☕</button>
              <button v-if="g.s === 'back' || g.s === 'break' || g.s === 'off'" type="button" class="ib" title="Navbatga" :aria-label="`${c.name}: navbatga`" @click="setState(c, 'queue')">↩</button>
              <button v-if="g.s === 'queue' || g.s === 'break'" type="button" class="ib" title="Ishni tugatdi" :aria-label="`${c.name}: ishni tugatdi`" @click="setState(c, 'off')">⏻</button>
            </template>
          </div>
        </section>
        <UiEmpty v-if="!B.couriers.length" title="Kuryer yo'q" text="«Kuryerlar» tabida qo'shing." />
      </aside>
      <div class="od">
        <section v-if="B.unclosed.length" class="uc">
          <h3>Yopilmagan cheklar <small>yetkazilgan, to'lov belgilanmagan</small></h3>
          <div class="ug"><button v-for="o in B.unclosed" :key="o.id" type="button" class="ub" @click="open(o)"><b>№{{ o.number }}</b><span>{{ money(o.total) }} · {{ o.pay_label }}</span></button></div>
        </section>
        <UiEmpty v-if="!B.orders.length" title="Hozir faol buyurtma yo'q" :text="can.manage ? 'Telefon qilgan mijozning buyurtmasini «Yangi buyurtma»da oling. Sayt va Telegram buyurtmalari o\'zi shu yerga tushadi.' : 'Yangi buyurtma tushsa, shu yerda ko\'rinadi.'" />
        <div v-else class="og">
          <button v-for="o in B.orders" :key="o.id" type="button" class="oc" :class="[o.status, tone(o)]" @click="open(o)">
            <span class="on"><b>№{{ o.number }}</b><time>{{ hm(o.promised_at) }} gacha</time></span>
            <span class="oa">{{ o.address }}</span>
            <span class="oi">{{ itemsText(o) }}</span>
            <span class="of"><UiChip :tone="ST[o.status]">{{ o.status_label }}</UiChip><i :class="tone(o)">{{ left(o) }}</i></span>
            <span v-if="o.courier" class="ok2">{{ o.courier.name }}</span>
          </button>
        </div>
      </div>
    </div>

    <!-- ============ YANGI BUYURTMA ============ -->
    <div v-else-if="tab === 'new'" class="nw">
      <section class="card fmx">
        <h2>Mijoz va manzil</h2>
        <UiInput v-model="F.phone" label="Telefon" placeholder="+998 90 123 45 67" />
        <p v-if="known?.orders" class="kn">Doimiy mijoz: {{ known.orders }} marta buyurtma bergan.</p>
        <UiInput v-model="F.name" label="Ismi" />
        <div v-if="known?.addresses.length" class="ads"><button v-for="(a, i) in known.addresses" :key="i" type="button" :class="{ on: F.address === a.address }" @click="useAddr(a)">{{ a.address }}</button></div>
        <UiInput v-model="F.address" label="Manzil" placeholder="Ko'cha, uy, xonadon" />
        <UiInput v-model="F.landmark" label="Mo'ljal" placeholder="Podyezd, qavat, kod" />
        <UiInput v-model="F.note" label="Izoh" placeholder="Masalan: achchiq bo'lmasin" />
        <div class="lb">To'lov</div>
        <div class="per"><button v-for="p in meta.pay" :key="p.code" type="button" :class="{ on: F.pay_method === p.code }" @click="F.pay_method = p.code">{{ p.label }}</button></div>
        <UiInput v-if="F.pay_method === 'cash'" v-model="F.change_from" type="number" label="Qaytim qaysi puldan" suffix="so'm" placeholder="200000" />
      </section>
      <section class="card mn">
        <div class="mh"><label class="sr"><UiIcon name="search" :size="16" /><input v-model="mq" type="search" placeholder="Taom qidirish…" aria-label="Taom qidirish" /></label></div>
        <div v-if="!mq" class="cats"><button v-for="c in menu" :key="c.id" type="button" :class="{ on: cat === c.id }" @click="cat = c.id">{{ t(c.name, ui.lang) }}</button></div>
        <div class="pg"><button v-for="p in prods" :key="p.id" type="button" class="pb" :class="{ off: p.in_stop_list }" @click="add(p)"><b>{{ t(p.name, ui.lang) }}</b><span>{{ money(p.price) }}</span></button></div>
      </section>
      <section class="card ct">
        <h2>Buyurtma <small v-if="cart.length">{{ cart.length }} xil</small></h2>
        <p v-if="!cart.length" class="mt">Taomni bosing — shu yerga qo'shiladi.</p>
        <div v-for="i in cart" :key="i.p.id" class="ci"><span class="fm"><b>{{ t(i.p.name, ui.lang) }}</b><small>{{ money(i.p.price * i.qty) }}</small></span>
          <span class="stp"><button type="button" aria-label="Kamaytirish" @click="dec(i)">−</button><b>{{ i.qty }}</b><button type="button" aria-label="Ko'paytirish" @click="i.qty++">+</button></span></div>
        <div class="tt"><span>Jami</span><b>{{ money(sum) }} so'm</b></div>
        <UiButton variant="brand" :disabled="saving || !cart.length" @click="submit">Buyurtmani qabul qilish</UiButton>
      </section>
    </div>

    <!-- ============ TARIX ============ -->
    <template v-else-if="tab === 'history'">
      <div class="tb">
        <label class="sr"><UiIcon name="search" :size="16" /><input v-model="hq" type="search" placeholder="Manzil, telefon, kuryer, buyurtma raqami…" aria-label="Qidirish" /></label>
        <input v-model="day" type="date" class="dt" aria-label="Sana" />
      </div>
      <section v-if="Hs?.couriers.length" class="card"><h2>Kuryerlar <small>shu kunda</small></h2>
        <div class="cs"><span v-for="c in Hs.couriers" :key="c.name"><b>{{ c.name }}</b> {{ c.count }} ta · o'rtacha {{ c.avg_min }} daq</span></div></section>
      <UiEmpty v-if="Hs && !Hs.rows.length" title="Bu kunda yetkazish yo'q" text="Boshqa sanani tanlang." />
      <section v-else-if="Hs" class="card ls">
        <button v-for="o in Hs.rows" :key="o.id" type="button" class="hr" @click="open(o)">
          <b class="hn">№{{ o.number }}</b>
          <span class="fm"><b>{{ o.address }}</b><small>{{ itemsText(o) }}</small></span>
          <span class="hc">{{ o.courier?.name ?? '—' }}</span>
          <UiChip v-if="o.status === 'cancelled'" tone="danger">bekor</UiChip>
          <UiChip v-else :tone="o.minutes <= 30 ? 'ok' : o.minutes <= 40 ? 'neutral' : 'danger'">{{ o.minutes }} daq</UiChip>
          <UiChip v-if="o.status === 'done' && !o.paid" tone="warn">chek yopilmagan</UiChip>
          <time class="tm">{{ hm(o.delivered_at || o.created_at) }}</time>
        </button>
      </section>
    </template>

    <!-- ============ KURYERLAR ============ -->
    <template v-else>
      <div class="ab"><p>Kuryer telefon raqami xodimniki bilan bir xil bo'lsa, u o'z telefonida «Mening buyurtmalarim» sahifasini ko'radi: navbatga turadi va «Yetkazdim» ni bosadi.</p>
        <UiButton v-if="can.manage" variant="brand" @click="newCourier"><UiIcon name="plus" :size="15" /> Kuryer qo'shish</UiButton></div>
      <UiEmpty v-if="!all.length" title="Kuryer hali yo'q" text="Kuryerlarni qo'shing — keyin buyurtmani ularga bir bosishda berasiz." />
      <section v-else class="card ls">
        <div v-for="c in all" :key="c.id" class="hr st" :class="{ off: !c.is_active }">
          <span class="av">{{ TR[c.transport] }}</span>
          <span class="fm"><b>{{ c.name }}</b><small>{{ c.branch }} · {{ c.transport_label }}<template v-if="c.phone"> · {{ c.phone }}</template><template v-if="c.user_id"> · o'z sahifasi bor</template></small></span>
          <UiChip :tone="c.state === 'queue' ? 'ok' : c.state === 'off' ? 'neutral' : 'info'">{{ c.is_active ? c.state_label : 'o\'chirilgan' }}</UiChip>
          <button v-if="can.manage" type="button" class="ib" title="Tahrirlash" :aria-label="`${c.name}: tahrirlash`" @click="edit = { ...c }"><UiIcon name="edit" :size="15" /></button>
        </div>
      </section>
    </template>

    <!-- buyurtma kartasi -->
    <UiDrawer :open="!!sel" :title="sel ? `Buyurtma №${sel.number}` : ''" width="520px" no-guard @close="sel = null">
      <div v-if="sel" class="dw">
        <div class="sth"><UiChip :tone="ST[sel.status]">{{ sel.status_label }}</UiChip><b v-if="sel.status !== 'done' && sel.status !== 'cancelled'" :class="tone(sel)">{{ hm(sel.promised_at) }} gacha · {{ left(sel) }}</b>
          <b v-else-if="sel.minutes != null">{{ sel.minutes }} daqiqada yetkazildi</b></div>
        <dl class="pp">
          <div class="w"><dt>Manzil</dt><dd>{{ sel.address }}<small v-if="sel.landmark">{{ sel.landmark }}</small></dd></div>
          <div><dt>Mijoz</dt><dd>{{ sel.name || '—' }}<small>{{ sel.phone }}</small></dd></div>
          <div><dt>To'lov</dt><dd>{{ money(sel.total) }} so'm<small>{{ sel.pay_label }}{{ sel.paid ? ' · to\'langan' : '' }}<template v-if="sel.change_from"> · qaytim {{ money(sel.change_from) }} dan</template></small></dd></div>
          <div><dt>Qayerdan</dt><dd>{{ sel.source_label }}<small>{{ hm(sel.created_at) }} da olindi</small></dd></div>
          <div v-if="sel.courier"><dt>Kuryer</dt><dd>{{ sel.courier.name }}<small v-if="sel.picked_at">{{ hm(sel.picked_at) }} da oldi</small></dd></div>
        </dl>
        <ul class="its"><li v-for="(i, n) in sel.items" :key="n"><span>{{ i.name }}</span><b>× {{ i.qty }}</b></li></ul>
        <p v-if="sel.note" class="cm">{{ sel.note }}</p>
        <p v-if="sel.cancel_reason" class="cm">Bekor qilish sababi: {{ sel.cancel_reason }}</p>
        <template v-if="can.manage">
          <UiButton v-if="sel.status === 'cooking'" variant="secondary" :disabled="busy" @click="act('ready', undefined, 'Tayyor deb belgilandi')"><UiIcon name="check" :size="15" /> Tayyor bo'ldi</UiButton>
          <template v-if="['cooking', 'ready', 'way'].includes(sel.status)">
            <div class="lb">{{ sel.status === 'way' ? 'Boshqa kuryerga berish' : 'Kuryerga berish' }}</div>
            <p v-if="!forSel.length" class="mt">Bu filialda bo'sh kuryer yo'q.</p>
            <div class="cl"><button v-for="(c, i) in forSel.filter((x: any) => x.id !== sel.courier?.id)" :key="c.id" type="button" class="cb" :class="{ first: i === 0 && c.state === 'queue' }" :disabled="busy" @click="act('assign', { courier_id: c.id }, `№${sel.number} → ${c.name}`)">
              <span>{{ TR[c.transport] }} {{ c.name }}</span><small>{{ c.state === 'queue' ? (i === 0 ? 'navbatda birinchi' : 'navbatda') : c.state === 'back' ? 'qaytmoqda' : `yo'lda (№${c.orders.join(', №')})` }}</small></button></div>
          </template>
          <div v-if="sel.status === 'way'" class="acts">
            <UiButton variant="brand" :disabled="busy" @click="act('done', undefined, 'Yetkazildi')"><UiIcon name="check" :size="15" /> Yetkazildi</UiButton>
            <UiButton variant="ghost" :disabled="busy" @click="act('unassign', undefined, 'Kuryerdan qaytarib olindi')">Qaytarib olish</UiButton>
          </div>
          <template v-if="sel.status === 'done' && !sel.paid && can.pay">
            <div class="lb">Chekni yopish — mijoz qanday to'ladi?</div>
            <div class="acts"><UiButton v-for="p in meta.pay" :key="p.code" :variant="p.code === sel.pay_method ? 'brand' : 'secondary'" :disabled="busy" @click="act('close', { payment_method: p.code }, 'Chek yopildi')">{{ p.label }}</UiButton></div>
          </template>
          <template v-if="['cooking', 'ready', 'way'].includes(sel.status)">
            <UiButton v-if="!cancelling" variant="ghost" @click="cancelling = true"><UiIcon name="x" :size="15" /> Bekor qilish</UiButton>
            <template v-else><UiInput v-model="reason" label="Bekor qilish sababi" placeholder="Mijoz rad etdi" />
              <UiButton variant="secondary" :disabled="busy" @click="act('cancel', { reason }, 'Bekor qilindi', true)">Bekor qilishni tasdiqlash</UiButton></template>
          </template>
        </template>
      </div>
    </UiDrawer>

    <UiDrawer :open="!!edit" :title="edit?.id ? 'Kuryer' : 'Yangi kuryer'" width="440px" no-guard @close="edit = null">
      <div v-if="edit" class="dw">
        <UiInput v-model="edit.name" label="Ism familiya" />
        <UiInput v-model="edit.phone" label="Telefon" placeholder="+998 90 123 45 67" />
        <UiSelect v-model="edit.branch_id" :options="branchOpts" label="Filial" />
        <UiSelect v-model="edit.transport" :options="meta.transports.map((x: any) => ({ value: x.code, label: x.label }))" label="Transport" />
        <UiToggle v-model="edit.is_active" label="Ishlaydi" />
        <UiButton variant="brand" @click="saveCourier">Saqlash</UiButton>
      </div>
    </UiDrawer>
  </div>
</template>

<style scoped>
.dv { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.hb { display: flex; gap: 8px; flex-wrap: wrap; }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 9.5em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; } .k b small { font-size: .55em; color: var(--muted); font-weight: 700; }
.k > small { font-size: var(--fs-s); color: var(--danger); font-weight: 700; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero b small { color: rgba(255, 255, 255, .85); }
.k.ok b { color: var(--ok); } .k.bad b { color: var(--danger); }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--accent); color: #fff; border-radius: 99px; padding: 1px 7px; }
.bd { display: grid; grid-template-columns: minmax(16em, 20em) minmax(0, 1fr); gap: 14px; align-items: start; }
.cr { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.cg { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 4px 0 6px; min-width: 0; }
.cg h3, .uc h3 { margin: 0; padding: 10px 14px 6px; font-size: var(--fs-s); font-weight: 800; display: flex; gap: 6px; align-items: baseline; } .cg h3 small, .uc h3 small { color: var(--muted); font-weight: 700; font-size: var(--fs-xs); }
.cc { display: flex; align-items: center; gap: 8px; padding: 7px 10px 7px 14px; min-width: 0; }
.av { width: 2.1em; height: 2.1em; border-radius: 50%; flex-shrink: 0; display: grid; place-items: center; font-weight: 800; background: var(--surface-3); color: var(--ink-2); }
.cg.queue .av { background: var(--ok-tint); color: var(--ok); } .cg.way .av { background: var(--info-tint); } .cg.off { opacity: .7; }
.fm { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .fm b { font-weight: 700; overflow-wrap: anywhere; line-height: 1.3; } .fm small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; overflow-wrap: anywhere; }
.ib { width: 2.3em; height: 2.3em; flex-shrink: 0; border: 0; border-radius: 10px; background: transparent; color: var(--muted); cursor: pointer; display: grid; place-items: center; font: inherit; } .ib:hover { background: var(--surface-3); color: var(--ink); }
.od { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.uc { background: var(--warn-tint); border: 1px solid color-mix(in srgb, var(--warn) 40%, var(--line)); border-radius: var(--radius-l); padding-bottom: 10px; }
.ug { display: flex; gap: 8px; flex-wrap: wrap; padding: 0 14px; } .ub { border: 0; border-radius: 12px; background: var(--surface); color: var(--ink); font: inherit; padding: 8px 12px; cursor: pointer; display: flex; flex-direction: column; align-items: flex-start; gap: 2px; } .ub span { font-size: var(--fs-s); color: var(--muted); }
.og { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 15em), 1fr)); gap: 10px; }
.oc { display: flex; flex-direction: column; gap: 6px; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); font: inherit; color: var(--ink); text-align: left; cursor: pointer; min-width: 0; }
.oc.ready { border-color: color-mix(in srgb, var(--ok) 45%, var(--line)); } .oc.way { border-color: color-mix(in srgb, var(--info) 45%, var(--line)); } .oc.bad { border-color: color-mix(in srgb, var(--danger) 45%, var(--line)); }
.oc:hover { border-color: var(--accent); }
.on { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; } .on b { font: 700 var(--fs-xl)/1.1 var(--font-display); } .on time { font-size: var(--fs-s); font-weight: 800; color: var(--ink-2); white-space: nowrap; }
.oa { font-weight: 700; font-size: var(--fs-s); line-height: 1.35; overflow-wrap: anywhere; }
.oi { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.of { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; } .of i { font-style: normal; font-size: var(--fs-s); font-weight: 800; color: var(--ok); } .of i.warn { color: var(--warn-ink); } .of i.bad { color: var(--danger); }
.ok2 { font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; display: flex; flex-direction: column; }
.card h2 { margin: 0; padding: 12px 16px 8px; font-size: var(--fs-l); font-weight: 800; display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; } .card h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; }
.nw { display: grid; grid-template-columns: minmax(17em, 22em) minmax(0, 1fr) minmax(15em, 19em); gap: 14px; align-items: start; }
.fmx { padding: 0 16px 16px; gap: 10px; } .fmx h2 { padding-left: 0; }
.kn { margin: 0; font-size: var(--fs-s); font-weight: 700; color: var(--ok); }
.ads { display: flex; flex-direction: column; gap: 6px; } .ads button { border: 1px solid var(--line); background: var(--surface-2); color: var(--ink); border-radius: 10px; padding: 8px 10px; font: inherit; font-size: var(--fs-s); text-align: left; cursor: pointer; } .ads button.on { border-color: var(--accent); background: var(--accent-tint); }
.lb { font-size: var(--fs-s); font-weight: 800; color: var(--ink-2); }
.per { display: inline-flex; gap: 4px; padding: 3px; border-radius: 12px; background: var(--surface-2); align-self: flex-start; flex-wrap: wrap; }
.per button { border: 0; background: transparent; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); padding: 7px 12px; border-radius: 9px; cursor: pointer; } .per button.on { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
.mn { padding: 12px; gap: 10px; } .mh { display: flex; }
.sr { flex: 1 1 14em; min-width: 0; display: flex; align-items: center; gap: 8px; padding: 0 12px; min-height: 2.9em; border-radius: 12px; background: var(--surface); border: 1px solid var(--line); color: var(--muted); }
.sr input { flex: 1; min-width: 0; border: 0; background: transparent; font: inherit; color: var(--ink); outline: 0; }
.cats { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; } .cats::-webkit-scrollbar { display: none; }
.cats button { border: 0; background: var(--surface-2); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; padding: 8px 12px; border-radius: 10px; cursor: pointer; white-space: nowrap; } .cats button.on { background: var(--accent); color: #fff; }
.pg { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 9.5em), 1fr)); gap: 8px; }
.pb { border: 1px solid var(--line); background: var(--surface-2); color: var(--ink); border-radius: 12px; padding: 10px; min-height: 4.6em; font: inherit; text-align: left; cursor: pointer; display: flex; flex-direction: column; justify-content: space-between; gap: 6px; min-width: 0; }
.pb b { font-size: var(--fs-s); line-height: 1.25; overflow-wrap: anywhere; } .pb span { font-size: var(--fs-s); color: var(--muted); font-weight: 700; } .pb:hover { border-color: var(--accent); } .pb.off { opacity: .45; }
.ct { padding: 0 16px 16px; gap: 8px; } .ct h2 { padding-left: 0; }
.ci { display: flex; align-items: center; gap: 8px; padding: 6px 0; border-top: 1px solid var(--line-2); }
.stp { display: inline-flex; align-items: center; gap: 2px; background: var(--surface-2); border-radius: 10px; flex-shrink: 0; } .stp button { width: 2.2em; height: 2.2em; border: 0; background: transparent; color: var(--ink); font: inherit; font-size: 1.1em; cursor: pointer; } .stp b { min-width: 1.6em; text-align: center; }
.tt { display: flex; justify-content: space-between; align-items: baseline; padding: 10px 0 4px; border-top: 1px solid var(--line); font-weight: 700; } .tt b { font: 700 var(--fs-xl)/1 var(--font-display); }
.mt { color: var(--muted); margin: 0; font-size: var(--fs-s); line-height: 1.45; }
.tb { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.dt { min-height: 2.9em; border-radius: 12px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; padding: 0 12px; }
.cs { display: flex; gap: 8px; flex-wrap: wrap; padding: 0 16px 12px; } .cs span { padding: 6px 12px; border-radius: 10px; background: var(--surface-2); font-size: var(--fs-s); color: var(--ink-2); }
.hr { display: flex; align-items: center; gap: 10px; width: 100%; padding: 10px 16px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; text-align: left; color: var(--ink); min-width: 0; flex-wrap: wrap; } button.hr { cursor: pointer; } button.hr:hover { background: var(--surface-2); }
.ls .hr:first-child { border-top: 0; } .hr.off { opacity: .55; }
.hn { font: 700 var(--fs-l)/1 var(--font-display); min-width: 4em; } .hr .fm { flex: 1 1 12em; } .hc { font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); min-width: 9em; }
.tm { font-size: var(--fs-s); color: var(--muted); font-weight: 700; white-space: nowrap; min-width: 3.4em; text-align: right; }
.ab { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; } .ab p { flex: 1 1 320px; margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; max-width: 62em; }
.dw { display: flex; flex-direction: column; gap: 12px; }
.sth { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; } .sth b.bad { color: var(--danger); } .sth b.warn { color: var(--warn-ink); }
.pp { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 0; } .pp .w { grid-column: 1 / -1; }
.pp div { padding: 9px 12px; border-radius: 12px; background: var(--surface-2); min-width: 0; } .pp dt { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .pp dd { margin: 2px 0 0; font-weight: 800; overflow-wrap: anywhere; } .pp dd small { display: block; font-weight: 600; color: var(--muted); font-size: var(--fs-s); }
.its { list-style: none; margin: 0; padding: 0; } .its li { display: flex; justify-content: space-between; gap: 10px; padding: 7px 0; border-top: 1px solid var(--line-2); } .its li:first-child { border-top: 0; }
.cm { margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); line-height: 1.45; overflow-wrap: anywhere; }
.cl { display: flex; flex-direction: column; gap: 6px; }
.cb { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 11px 14px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; font-weight: 700; cursor: pointer; text-align: left; flex-wrap: wrap; }
.cb small { font-weight: 600; color: var(--muted); font-size: var(--fs-s); } .cb.first { border-color: var(--accent); background: var(--accent-tint); } .cb:hover { border-color: var(--accent); }
.acts { display: flex; gap: 8px; flex-wrap: wrap; }
@media (max-width: 1180px) { .nw { grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr); } .nw .ct { grid-column: 1 / -1; } }
@media (max-width: 860px) { .bd { grid-template-columns: minmax(0, 1fr); } .od { order: -1; } .nw { grid-template-columns: minmax(0, 1fr); } .hc { min-width: 0; } }
@media (max-width: 640px) { .hb { width: 100%; } .hb > :deep(*) { flex: 1 1 auto; } .hr { padding: 10px 12px; } .acts > :deep(*) { flex: 1 1 auto; } }
</style>
