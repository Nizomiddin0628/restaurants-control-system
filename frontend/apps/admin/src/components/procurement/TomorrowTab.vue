<script setup lang="ts">
/**
 * Ertangi xarid ro'yxati (v70).
 * Taomlar odatdagi miqdori (osh — 120 porsiya…) → tex-karta bo'yicha kerakli mahsulot → qoldiq ayiriladi → olish kerak.
 * Miqdorni o'zgartirib qayta hisoblash mumkin; menejer uni odatdagi me'yor qilib saqlaydi. Ro'yxat bir tugma bilan bozorlikka aylanadi.
 */
import { computed, onMounted, ref } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiCard, UiEmpty, money, toast } from '@restopos/ui'

const emit = defineEmits<{ (e: 'trip', plan: any[]): void; (e: 'count'): void }>()
const P = ref<any>(null)
const day = ref('')
const por = ref<Record<number, string>>({})
const busy = ref(false)
const showAll = ref(false)
const dq = ref('')

function fill(r: any) {
  P.value = r
  day.value = r.date
  por.value = Object.fromEntries(r.dishes.map((x: any) => [x.product_id, String(x.portions)]))
}
async function load() { fill(await api.get('/procurement/tomorrow', day.value ? { day: day.value } : {})) }
onMounted(load)

const num = (s: string) => Number(String(s ?? '').replace(',', '.')) || 0
const dirty = computed(() => !!P.value && P.value.dishes.some((x: any) => num(por.value[x.product_id]) !== x.portions))
const dishes = computed(() => {
  const s = dq.value.trim().toLowerCase()
  const list = (P.value?.dishes ?? []).filter((x: any) => !s || x.name.toLowerCase().includes(s))
  return showAll.value || s ? list : list.filter((x: any) => x.portions > 0 || x.usual > 0 || x.norm !== null)
})
const hidden = computed(() => (P.value?.dishes.length ?? 0) - dishes.value.length)
const buyLines = computed(() => (P.value?.lines ?? []).filter((l: any) => l.buy > 0))
const okLines = computed(() => (P.value?.lines ?? []).filter((l: any) => l.buy <= 0))
const fmt = (n: number) => String(Math.round(n * 100) / 100).replace('.', ',')
const d = (s?: string | null) => (s ? s.slice(0, 10).split('-').reverse().join('.') : '')

async function recalc(save = false) {
  busy.value = true
  try {
    const dishesIn = P.value.dishes.map((x: any) => ({ product_id: x.product_id, portions: num(por.value[x.product_id]) }))
    fill(await api.post('/procurement/tomorrow', { day: day.value, dishes: dishesIn, save }))
    if (save) toast("Odatdagi miqdorlar saqlandi — keyingi safar shundan boshlanadi")
  } catch (e: any) {
    toast(e.detail ?? 'Hisoblanmadi', 'danger')
  } finally {
    busy.value = false
  }
}
async function changeDay(v: string) { day.value = v; por.value = {}; await load() }

function copyText() {
  const lines = [`Bozorlik ro'yxati — ${d(P.value.date)}`, ...buyLines.value.map((l: any) => `• ${l.name} — ${fmt(l.buy)} ${l.unit}`)]
  lines.push(`Taxminan: ${money(P.value.total_cost)} so'm`)
  navigator.clipboard?.writeText(lines.join('\n')).then(() => toast("Ro'yxat nusxalandi — Telegramga qo'yishingiz mumkin"), () => toast("Nusxalab bo'lmadi", 'danger'))
}
</script>

<template>
  <div v-if="P" class="tm">
    <div class="hd">
      <label class="dt">Qaysi kun uchun <input type="date" :value="day" @change="changeDay(($event.target as HTMLInputElement).value)" /></label>
      <p class="mut">Zaxira +{{ P.safety_percent }}% · taomlar miqdori odatdagi me'yordan yoki oxirgi 4 haftadagi savdodan</p>
    </div>

    <section v-if="!P.counted_today" class="warn">
      <span><b>Bugun qoldiq yozilmagan.</b> Ro'yxat tizimdagi qoldiq bilan hisoblandi{{ P.last_count ? ` (oxirgi hisob ${d(P.last_count.date)})` : '' }}. Aniqroq bo'lishi uchun avval ortib qolganini yozing.</span>
      <UiButton size="s" variant="secondary" @click="emit('count')">Qoldiqni yozish</UiButton>
    </section>

    <div class="two">
      <UiCard title="Taomlar" :subtitle="`Ertaga nechta porsiya tayyorlanadi · ${P.planned_dishes} ta taom`" :padded="false">
        <div class="dsr"><input v-model="dq" type="search" placeholder="Taom qidirish" /></div>
        <div class="dh"><span>Taom</span><span>Odatda</span><span>Ertaga</span></div>
        <div v-for="x in dishes" :key="x.product_id" class="dr" :class="{ off: !num(por[x.product_id]) }">
          <span class="nm"><b>{{ x.name }}</b><small>{{ x.norm !== null ? 'me\'yor saqlangan' : 'savdodan' }} · {{ x.ingredients }} ta mahsulot</small></span>
          <span class="us">{{ x.norm !== null ? fmt(x.norm) : x.usual }}</span>
          <span class="in"><input v-model="por[x.product_id]" inputmode="decimal" :aria-label="`${x.name} porsiya`" /><small>porsiya</small></span>
        </div>
        <button v-if="hidden && !dq" type="button" class="more" @click="showAll = !showAll">{{ showAll ? 'Faqat sotiladiganlar' : `Yana ${hidden} ta taom (savdosi yo'q)` }}</button>
        <UiEmpty v-if="!P.dishes.length" title="Tex-kartasi bor taom yo'q" text="Ombor → Tex-kartalar bo'limida taomga mahsulotlarni yozing, shunda ro'yxat hisoblanadi." />
        <div class="act">
          <UiButton variant="secondary" :loading="busy" :disabled="!dirty" @click="recalc(false)">Qayta hisoblash</UiButton>
          <UiButton v-if="P.can_edit" variant="ghost" :loading="busy" @click="recalc(true)">Odatdagi miqdor qilib saqlash</UiButton>
        </div>
      </UiCard>

      <div class="rt">
        <section class="sum">
          <div><small>Olish kerak</small><b>{{ P.to_buy }} ta mahsulot</b></div>
          <div><small>Taxminiy summa</small><b>{{ money(P.total_cost) }} so'm</b></div>
        </section>
        <div class="act">
          <UiButton :disabled="!buyLines.length || dirty" @click="emit('trip', P.plan)">Bozorlik ochish</UiButton>
          <UiButton variant="secondary" :disabled="!buyLines.length" @click="copyText">Matn qilib nusxalash</UiButton>
        </div>
        <p v-if="dirty" class="mut">Taomlar miqdori o'zgardi — avval «Qayta hisoblash»ni bosing.</p>

        <UiCard title="Olish kerak" subtitle="Kerak − qoldiq (zaxira bilan), bozorda olinadigan miqdorga yaxlitlangan" :padded="false">
          <div class="lh"><span>Mahsulot</span><span>Kerak</span><span>Qoldiq</span><span>Olish</span></div>
          <div v-for="l in buyLines" :key="l.ingredient_id" class="lr">
            <span class="nm"><b>{{ l.name }}</b><small>{{ l.dishes.join(', ') }}</small></span>
            <span>{{ fmt(l.need) }}</span>
            <span>{{ fmt(l.have) }}</span>
            <span class="buy"><b>{{ fmt(l.buy) }} {{ l.unit }}</b><small v-if="l.cost">~{{ money(l.cost) }}</small></span>
          </div>
          <UiEmpty v-if="!buyLines.length" title="Hech narsa olish shart emas" text="Qoldiq ertangi taomlar uchun yetadi." />
        </UiCard>

        <UiCard v-if="P.semis.length" title="Tayyorlash kerak" subtitle="Yarim tayyorlar: qoldig'i ayirilgan, qolgani xomashyo sifatida hisoblangan" :padded="false">
          <div v-for="s in P.semis" :key="s.ingredient_id" class="lr s3">
            <span class="nm"><b>{{ s.name }}</b><small>{{ s.dishes.join(', ') }}</small></span>
            <span>bor {{ fmt(s.have) }} {{ s.unit }}</span>
            <span class="buy"><b>{{ fmt(s.make) }} {{ s.unit }}</b></span>
          </div>
        </UiCard>

        <UiCard v-if="okLines.length" title="Yetadi" :subtitle="`${okLines.length} ta mahsulot qoldiqdan chiqadi`" :padded="false">
          <div v-for="l in okLines" :key="l.ingredient_id" class="lr s3">
            <span class="nm"><b>{{ l.name }}</b></span>
            <span>kerak {{ fmt(l.need) }} {{ l.unit }}</span>
            <span>bor {{ fmt(l.have) }} {{ l.unit }}</span>
          </div>
        </UiCard>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tm { display: flex; flex-direction: column; gap: 12px; }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; justify-content: space-between; }
.dt { display: flex; align-items: center; gap: 8px; font-size: var(--fs-s); font-weight: 700; }
.dt input, .dsr input { min-height: 40px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); font: inherit; padding: 0 10px; }
.mut { margin: 0; color: var(--muted); font-size: var(--fs-xs); }
.warn { display: flex; align-items: center; gap: 12px; justify-content: space-between; padding: 12px 14px; border-radius: 12px; background: var(--warn-tint); border: 1px solid var(--line); font-size: var(--fs-s); }
.two { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; align-items: start; }
@media (min-width: 1100px) { .two { grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); } }
.rt { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.dsr { padding: 10px 14px 6px; } .dsr input { width: 100%; }
.dh, .dr { display: grid; grid-template-columns: minmax(0, 1fr) 64px 118px; gap: 8px; align-items: center; padding: 8px 14px; }
.dh, .lh { font-size: 11px; font-weight: 700; color: var(--muted); }
.dh span:not(:first-child) { text-align: right; }
.dr { border-top: 1px solid var(--line); } .dr.off { opacity: .6; }
.nm { display: flex; flex-direction: column; min-width: 0; } .nm b { font-size: var(--fs-s); } .nm small { font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.us { text-align: right; color: var(--muted); font-weight: 700; }
.in { display: flex; align-items: center; border: 1px solid var(--line); border-radius: var(--radius); min-height: 40px; padding-right: 8px; background: var(--surface); }
.in:focus-within { border-color: var(--accent); }
.in input { width: 100%; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-weight: 700; text-align: right; padding: 0 6px; }
.in small { font-size: 10.5px; color: var(--muted); }
.more { margin: 4px 14px 0; border: 0; background: none; color: var(--accent); font: inherit; font-size: var(--fs-xs); font-weight: 700; cursor: pointer; padding: 6px 0; }
.act { display: flex; gap: 8px; flex-wrap: wrap; padding: 10px 14px 14px; }
.rt > .act { padding: 0; }
.sum { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.sum div { display: flex; flex-direction: column; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); }
.sum small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .sum b { font-size: 20px; }
.lh, .lr { display: grid; grid-template-columns: minmax(0, 1fr) 64px 64px 104px; gap: 8px; align-items: center; padding: 8px 14px; }
.lh span:not(:first-child), .lr > span:not(.nm) { text-align: right; font-size: var(--fs-s); }
.lr { border-top: 1px solid var(--line); }
.lr.s3 { grid-template-columns: minmax(0, 1fr) auto auto; color: var(--muted); }
.buy { display: flex; flex-direction: column; align-items: flex-end; } .buy small { font-size: 10.5px; color: var(--muted); }
</style>
