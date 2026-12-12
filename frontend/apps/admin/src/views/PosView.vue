<script setup lang="ts">
/**
 * Kassa — planshet/telefon uchun: katta tugmalar, 3 bosqich: taom → savat → to'lov.
 * IT tushunmaydigan kassir uchun: minimal matn, katta raqamlar, xato bo'lsa oddiy tilda.
 * v66: internet uzilsa ham sotuv davom etadi — chek shu qurilmada saqlanadi va internet qaytgach o'zi yuboriladi;
 *      kiosk / Telegram / sayt buyurtmalari «To'lov kutmoqda» qatorida; Uzum Tezkor / Yandex Eats — manba sifatida.
 */
import { dmyHm, hm } from '@/utils/dt'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { OFFLINE_METHODS, cached, dropFailed, enqueue, flush, goOffline, isNetErr, net, nextLocalNo, uid, type OffOrder } from '@/composables/offline'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, money, t, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { useUi } from '@/stores/ui'
import ShiftPanel from '@/components/pos/ShiftPanel.vue'

const a = useAuth(), ui = useUi()
const menu = ref<any>({ categories: [], payment_methods: [], order_types: [] })
const activeCat = ref<number | null>(null)
const q = ref('')
const cart = ref<{ product: any; qty: number }[]>([])
const orderType = ref('takeaway')
const tableNo = ref('')
const phone = ref('')
const discount = ref(0)
const discountReason = ref('')
const shift = ref<any>(null)
const summary = ref<any>(null)
const orders = ref<any[]>([])
const paying = ref(false)
const payDrawer = ref(false)
const ordersDrawer = ref(false)
const shiftDrawer = ref(false)
const payLink = ref<string | null>(null)
const lastPaid = ref<any>(null)
const orderSource = ref('pos')                       // v66: pos | uzum | yandex
const payTarget = ref<any>(null)                     // to'lanayotgan tayyor buyurtma (kiosk, Telegram, sayt)
const waiting = ref<any[]>([])

const products = computed(() => {
  const cat = menu.value.categories.find((c: any) => c.id === activeCat.value)
  const all = cat ? cat.products : menu.value.categories.flatMap((c: any) => c.products)
  const qq = q.value.toLowerCase()
  return qq ? menu.value.categories.flatMap((c: any) => c.products).filter((p: any) => t(p.name, ui.lang).toLowerCase().includes(qq)) : all
})
const subtotal = computed(() => cart.value.reduce((s, i) => s + i.product.price * i.qty, 0))
// CRM: telefon/promokod kiritilsa — server hisoblaydi (mijoz kartasi, aksiya, bonus)
const crmOn = computed(() => a.hasModule('crm'))
const promoCode = ref('')
const useBonus = ref(false)
const quote = ref<any>(null)
let qTimer: any = null
async function reQuote() {
  if (!crmOn.value || !cart.value.length || (phone.value.replace(/\D/g, '').length < 9 && !promoCode.value.trim())) { quote.value = null; return }
  try {
    quote.value = await api.post('/crm/quote', { phone: phone.value, promo_code: promoCode.value, manual_discount: Number(discount.value || 0),
      use_bonus: useBonus.value ? null : 0, items: cart.value.map(i => ({ product_id: i.product.id, qty: i.qty })) })
  } catch { quote.value = null }
}
watch([phone, promoCode, useBonus, discount, () => cart.value.map(i => i.qty + ':' + i.product.id).join()], () => { clearTimeout(qTimer); qTimer = setTimeout(reQuote, 300) })
const total = computed(() => quote.value ? quote.value.total : Math.max(0, subtotal.value - Number(discount.value || 0)))
const count = computed(() => cart.value.reduce((s, i) => s + i.qty, 0))
const METHOD_ICON: Record<string, string> = { cash: 'receipt', card: 'box', click: 'globe', payme: 'globe', uzum: 'globe', transfer: 'chart', aggregator: 'truck' }
const aggs = computed<any[]>(() => menu.value.aggregators ?? [])
const isAgg = computed(() => aggs.value.some(x => x.code === orderSource.value))
/** To'lov usullari: agregator buyurtmasida «Agregator orqali» birinchi; internet yo'q bo'lsa Click/Payme o'chiq */
const methods = computed(() => {
  const all = (menu.value.payment_methods ?? []) as any[]
  const agg = !payTarget.value && isAgg.value
  const list = agg ? [...all.filter(m => m.code === 'aggregator'), ...all.filter(m => ['cash', 'card'].includes(m.code))] : all.filter(m => m.code !== 'aggregator')
  return list.map(m => ({ ...m, off: !net.online && !OFFLINE_METHODS.includes(m.code) }))
})
const payTotal = computed(() => (payTarget.value ? payTarget.value.total : total.value))
const types = computed(() => (menu.value.order_types ?? []).filter((x: any) => net.online || x.code !== 'delivery'))
const SRC: Record<string, string> = { kiosk: 'Kiosk', telegram: 'Telegram', site: 'Sayt', call: 'Call-markaz', uzum: 'Uzum', yandex: 'Yandex' }

async function load() {
  menu.value = await cached('pos.menu', () => api.get('/pos/menu'))
  activeCat.value = menu.value.categories[0]?.id ?? null
  shift.value = await cached('pos.shift', () => api.get('/pos/shift')).catch(() => shift.value)
  summary.value = await cached('pos.summary', () => api.get('/pos/summary')).catch(() => summary.value)
  loadWaiting()
}
async function loadWaiting() {
  if (!net.online || document.visibilityState !== 'visible') return
  try { waiting.value = await api.get('/pos/orders', { status: 'open', source: 'kiosk,telegram,site', today: true, branch_id: ui.branch || undefined }) }
  catch (e) { if (isNetErr(e)) goOffline() }
}
let wTimer = 0
onMounted(() => { load(); wTimer = window.setInterval(loadWaiting, 20_000) })
onBeforeUnmount(() => clearInterval(wTimer))
// internet qaytdi — navbat yuboriladi va raqamlar yangilanadi
watch(() => net.online, async (on) => {
  if (!on) return
  const n = await flush()
  if (n) toast(`Internet qaytdi — ${n} ta chek serverga yuborildi ✓`)
  summary.value = await cached('pos.summary', () => api.get('/pos/summary')).catch(() => summary.value)
  shift.value = await cached('pos.shift', () => api.get('/pos/shift')).catch(() => shift.value)
  loadWaiting()
})

function add(p: any) {
  if (p.in_stop_list) { toast('Bu taom hozir yo\'q (stop-list)', 'danger'); return }
  const i = cart.value.find(x => x.product.id === p.id)
  i ? i.qty++ : cart.value.push({ product: p, qty: 1 })
}
function dec(i: any) { i.qty > 1 ? i.qty-- : cart.value.splice(cart.value.indexOf(i), 1) }

function resetCart() {
  cart.value = []; discount.value = 0; discountReason.value = ''; tableNo.value = ''; phone.value = ''; promoCode.value = ''; useBonus.value = false; quote.value = null
  payDrawer.value = false; orderSource.value = 'pos'
}
/** Internetsiz sotuv: chek shu qurilmada saqlanadi, internet qaytgach serverga ketadi */
function offlineSale(method: string, cid: string) {
  const items = cart.value.map(i => ({ product_id: i.product.id, name: t(i.product.name, 'uz'), qty: i.qty, price: i.product.price }))
  const disc = Math.min(Number(discount.value || 0), subtotal.value)
  const o: OffOrder = {
    client_id: cid, created_at: new Date().toISOString(), items, payment_method: method,
    type: orderType.value === 'delivery' ? 'takeaway' : orderType.value, branch_id: ui.branch || shift.value?.branch_id || null, shift_id: shift.value?.id ?? null,
    table_no: tableNo.value, customer_phone: phone.value, note: '', discount: disc, discount_reason: discountReason.value, source: orderSource.value,
    local_no: nextLocalNo(), total: Math.max(0, subtotal.value - disc), cashier_id: a.me?.id ?? null, cashier: a.me?.full_name ?? '',
  }
  enqueue(o)
  lastPaid.value = { number: o.local_no, offline: true, paid_at: o.created_at, payment_method: method, discount: disc, total: o.total,
    items: items.map(i => ({ name: i.name, qty: i.qty, line_total: i.price * i.qty })) }
  if (summary.value) summary.value = { ...summary.value, total: summary.value.total + o.total, orders: summary.value.orders + 1 }
  resetCart()
  toast(`Chek ${o.local_no} saqlandi — internet qaytganda o'zi yuboriladi`, 'info')
}
async function pay(method: string) {
  if (payTarget.value) return payExisting(method)
  if (!cart.value.length) return
  if (!net.online && !OFFLINE_METHODS.includes(method)) { toast('Internet yo\'q — naqd yoki karta bilan oling', 'danger'); return }
  if (!net.online && Number(discount.value) > 0 && menu.value.discount_reason_required && !discountReason.value.trim()) { toast('Chegirma sababini yozing', 'danger'); return }
  const cid = uid()
  if (!net.online) { offlineSale(method, cid); return }
  paying.value = true
  try {
    const o = await api.post('/pos/orders', { items: cart.value.map(i => ({ product_id: i.product.id, qty: i.qty })), type: orderType.value,
      table_no: tableNo.value, customer_phone: phone.value, discount: Number(discount.value || 0), discount_reason: discountReason.value,
      source: orderSource.value, client_id: cid })
    if (quote.value) {
      await api.post(`/crm/orders/${o.id}/attach`, { phone: phone.value, promo_code: promoCode.value, manual_discount: Number(discount.value || 0),
        use_bonus: useBonus.value ? quote.value.bonus : 0 })
    }
    if (method === 'click' || method === 'payme') {
      const link = await api.post('/payments/link', { order_id: o.id, provider: method }).catch(() => null)
      if (link?.ok) { payLink.value = link.url; window.open(link.url, '_blank') }
      else if (link && !link.ok) toast(link.error, 'danger')
    }
    const paid = await api.post(`/pos/orders/${o.id}/pay`, { payment_method: method })
    lastPaid.value = paid
    resetCart()
    summary.value = await cached('pos.summary', () => api.get('/pos/summary')).catch(() => summary.value)
    toast(`Buyurtma #${paid.number} — ${money(paid.total)} ✓`)
  } catch (e: any) {
    // internet so'rov o'rtasida uzildi — chek yo'qolmaydi: o'sha belgi bilan navbatga (server ikki marta yozmaydi)
    if (isNetErr(e) && OFFLINE_METHODS.includes(method)) { goOffline(); offlineSale(method, cid) }
    else toast(e.detail ?? 'To\'lov o\'tmadi', 'danger')
  } finally { paying.value = false }
}
/** Kiosk / Telegram / sayt buyurtmasini to'lash */
function openPay(o: any) { payTarget.value = o; payDrawer.value = true }
function closePay() { payDrawer.value = false; payTarget.value = null }
async function payExisting(method: string) {
  const o = payTarget.value
  if (!net.online) { toast('Internet yo\'q — bu buyurtmani internet qaytgach to\'laysiz', 'danger'); return }
  paying.value = true
  try {
    const paid = await api.post(`/pos/orders/${o.id}/pay`, { payment_method: method })
    lastPaid.value = paid; closePay()
    waiting.value = waiting.value.filter(x => x.id !== o.id)
    summary.value = await cached('pos.summary', () => api.get('/pos/summary')).catch(() => summary.value)
    toast(`Buyurtma #${paid.number} to'landi — oshxonaga ketdi ✓`)
  } catch (e: any) { if (isNetErr(e)) goOffline(); toast(e.detail ?? 'To\'lov o\'tmadi', 'danger') } finally { paying.value = false }
}

async function openOrders() {
  ordersDrawer.value = true
  try { orders.value = await api.get('/pos/orders', { today: true }) } catch (e) { if (isNetErr(e)) goOffline() }
}
async function cancelOrder(o: any) {
  const reason = prompt('Bekor qilish sababi (majburiy):'); if (reason === null) return
  if (reason.trim().length < 3) { toast('Bekor qilish sababini yozing', 'danger'); return }
  try {
    await api.post(`/pos/orders/${o.id}/cancel`, { reason })
    waiting.value = waiting.value.filter(x => x.id !== o.id)
    if (ordersDrawer.value) await openOrders()
    summary.value = await api.get('/pos/summary')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function onShiftChanged(s: any) { shift.value = s; summary.value = await cached('pos.summary', () => api.get('/pos/summary')).catch(() => summary.value) }
function openShift() {
  if (!net.online) { toast('Smenani ochish va topshirish uchun internet kerak', 'danger'); return }
  if (shift.value && net.queue.length) { toast(`Avval ${net.queue.length} ta oflayn chek serverga yuborilsin — bir daqiqa kuting`, 'danger'); flush(); return }
  shiftDrawer.value = true
}
// kassaga kirim / chiqim (xarajat, inkassatsiya, maydalash)
const moveOpen = ref(false), move = ref({ kind: 'out', amount: '' as number | '', reason: '' })
const MOVE_REASONS = { out: ['Inkassatsiya (rahbarga)', 'Xarajat: non/suv', 'Bozorlik', 'Taksi/yetkazish'], in: ['Maydalash uchun pul', 'Qarz qaytarildi', 'Boshqa kirim'] } as Record<string, string[]>
async function saveMove() {
  try {
    shift.value = await api.post(`/pos/shift/${shift.value.id}/move`, { kind: move.value.kind, amount: Number(move.value.amount || 0), reason: move.value.reason })
    moveOpen.value = false; toast(move.value.kind === 'in' ? 'Kirim yozildi' : 'Chiqim yozildi'); move.value = { kind: 'out', amount: '', reason: '' }
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const PM: Record<string, string> = { cash: 'Naqd', card: 'Karta', click: 'Click', payme: 'Payme', uzum: 'Uzum', transfer: "O'tkazma", aggregator: 'Agregator' }
const esc = (x: string) => String(x).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c] as string))
function printReceipt(o: any) {
  const html = `<pre style="font:14px/1.4 monospace;padding:12px;margin:0">${esc(a.me?.tenant.name ?? '')}\nBuyurtma ${o.offline ? o.number + ' (oflayn)' : '#' + o.number}\n${dmyHm(o.paid_at)}\n${'-'.repeat(32)}\n` +
    o.items.map((i: any) => `${esc(i.name)} x${i.qty}\n${' '.repeat(20)}${money(i.line_total)}`).join('\n') +
    `\n${'-'.repeat(32)}\n${o.discount ? 'Chegirma: -' + money(o.discount) + '\n' : ''}JAMI: ${money(o.total)}\nTo'lov: ${PM[o.payment_method] ?? o.payment_method}\n\nRahmat! Yana kutamiz.</pre>`
  // Windows kassa dasturi (v66): chek oynasiz, to'g'ridan-to'g'ri printerga
  const desk = (window as any).restoposDesktop
  if (desk?.printHtml) { desk.printHtml(html).then((r: any) => r?.ok === false && toast(r.error || 'Printer topilmadi', 'danger')); return }
  const w = window.open('', '_blank', 'width=380,height=600'); if (!w) return
  w.document.write(html); w.document.close(); w.print()
}
</script>

<template>
  <div class="pos">
    <header class="bar">
      <div v-if="summary" class="sum">
        <span><b>{{ money(summary.total) }}</b><small>bugun</small></span>
        <span><b>{{ summary.orders }}</b><small>chek</small></span>
        <span><b>{{ money(summary.avg_check) }}</b><small>o'rtacha</small></span>
      </div>
      <div class="sp"></div>
      <span v-if="!net.online" class="offc" role="status"><i></i>Internet yo'q — sotuv davom etadi<b v-if="net.queue.length">{{ net.queue.length }} ta chek navbatda</b></span>
      <span v-else-if="net.queue.length" class="offc q" role="status"><i></i>Cheklar yuborilmoqda · {{ net.queue.length }}</span>
      <UiChip v-if="shift" tone="ok"><UiIcon name="clock" :size="13" /> Smena ochiq · {{ hm(shift.opened_at) }}</UiChip>
      <UiChip v-else tone="warn">Smena yopiq</UiChip>
      <UiButton v-if="shift && a.can('pos.shift') && net.online" size="s" variant="secondary" @click="moveOpen = true">Kirim / chiqim</UiButton>
      <UiButton v-if="a.can('pos.shift')" size="s" :variant="shift ? 'secondary' : 'brand'" @click="openShift">{{ shift ? 'Kassani topshirish' : 'Smena ochish' }}</UiButton>
      <UiButton size="s" variant="secondary" @click="openOrders()"><UiIcon name="list" :size="14" /> Bugungi cheklar</UiButton>
    </header>

    <!-- v66: kiosk, Telegram va saytdan kelgan, kassada to'lov kutayotgan buyurtmalar -->
    <div v-if="waiting.length" class="wait" aria-label="To'lov kutayotgan buyurtmalar">
      <b>To'lov kutmoqda</b>
      <button v-for="o in waiting" :key="o.id" type="button" class="wo" @click="openPay(o)">
        <span class="src">{{ SRC[o.source] ?? o.source }}</span><b>#{{ o.number }}</b><span>{{ money(o.total) }}</span><small>{{ hm(o.created_at) }}</small>
      </button>
    </div>

    <div class="work">
      <section class="menu">
        <div class="cats">
          <button :class="{ on: activeCat === null && !q }" @click="activeCat = null; q = ''">Hammasi</button>
          <button v-for="c in menu.categories" :key="c.id" :class="{ on: activeCat === c.id && !q }" @click="activeCat = c.id; q = ''">{{ t(c.name, ui.lang) }}</button>
          <UiInput v-model="q" placeholder="Qidirish…" class="srch" />
        </div>
        <div class="grid">
          <button v-for="p in products" :key="p.id" class="prod" :class="{ stop: p.in_stop_list }" @click="add(p)">
            <img v-if="p.image" :src="p.image" alt="" loading="lazy" referrerpolicy="no-referrer" @error="p.image = null" />
            <span v-else class="ph">{{ t(p.name, ui.lang).slice(0, 1) }}</span>
            <b>{{ t(p.name, ui.lang) }}</b>
            <span class="pr">{{ money(p.price) }}</span>
            <span v-if="p.in_stop_list" class="stopl">Yo'q</span>
          </button>
          <UiEmpty v-if="!products.length" title="Taom topilmadi" />
        </div>
      </section>

      <aside class="cart">
        <div class="types">
          <button v-for="ty in types" :key="ty.code" :class="{ on: orderType === ty.code }" @click="orderType = ty.code">{{ ty.label }}</button>
        </div>
        <div v-if="aggs.length" class="srcs" role="group" aria-label="Buyurtma manbasi">
          <span>Manba</span>
          <button type="button" :class="{ on: orderSource === 'pos' }" @click="orderSource = 'pos'">Kassa</button>
          <button v-for="g in aggs" :key="g.code" type="button" :class="{ on: orderSource === g.code }" :title="`Komissiya ${g.fee}%`" @click="orderSource = g.code; orderType = 'delivery'">{{ g.name }}</button>
        </div>
        <div v-if="orderType === 'dine_in'" class="row2"><UiInput v-model="tableNo" placeholder="Stol №" /><UiInput v-model="phone" placeholder="Mijoz tel (bonus)" /></div>
        <UiInput v-else v-model="phone" placeholder="Mijoz telefoni (bonus uchun, ixtiyoriy)" />
        <div v-if="quote?.customer" class="cust">
          <b>{{ quote.customer.name || quote.customer.phone }}<span v-if="quote.customer.birthday_soon"> <UiIcon name="gift" :size="16" /></span></b>
          <UiChip :tone="quote.customer.level.code === 'gold' ? 'warn' : quote.customer.level.code === 'silver' ? 'info' : 'neutral'">{{ quote.customer.level.name }}</UiChip>
          <span class="bal">bonus <b>{{ money(quote.customer.balance) }}</b></span>
        </div>
        <div v-else-if="quote?.is_new" class="cust new">Yangi mijoz — karta ochiladi va sovg'a bonus beriladi</div>
        <div class="items">
          <div v-for="i in cart" :key="i.product.id" class="it">
            <div class="n"><b>{{ t(i.product.name, ui.lang) }}</b><small>{{ money(i.product.price) }}</small></div>
            <div class="qty"><button @click="dec(i)">−</button><b>{{ i.qty }}</b><button @click="i.qty++">+</button></div>
            <b class="lt">{{ money(i.product.price * i.qty) }}</b>
          </div>
          <p v-if="!cart.length" class="empty">Taomni bosing — savatga tushadi</p>
        </div>
        <div class="tot">
          <div class="disc"><span>Chegirma</span><input v-model="discount" type="number" min="0" step="1000" /><span>so'm</span></div>
          <div v-if="Number(discount) > 0" class="disc"><span>Sababi</span><input v-model="discountReason" class="why" placeholder="doimiy mijoz, taom kech chiqdi…" aria-label="Chegirma sababi" /></div>
          <template v-if="crmOn">
            <div class="disc"><span>Promokod</span><input v-model="promoCode" class="code" placeholder="—" /></div>
            <div v-if="quote?.promo" class="crmline ok"><span>{{ quote.promo.name }}</span><b>−{{ money(quote.promo.discount) }}</b></div>
            <div v-else-if="quote?.promo_error" class="crmline bad">{{ quote.promo_error }}</div>
            <label v-if="quote?.customer && quote.customer.balance > 0" class="crmline usebonus"><input v-model="useBonus" type="checkbox" /><span>Bonus bilan to'lash</span><b v-if="useBonus">−{{ money(quote.bonus) }}</b><small v-else>{{ money(quote.max_bonus) }} gacha</small></label>
            <div v-if="quote?.will_earn" class="crmline earn">Mijozga qaytadi: +{{ money(quote.will_earn) }} bonus</div>
          </template>
          <div class="line"><span>{{ count }} ta</span><b>{{ money(total) }}</b></div>
          <UiButton variant="brand" size="l" block :disabled="!cart.length" @click="payDrawer = true"><UiIcon name="check" :size="18" /> To'lash · {{ money(total) }}</UiButton>
          <div class="row2 mini"><UiButton variant="ghost" size="s" block :disabled="!cart.length" @click="cart = []">Tozalash</UiButton><UiButton v-if="lastPaid" variant="ghost" size="s" block @click="printReceipt(lastPaid)">Chek {{ lastPaid.offline ? lastPaid.number : '#' + lastPaid.number }}</UiButton></div>
        </div>
      </aside>
    </div>

    <UiDrawer :open="payDrawer" :title="payTarget ? `Buyurtma #${payTarget.number} · ${SRC[payTarget.source] ?? ''}` : 'To\'lov usuli'" width="460px" @close="closePay">
      <div class="pay-total"><span>To'lanadi</span><b>{{ money(payTotal) }}</b></div>
      <div v-if="payTarget" class="ptl"><span v-for="i in payTarget.items" :key="i.id">{{ i.name }} × {{ i.qty }}</span></div>
      <div class="pay-grid">
        <button v-for="m in methods" :key="m.code" class="pay" :disabled="paying || m.off" :title="m.off ? 'Internet kerak' : ''" @click="pay(m.code)">
          <UiIcon :name="METHOD_ICON[m.code] ?? 'receipt'" :size="22" /><b>{{ m.label }}</b><small v-if="m.off">internet kerak</small>
        </button>
      </div>
      <p v-if="!net.online" class="hint off">Internet yo'q: chek shu kompyuterda saqlanadi va internet qaytishi bilan serverga o'zi yuboriladi. Bonus va promokod internet qaytgach ishlaydi.</p>
      <p v-else-if="isAgg && !payTarget" class="hint">{{ aggs.find(g => g.code === orderSource)?.name }} buyurtmasi: to'lovni agregator qiladi, komissiya ({{ aggs.find(g => g.code === orderSource)?.fee }}%) foyda-zarar hisobotida chiqim bo'lib ko'rinadi.</p>
      <p v-else class="hint">Click / Payme — mijozga to'lov havolasi/QR ochiladi (Sozlamalar → To'lovlar'da merchant kalitlari kerak). Naqd/karta — darhol yopiladi.</p>
      <template v-if="payTarget" #footer><UiButton variant="ghost" @click="cancelOrder(payTarget).then(closePay)">Buyurtmani bekor qilish</UiButton></template>
    </UiDrawer>

    <UiDrawer :open="ordersDrawer" title="Bugungi cheklar" width="560px" @close="ordersDrawer = false">
      <div v-for="f in net.failed" :key="f.client_id" class="ord bad">
        <div class="oh"><b>{{ f.local_no }}</b><span class="mut">{{ hm(f.created_at) }} · {{ f.cashier }}</span><UiChip tone="danger">yuborilmadi</UiChip><b class="ot">{{ money(f.total) }}</b></div>
        <small>{{ f.error }} — rahbarga ayting. {{ f.items.map((i: any) => `${i.name} ×${i.qty}`).join(', ') }}</small>
      </div>
      <div v-if="net.failed.length" class="oa"><UiButton size="s" variant="ghost" @click="dropFailed()">Tushunarli, ro'yxatdan olib tashlash</UiButton></div>
      <div v-for="q in net.queue" :key="q.client_id" class="ord queued">
        <div class="oh"><b>{{ q.local_no }}</b><span class="mut">{{ hm(q.created_at) }} · {{ q.cashier }}</span><UiChip tone="info">navbatda</UiChip><b class="ot">{{ money(q.total) }}</b></div>
        <small>{{ q.items.map((i: any) => `${i.name} ×${i.qty}`).join(', ') }}</small>
      </div>
      <p v-if="!net.online" class="hint off">Internet yo'q — serverdagi cheklar ro'yxati internet qaytganda ko'rinadi.</p>
      <div v-for="o in orders" :key="o.id" class="ord" :class="o.status">
        <div class="oh"><b>#{{ o.number }}</b><span class="mut">{{ hm(o.created_at) }} · {{ o.cashier }}</span>
          <UiChip :tone="o.status === 'paid' ? 'ok' : o.status === 'open' ? 'warn' : 'danger'">{{ ({ paid: PM[o.payment_method] ?? o.payment_method, open: 'ochiq', cancelled: 'bekor' } as Record<string, string>)[o.status] }}</UiChip><small v-if="SRC[o.source]" class="mut">{{ SRC[o.source] }}</small><b class="ot">{{ money(o.total) }}</b></div>
        <small>{{ o.items.map((i: any) => `${i.name} ×${i.qty}`).join(', ') }}</small>
        <div class="oa"><UiButton v-if="o.status === 'open'" size="s" variant="brand" @click="ordersDrawer = false; openPay(o)">To'lash</UiButton><UiButton size="s" variant="ghost" @click="printReceipt(o)">Chek</UiButton><UiButton v-if="o.status !== 'cancelled'" size="s" variant="ghost" @click="cancelOrder(o)">Bekor</UiButton></div>
      </div>
      <UiEmpty v-if="!orders.length" title="Bugun chek yo'q" />
    </UiDrawer>

    <ShiftPanel :open="shiftDrawer" :shift="shift" :branch-id="ui.branch" @close="shiftDrawer = false" @changed="onShiftChanged" />
    <UiDrawer :open="moveOpen" title="Kassaga kirim / chiqim" width="440px" @close="moveOpen = false">
      <div class="mvk"><button type="button" :class="{ on: move.kind === 'out' }" @click="move.kind = 'out'">↑ Chiqim (pul olindi)</button><button type="button" :class="{ on: move.kind === 'in' }" @click="move.kind = 'in'">↓ Kirim (pul qo'yildi)</button></div>
      <UiInput v-model="move.amount" type="number" label="Summa" suffix="so'm" />
      <UiInput v-model="move.reason" label="Sababi" placeholder="Masalan: non uchun" />
      <div class="mvr"><button v-for="r in MOVE_REASONS[move.kind]" :key="r" type="button" @click="move.reason = r">{{ r }}</button></div>
      <p class="mut">Kassa topshirilganda kutilgan naqd shunga qarab hisoblanadi.</p>
      <template #footer><span style="flex:1"></span><UiButton variant="brand" @click="saveMove">Saqlash</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.pos { display: flex; flex-direction: column; gap: 12px; min-height: calc(var(--vh100) - var(--topbar-h) - 2 * var(--gutter)); }
.bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.sum { display: flex; gap: 14px; } .sum span { display: flex; flex-direction: column; } .sum b { font-family: var(--font-display); font-size: var(--fs-l); } .sum small { color: var(--muted); font-size: var(--fs-xs); }
.sp { flex: 1; }
.work { display: grid; grid-template-columns: 1fr 360px; gap: 12px; flex: 1; min-height: 0; }
.menu { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.cats { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.cats button { min-height: var(--touch); padding: 0 14px; border-radius: 999px; border: 1px solid var(--line); background: var(--surface); font-weight: 700; cursor: pointer; }
.cats button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
.srch { min-width: 160px; margin-left: auto; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.prod { position: relative; display: flex; flex-direction: column; gap: 4px; padding: 10px; border-radius: var(--radius-l); border: 1px solid var(--line); background: var(--surface); cursor: pointer; text-align: left; min-height: 120px; }
.prod:active { transform: scale(.98); } .prod.stop { opacity: .5; }
.prod img, .prod .ph { width: 100%; aspect-ratio: 4/3; object-fit: cover; border-radius: var(--radius); background: var(--surface-3); display: grid; place-items: center; font-family: var(--font-display); font-size: 28px; font-weight: 800; color: var(--muted); }
.prod b { font-size: var(--fs-s); line-height: 1.25; } .pr { color: var(--accent); font-weight: 800; }
.stopl { position: absolute; top: 8px; right: 8px; background: var(--danger); color: #fff; border-radius: 999px; padding: 2px 8px; font-size: 10px; font-weight: 800; }
.cart { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); padding: 12px; display: flex; flex-direction: column; gap: 10px; position: sticky; top: calc(var(--topbar-h) + var(--gutter)); max-height: calc(var(--vh100) - var(--topbar-h) - 2 * var(--gutter)); }
.types { display: flex; gap: 4px; background: var(--surface-2); border-radius: var(--radius); padding: 3px; }
.types button { flex: 1; min-height: 44px; padding: 4px 6px; border: 0; border-radius: var(--radius-s); background: transparent; font-weight: 700; font-size: var(--fs-s); line-height: 1.15; color: var(--ink-2); cursor: pointer; }
.types button.on { background: var(--surface); box-shadow: var(--shadow); }
.row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.items { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; min-height: 120px; }
.it { display: grid; grid-template-columns: 1fr auto auto; gap: 8px; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--line-2); }
.it .n { display: flex; flex-direction: column; min-width: 0; } .it .n b { font-size: var(--fs-s); } .it small { color: var(--muted); }
.qty { display: flex; align-items: center; gap: 4px; } .qty button { width: 32px; height: 32px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); font-size: 18px; cursor: pointer; }
.qty b { min-width: 20px; text-align: center; } .lt { font-size: var(--fs-s); min-width: 74px; text-align: right; }
.empty { color: var(--muted); text-align: center; margin: auto; font-size: var(--fs-s); }
.tot { display: flex; flex-direction: column; gap: 8px; border-top: 1px solid var(--line); padding-top: 10px; }
.disc { display: flex; align-items: center; gap: 6px; font-size: var(--fs-xs); color: var(--muted); } .disc input { flex: 1; border: 1px solid var(--line); border-radius: var(--radius-s); padding: 6px 8px; }
.line { display: flex; justify-content: space-between; align-items: baseline; } .line b { font-family: var(--font-display); font-size: var(--fs-2xl); }
.mini { margin-top: 2px; }
.cust { display: flex; align-items: center; gap: 8px; padding: 8px 12px; background: var(--accent-tint); border-radius: var(--radius); font-size: var(--fs-s); flex-wrap: wrap; }
.cust.new { color: var(--accent); font-weight: 700; } .cust .bal { margin-left: auto; } .cust .bal b { color: var(--accent); }
.crmline { display: flex; align-items: center; gap: 8px; font-size: var(--fs-s); padding: 2px 0; } .crmline b { margin-left: auto; }
.crmline.ok { color: var(--ok); font-weight: 700; } .crmline.bad { color: var(--danger); font-size: var(--fs-xs); }
.crmline.earn { color: var(--muted); font-size: var(--fs-xs); } .usebonus { cursor: pointer; font-weight: 700; } .usebonus small { margin-left: auto; color: var(--muted); }
.usebonus input { width: 18px; height: 18px; accent-color: var(--accent); }
.code { text-transform: uppercase; }
.pay-total { display: flex; flex-direction: column; align-items: center; padding: 14px; background: var(--surface-2); border-radius: var(--radius-l); margin-bottom: 12px; }
.pay-total span { color: var(--muted); font-size: var(--fs-s); } .pay-total b { font-family: var(--font-display); font-size: var(--fs-3xl); }
.pay-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.pay { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 18px 10px; border-radius: var(--radius-l); border: 1px solid var(--line); background: var(--surface); cursor: pointer; font-size: var(--fs-b); }
.pay:hover { border-color: var(--accent); background: var(--accent-tint); }
.hint, .mut { color: var(--muted); font-size: var(--fs-xs); }
.ord { border: 1px solid var(--line); border-radius: var(--radius); padding: 10px; display: flex; flex-direction: column; gap: 4px; } .ord.cancelled { opacity: .55; }
.oh { display: flex; align-items: center; gap: 8px; } .ot { margin-left: auto; } .oa { display: flex; gap: 4px; }
@media (max-width: 900px) { .work { grid-template-columns: 1fr; } .cart { position: static; max-height: none; } .grid { grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); } }
.offc { display: inline-flex; align-items: center; gap: 8px; min-height: 34px; padding: 0 12px; border-radius: 99px; font-size: var(--fs-s); font-weight: 800; color: var(--danger); background: color-mix(in srgb, var(--danger) 10%, var(--surface)); border: 1px solid color-mix(in srgb, var(--danger) 40%, var(--line)); }
.offc i { width: 8px; height: 8px; border-radius: 50%; background: currentColor; animation: blink 1.6s ease-in-out infinite; }
.offc b { color: #fff; background: var(--danger); border-radius: 99px; padding: 1px 8px; font-size: var(--fs-xs); }
.offc.q { color: var(--accent); background: var(--accent-tint); border-color: color-mix(in srgb, var(--accent) 40%, var(--line)); }
@keyframes blink { 50% { opacity: .3 } }
.wait { display: flex; align-items: center; gap: 8px; overflow-x: auto; padding: 8px 10px; border-radius: var(--radius-l); background: color-mix(in srgb, var(--accent-2, var(--accent)) 10%, var(--surface)); border: 1px solid color-mix(in srgb, var(--accent) 30%, var(--line)); scrollbar-width: thin; }
.wait > b { font-size: var(--fs-s); white-space: nowrap; padding: 0 4px; }
.wo { display: inline-flex; align-items: center; gap: 8px; flex-shrink: 0; min-height: 44px; padding: 0 12px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface); font: inherit; font-size: var(--fs-s); cursor: pointer; color: var(--ink); }
.wo:hover { border-color: var(--accent); } .wo small { color: var(--muted); } .wo .src { font-size: var(--fs-xs); font-weight: 800; color: var(--accent); text-transform: uppercase; letter-spacing: .03em; }
.srcs { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.srcs span { margin-right: 2px; }
.srcs button { min-height: 32px; padding: 0 10px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface); font: inherit; font-weight: 700; color: var(--ink-2); cursor: pointer; }
.srcs button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
.ptl { display: flex; flex-wrap: wrap; gap: 6px; margin: -4px 0 12px; } .ptl span { font-size: var(--fs-s); padding: 3px 9px; border-radius: 99px; background: var(--surface-2); }
.pay:disabled { opacity: .45; cursor: not-allowed; } .pay small { font-size: var(--fs-xs); color: var(--muted); }
.hint.off { color: var(--danger); font-weight: 700; }
.ord.queued { border-style: dashed; } .ord.bad { border-color: color-mix(in srgb, var(--danger) 50%, var(--line)); background: color-mix(in srgb, var(--danger) 6%, var(--surface)); }
.mvk { display: flex; gap: 6px; } .mvk button { flex: 1; min-height: 44px; border: 1px solid var(--line); background: var(--surface-2); border-radius: 12px; font: inherit; font-weight: 800; cursor: pointer; color: var(--ink-2); }
.mvk button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
.mvr { display: flex; gap: 6px; flex-wrap: wrap; } .mvr button { border: 1px dashed var(--line); background: transparent; border-radius: 999px; padding: 5px 11px; font: inherit; font-size: var(--fs-xs); font-weight: 700; cursor: pointer; color: var(--ink-2); }
</style>
