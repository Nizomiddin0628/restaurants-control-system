<script setup lang="ts">
/**
 * Kuryer sahifasi — telefon uchun: holatim (navbatda nechanchiman), qo'limdagi buyurtmalar (manzil, qo'ng'iroq, xarita, summa),
 * «Yetkazdim» tugmasi va bugungi natijam. Har 20 soniyada o'zi yangilanadi.
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiEmpty, UiIcon, money, toast } from '@restopos/ui'
import { hm } from '@/utils/dt'

const M = ref<any>(null), err = ref(''), busy = ref(false)
const c = computed(() => M.value?.courier)
const HEAD: Record<string, string> = { off: 'Ishda emassiz', queue: 'Navbatdasiz', way: "Yo'ldasiz", back: 'Qaytyapsiz', break: 'Tanaffusdasiz' }
const map = (a: string) => `https://yandex.uz/maps/?text=${encodeURIComponent(a)}`
async function load() { try { M.value = await api.get('/delivery/my'); err.value = '' } catch (e: any) { err.value = e.detail ?? 'Yuklab bo\'lmadi' } }
let timer: any = null
onMounted(() => { load(); timer = setInterval(() => { if (document.visibilityState === 'visible') load() }, 20000) })
onBeforeUnmount(() => clearInterval(timer))
async function state(s: string) { busy.value = true; try { M.value = await api.post('/delivery/my/state', { state: s }) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false } }
async function done(o: any) {
  if (!confirm(`№${o.number} yetkazildimi?`)) return
  busy.value = true
  try { M.value = await api.post(`/delivery/my/orders/${o.id}/done`); toast('Yetkazildi ✓') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
</script>

<template>
  <div class="cv">
    <UiEmpty v-if="err" title="Kuryer sahifasi" :text="err" />
    <UiEmpty v-else-if="M && !c" title="Bu sahifa kuryerlar uchun"
      text="Kuryer shu yerda qo'lidagi buyurtmalarni ko'radi va «Yetkazdim» ni bosadi. Siz kuryerlar ro'yxatida yo'qsiz — rahbar «Yetkazib berish → Kuryerlar»da telefon raqamingiz bilan qo'shadi." />
    <template v-else-if="M">
      <section class="me" :class="c.state">
        <small>{{ c.name }} · {{ c.branch }}</small>
        <b>{{ HEAD[c.state] }}</b>
        <span v-if="c.state === 'queue'">{{ M.queue_pos }}-o'rin · {{ c.since_min }} daqiqadan beri</span>
        <span v-else-if="c.state === 'way'">{{ M.orders.length }} ta buyurtma qo'lingizda</span>
        <span v-else-if="c.state === 'back'">Yetib kelsangiz, o'zi navbatga qo'shilasiz</span>
        <span v-else-if="c.state === 'off'">Ishni boshlash uchun navbatga turing</span>
        <div v-if="!M.orders.length" class="bt">
          <UiButton v-if="c.state !== 'queue'" variant="secondary" :disabled="busy" @click="state('queue')">Navbatga turish</UiButton>
          <UiButton v-if="c.state === 'queue'" variant="secondary" :disabled="busy" @click="state('break')">Tanaffus</UiButton>
          <UiButton v-if="c.state !== 'off'" variant="ghost" :disabled="busy" @click="state('off')">Ishni tugatish</UiButton>
        </div>
      </section>

      <section v-for="o in M.orders" :key="o.id" class="oc" :class="{ late: o.left_min < 0 }">
        <div class="on"><b>№{{ o.number }}</b><UiChip :tone="o.left_min < 0 ? 'danger' : o.left_min <= 10 ? 'warn' : 'ok'">{{ hm(o.promised_at) }} gacha · {{ o.left_min >= 0 ? `${o.left_min} daq qoldi` : `${-o.left_min} daq kechikdi` }}</UiChip></div>
        <p class="ad">{{ o.address }}<small v-if="o.landmark">{{ o.landmark }}</small></p>
        <div class="ln">
          <a :href="map(o.address)" target="_blank" rel="noopener"><UiIcon name="globe" :size="16" /> Xaritada</a>
          <a v-if="o.phone" :href="`tel:${o.phone}`"><UiIcon name="headset" :size="16" /> {{ o.name || 'Mijoz' }}</a>
        </div>
        <ul><li v-for="(i, n) in o.items" :key="n"><span>{{ i.name }}</span><b>× {{ i.qty }}</b></li></ul>
        <p v-if="o.note" class="nt">{{ o.note }}</p>
        <div class="py" :class="{ paid: o.paid }"><span>{{ o.paid ? 'To\'langan' : `Mijozdan olasiz · ${o.pay_label}` }}</span><b>{{ money(o.total) }} so'm</b>
          <small v-if="!o.paid && o.change_from">{{ money(o.change_from) }} dan qaytim: {{ money(o.change_from - o.total) }} so'm</small></div>
        <UiButton variant="brand" class="big" :disabled="busy" @click="done(o)"><UiIcon name="check" :size="18" /> Yetkazdim</UiButton>
      </section>

      <section class="td">
        <h2>Bugun <small>{{ M.done_count }} ta yetkazildi<template v-if="M.avg_min != null"> · o'rtacha {{ M.avg_min }} daqiqa</template></small></h2>
        <p v-if="!M.done.length" class="mt">Hali yetkazilgan buyurtma yo'q.</p>
        <div v-for="o in M.done" :key="o.id" class="dr"><b>№{{ o.number }}</b><span class="da">{{ o.address }}</span><UiChip :tone="o.minutes <= 30 ? 'ok' : o.minutes <= 40 ? 'neutral' : 'danger'">{{ o.minutes }} daq</UiChip></div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.cv { display: flex; flex-direction: column; gap: 12px; font-size: var(--fs-b); max-width: 36em; margin: 0 auto; width: 100%; }
.me { display: flex; flex-direction: column; gap: 4px; padding: 18px; border-radius: var(--radius-l); background: var(--grad); color: #fff; }
.me.off, .me.break { background: var(--surface); color: var(--ink); border: 1px solid var(--line); }
.me small { font-size: var(--fs-s); opacity: .85; font-weight: 700; } .me > b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; } .me > span { font-size: var(--fs-s); opacity: .9; }
.bt { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; } .bt > :deep(*) { flex: 1 1 auto; min-height: 3em; }
.oc { display: flex; flex-direction: column; gap: 10px; padding: 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); border-left: 4px solid var(--info); box-shadow: var(--shadow-s); }
.oc.late { border-left-color: var(--danger); }
.on { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; } .on b { font: 700 var(--fs-2xl)/1 var(--font-display); }
.ad { margin: 0; font-size: var(--fs-l); font-weight: 800; line-height: 1.3; overflow-wrap: anywhere; } .ad small { display: block; font-size: var(--fs-s); color: var(--muted); font-weight: 600; margin-top: 2px; }
.ln { display: grid; grid-template-columns: repeat(auto-fit, minmax(8em, 1fr)); gap: 8px; }
.ln a { display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 3em; border-radius: 12px; background: var(--accent-tint); color: var(--accent); font-weight: 800; text-decoration: none; }
.oc ul { list-style: none; margin: 0; padding: 0; } .oc li { display: flex; justify-content: space-between; gap: 10px; padding: 6px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); } .oc li:first-child { border-top: 0; }
.nt { margin: 0; padding: 8px 12px; border-radius: 10px; background: var(--surface-2); font-size: var(--fs-s); }
.py { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 10px; align-items: baseline; padding: 10px 12px; border-radius: 12px; background: var(--accent-tint); color: var(--accent); font-weight: 700; }
.py.paid { background: var(--ok-tint); color: var(--ok); } .py b { font: 700 var(--fs-xl)/1 var(--font-display); } .py small { grid-column: 1 / -1; font-size: var(--fs-s); }
.big { min-height: 3.6em; font-size: var(--fs-l); }
.td { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); padding: 4px 16px 12px; }
.td h2 { margin: 0; padding: 10px 0 6px; font-size: var(--fs-l); font-weight: 800; display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; } .td h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; }
.dr { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-top: 1px solid var(--line-2); font-size: var(--fs-s); } .dr b { min-width: 4em; } .da { flex: 1; min-width: 0; overflow-wrap: anywhere; color: var(--ink-2); }
.mt { color: var(--muted); margin: 0; font-size: var(--fs-s); }
</style>
