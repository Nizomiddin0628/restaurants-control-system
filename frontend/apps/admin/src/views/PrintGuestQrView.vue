<script setup lang="ts">
/**
 * Fikr uchun QR kodlar — A4 varaqqa 2×3 kartochka (105×99 mm): qirqib, stol ustidagi tagliklarga yoki menyu ichiga qo'yiladi.
 * Har kartochkada: restoran nomi, chaqiriq, QR (shu stolning fikr sahifasi), joy nomi.
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@restopos/api'
import { useAuth } from '@/stores/auth'

const route = useRoute(), auth = useAuth()
const L = ref<any[] | null>(null)
const err = ref('')
const lang = ref<'uz' | 'ru'>('uz')
const TXT = { uz: { h: 'Fikringiz biz uchun muhim', s: 'Telefon kamerasini QR kodga tuting — bir daqiqada baho qoldiring' },
  ru: { h: 'Нам важно ваше мнение', s: 'Наведите камеру телефона на QR-код и оставьте оценку за минуту' } }
onMounted(async () => {
  const q: Record<string, string> = {}
  for (const k of ['ids', 'branch_id']) if (route.query[k]) q[k] = String(route.query[k])
  try { L.value = await api.get('/guest/labels', q); document.title = 'Fikr uchun QR kodlar' } catch (e: any) { err.value = e.detail ?? 'Xato' }
})
const org = computed(() => auth.me?.tenant.name ?? '')
const doPrint = () => globalThis.print()
</script>

<template>
  <div class="pq">
    <div class="bar no-print">
      <b>{{ L?.length ?? 0 }} ta QR kod</b>
      <label>Til <select v-model="lang"><option value="uz">O'zbekcha</option><option value="ru">Ruscha</option></select></label>
      <button type="button" @click="doPrint">🖨 Chop etish</button>
      <small>A4 qog'oz, bir varaqda 6 ta. Chop etishda «Masshtab: 100%» ni tanlang, keyin chiziq bo'yicha qirqing.</small>
    </div>
    <p v-if="err" class="er">{{ err }}</p>
    <p v-else-if="L && !L.length" class="er">QR kod yo'q. Avval «Mehmonlar fikri → QR kodlar» bo'limida yarating.</p>
    <div v-else class="sheet">
      <div v-for="p in L ?? []" :key="p.id" class="cd">
        <small class="org">{{ org }}</small>
        <b class="h">{{ TXT[lang].h }}</b>
        <span class="qr" v-html="p.svg"></span>
        <span class="s">{{ TXT[lang].s }}</span>
        <small class="pl">{{ p.branch }} · {{ p.label }}</small>
      </div>
    </div>
  </div>
</template>

<style scoped>
.pq { background: #E5E7EB; min-height: 100vh; padding: 16px; color: #0B1220; font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; }
.bar { display: flex; gap: 12px; align-items: center; justify-content: center; flex-wrap: wrap; margin-bottom: 12px; font-size: 14px; }
.bar select { min-height: 34px; border: 1px solid #CBD5E1; border-radius: 8px; padding: 0 8px; font: inherit; margin-left: 4px; background: #fff; color: #0B1220; }
.bar button { min-height: 40px; padding: 0 18px; border-radius: 10px; border: 0; background: #0B1220; color: #fff; font: inherit; font-weight: 700; cursor: pointer; }
.bar small { color: #475569; flex-basis: 100%; text-align: center; } .er { text-align: center; color: #B91C1C; }
.sheet { width: 210mm; margin: 0 auto; background: #fff; display: grid; grid-template-columns: repeat(2, 105mm); grid-auto-rows: 99mm; box-shadow: 0 4px 24px rgba(0, 0, 0, .12); box-sizing: border-box; }
.cd { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2.5mm; padding: 6mm 8mm; box-sizing: border-box; text-align: center; outline: 1px dashed #CBD5E1; overflow: hidden; break-inside: avoid; }
.org { font-size: 9pt; font-weight: 700; color: #475569; letter-spacing: .04em; text-transform: uppercase; }
.h { font-size: 15pt; line-height: 1.15; letter-spacing: -.01em; }
.qr { width: 44mm; height: 44mm; flex-shrink: 0; } .qr :deep(svg) { width: 100%; height: 100%; display: block; }
.s { font-size: 8.5pt; line-height: 1.3; color: #334155; max-width: 70mm; }
.pl { font-size: 8pt; color: #64748B; font-weight: 700; }
@media print {
  .pq { background: #fff; padding: 0; } .no-print { display: none !important; }
  .sheet { box-shadow: none; }
  @page { size: A4; margin: 0; }
}
@media (max-width: 820px) { .sheet { width: 100%; grid-template-columns: repeat(auto-fill, minmax(min(100%, 80mm), 1fr)); } }
</style>
