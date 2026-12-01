<script setup lang="ts">
/**
 * QR yorliqlar — A4 varaqqa 3×8 (70×37 mm, tayyor stiker qog'oz). Har yorliqda QR (aktiv kartasiga havola), inventar raqami, nomi, filial.
 * Soni ko'p aktiv (stul, piyola) uchun bitta yorliq — u qayerda saqlanishiga yopishtiriladi; xohlasa nusxalar sonini oshiradi.
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@restopos/api'
import { useAuth } from '@/stores/auth'

const route = useRoute(), auth = useAuth()
const L = ref<any[] | null>(null)
const copies = ref(1)
const err = ref('')
onMounted(async () => {
  const q: Record<string, string> = {}
  for (const k of ['ids', 'branch_id', 'category_id']) if (route.query[k]) q[k] = String(route.query[k])
  try { L.value = await api.get('/assets/labels', q); document.title = 'QR yorliqlar' } catch (e: any) { err.value = e.detail ?? 'Xato' }
})
const list = computed(() => (L.value ?? []).flatMap(a => Array.from({ length: Math.max(1, Math.min(20, copies.value)) }, (_, i) => ({ ...a, key: `${a.id}-${i}` }))))
const org = computed(() => auth.me?.tenant.name ?? '')
const doPrint = () => window.print()
</script>

<template>
  <div class="pl">
    <div class="bar no-print">
      <b>{{ L?.length ?? 0 }} ta aktiv · {{ list.length }} ta yorliq</b>
      <label>Har biridan <input v-model.number="copies" type="number" min="1" max="20" /> nusxa</label>
      <button type="button" @click="doPrint">🖨 Chop etish</button>
      <small>A4 stiker qog'oz (3×8, 70×37 mm). Chop etishda «Masshtab: 100%» ni tanlang.</small>
    </div>
    <p v-if="err" class="er">{{ err }}</p>
    <div v-else class="sheet">
      <div v-for="a in list" :key="a.key" class="lb">
        <span class="qr" v-html="a.svg"></span>
        <span class="tx"><small>{{ org }}</small><b class="inv">{{ a.inv_no }}</b><span class="nm">{{ a.name }}</span><small>{{ a.branch }}<template v-if="a.qty > 1"> · {{ a.qty }} dona</template></small></span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.pl { background: #E5E7EB; min-height: 100vh; padding: 16px; color: #0B1220; font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; }
.bar { display: flex; gap: 12px; align-items: center; justify-content: center; flex-wrap: wrap; margin-bottom: 12px; font-size: 14px; }
.bar input { width: 4em; min-height: 34px; border: 1px solid #CBD5E1; border-radius: 8px; padding: 0 8px; font: inherit; margin: 0 4px; }
.bar button { min-height: 40px; padding: 0 18px; border-radius: 10px; border: 0; background: #0B1220; color: #fff; font: inherit; font-weight: 700; cursor: pointer; }
.bar small { color: #475569; flex-basis: 100%; text-align: center; } .er { text-align: center; color: #B91C1C; }
.sheet { width: 210mm; margin: 0 auto; background: #fff; padding: 13mm 0 0; display: grid; grid-template-columns: repeat(3, 70mm); grid-auto-rows: 37mm; box-shadow: 0 4px 24px rgba(0, 0, 0, .12); box-sizing: border-box; }
.lb { display: flex; align-items: center; gap: 2.5mm; padding: 2.5mm 3mm; box-sizing: border-box; overflow: hidden; outline: 1px dashed #E2E8F0; }
.qr { width: 27mm; height: 27mm; flex-shrink: 0; } .qr :deep(svg) { width: 100%; height: 100%; display: block; }
.tx { display: flex; flex-direction: column; gap: .6mm; min-width: 0; } .tx small { font-size: 6.5pt; color: #475569; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.inv { font-family: ui-monospace, Menlo, monospace; font-size: 11pt; letter-spacing: .02em; }
.nm { font-size: 8pt; font-weight: 700; line-height: 1.2; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
@media print {
  .pl { background: #fff; padding: 0; } .no-print { display: none !important; }
  .sheet { box-shadow: none; } .lb { outline: 0; break-inside: avoid; }
  @page { size: A4; margin: 0; }
}
@media (max-width: 820px) { .sheet { width: 100%; grid-template-columns: repeat(auto-fill, minmax(62mm, 1fr)); padding: 8px; } }
</style>
