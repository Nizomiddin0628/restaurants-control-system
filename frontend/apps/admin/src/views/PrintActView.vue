<script setup lang="ts">
/** Dalolatnomani chop etish (A4) yoki PDF qilib saqlash — brauzerning «Chop etish → PDF sifatida saqlash». Panel ramkasisiz ochiladi. */
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@restopos/api'
import { money } from '@restopos/ui'
import { dmy, dmyHm } from '@/utils/dt'
import { KIND } from '@/components/assets/as'

const route = useRoute()
const C = ref<any>(null)
const err = ref('')
onMounted(async () => {
  try { C.value = await api.get(`/assets/counts/${route.params.id}`); document.title = `Dalolatnoma №${C.value.number}` } catch (e: any) { err.value = e.detail ?? 'Topilmadi' }
})
const t = computed(() => C.value?.totals ?? {})
const roles = computed(() => {
  const k = C.value?.kind
  return {
    from: k === 'takeover' ? 'Topshirdi (eski direktor)' : k === 'handover' ? 'Topshirdi (brend egasi nomidan)' : "Sanashni o'tkazdi",
    to: k === 'inventory' ? "Filial direktori (mas'ul)" : 'Qabul qildi (direktor)',
  }
})
const rows = computed(() => (C.value?.items_list ?? []).map((i: any, n: number) => ({ ...i, n: n + 1, miss: i.extra ? 0 : Math.max(0, i.expected - (i.found ?? 0)), sum: (i.found ?? 0) * i.unit_value })))
const now = new Date()
const doPrint = () => window.print()
const doClose = () => window.close()
</script>

<template>
  <div class="pa">
    <div class="bar no-print"><button type="button" @click="doPrint">🖨 Chop etish / PDF</button><button type="button" class="g" @click="doClose">Yopish</button>
      <span v-if="C && C.status !== 'signed'" class="wn">Dalolatnoma hali imzolanmagan — bu qoralama.</span></div>
    <p v-if="err" class="er">{{ err }}</p>
    <article v-else-if="C" class="sheet">
      <header>
        <div class="org"><b>{{ C.restaurant }}</b><span>{{ C.branch.name }}<template v-if="C.branch_address">, {{ C.branch_address }}</template></span></div>
        <div class="no">№ {{ C.number }}<small>{{ dmy(C.date) }}</small></div>
      </header>
      <h1>DALOLATNOMA</h1>
      <h2>{{ KIND[C.kind]?.label.toLowerCase() }} — asosiy vositalar va inventar</h2>
      <p class="intro">
        Biz, quyida imzo chekuvchilar: <b>{{ C.from_needed ? C.from : '—' }}</b> ({{ roles.from.toLowerCase() }}) va <b>{{ C.to }}</b> ({{ roles.to.toLowerCase() }}),
        {{ dmy(C.date) }} kuni «{{ C.branch.name }}» filialidagi asosiy vositalar va inventarni bitta-bitta sanab chiqdik va quyidagilarni aniqladik.
        Aktivlar {{ C.restaurant }} mulki hisoblanadi; qabul qiluvchi ularning saqlanishi va to'g'ri ishlatilishiga ushbu dalolatnoma asosida mas'ul.
      </p>
      <table>
        <thead><tr><th>№</th><th>Inv. raqam</th><th>Nomi</th><th>Joyi</th><th>Kutilgan</th><th>Topildi</th><th>Kamomad</th><th>Singan</th><th>Balans qiymati (1 dona)</th><th>Summa</th></tr></thead>
        <tbody>
          <tr v-for="r in rows" :key="r.id" :class="{ m: r.miss, b: r.broken, x: r.extra }">
            <td>{{ r.n }}</td><td class="mono">{{ r.inv_no || 'yangi' }}</td><td>{{ r.name }}<small v-if="r.note"> — {{ r.note }}</small></td><td>{{ r.location }}</td>
            <td>{{ r.extra ? '—' : r.expected }}</td><td>{{ r.found ?? '—' }}</td><td>{{ r.miss || '' }}</td><td>{{ r.broken || '' }}</td><td class="r">{{ money(r.unit_value) }}</td><td class="r">{{ money(r.sum) }}</td>
          </tr>
        </tbody>
        <tfoot><tr><td colspan="4">Jami: {{ t.items }} band</td><td>{{ t.expected }}</td><td>{{ t.found }}</td><td>{{ t.missing_qty || '' }}</td><td>{{ t.broken_qty || '' }}</td><td></td>
          <td class="r">{{ money(rows.reduce((s: number, r: any) => s + r.sum, 0)) }}</td></tr></tfoot>
      </table>
      <section class="sum">
        <p>Kamomad: <b>{{ t.missing_qty || 0 }} dona — {{ money(t.missing_amount || 0) }} so'm</b> (xarid narxida). Shikast: <b>{{ t.broken_qty || 0 }} dona — {{ money(t.broken_amount || 0) }} so'm</b> (balans qiymatida).
          <template v-if="t.extra_qty"> Ro'yxatda yo'q, joyida topildi: <b>{{ t.extra_qty }} dona</b> — hisobga olinadi.</template></p>
        <p v-if="C.kind === 'takeover' && (t.missing_qty || t.broken_qty)">Kamomad va shikast uchun javobgar: <b>{{ C.from }}</b>.</p>
        <p v-if="C.note">Izoh: {{ C.note }}</p>
      </section>
      <section class="sig">
        <div v-if="C.from_needed"><small>{{ roles.from }}</small><b>{{ C.from }}</b>
          <span v-if="C.from_absent" class="ab">Imzolamadi: {{ C.from_absent }}</span>
          <span v-else-if="C.from_signed_at">Elektron imzo: {{ C.from_sign_name }} · {{ dmyHm(C.from_signed_at) }}</span>
          <span v-else class="ln">imzo: ______________________</span></div>
        <div><small>{{ roles.to }}</small><b>{{ C.to }}</b>
          <span v-if="C.to_signed_at">Elektron imzo: {{ C.to_sign_name }} · {{ dmyHm(C.to_signed_at) }}</span>
          <span v-else class="ln">imzo: ______________________</span></div>
      </section>
      <footer>
        <span v-if="C.sign_hash">Natija izi (sha256): <span class="mono">{{ C.sign_hash }}</span> — imzodan keyin dalolatnoma o'zgartirilmagan bo'lsa, panelda «natija o'zgarmagan» deb ko'rinadi.</span>
        <span>RestoPOS · chop etildi {{ dmyHm(now) }}</span>
      </footer>
    </article>
  </div>
</template>

<style scoped>
.pa { background: #E5E7EB; min-height: 100vh; padding: 16px; color: #0B1220; font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; }
.bar { display: flex; gap: 8px; align-items: center; justify-content: center; margin-bottom: 12px; flex-wrap: wrap; }
.bar button { min-height: 40px; padding: 0 18px; border-radius: 10px; border: 0; background: #0B1220; color: #fff; font: inherit; font-weight: 700; cursor: pointer; }
.bar button.g { background: #fff; color: #0B1220; border: 1px solid #CBD5E1; } .wn { color: #B45309; font-weight: 700; font-size: 14px; }
.er { text-align: center; color: #B91C1C; }
.sheet { width: 210mm; min-height: 297mm; margin: 0 auto; background: #fff; padding: 16mm 14mm; box-shadow: 0 4px 24px rgba(0, 0, 0, .12); font-size: 10.5pt; line-height: 1.45; box-sizing: border-box; }
header { display: flex; justify-content: space-between; gap: 12px; border-bottom: 2px solid #0B1220; padding-bottom: 8px; }
.org { display: flex; flex-direction: column; } .org b { font-size: 13pt; } .org span { color: #475569; font-size: 9.5pt; }
.no { font-size: 14pt; font-weight: 800; text-align: right; display: flex; flex-direction: column; } .no small { font-size: 10pt; font-weight: 600; color: #475569; }
h1 { text-align: center; font-size: 17pt; letter-spacing: .12em; margin: 14px 0 2px; } h2 { text-align: center; font-size: 11pt; font-weight: 600; margin: 0 0 10px; color: #334155; }
.intro { text-align: justify; margin: 0 0 10px; }
table { width: 100%; border-collapse: collapse; font-size: 8.6pt; }
th, td { border: 1px solid #94A3B8; padding: 3px 5px; vertical-align: top; } th { background: #F1F5F9; font-weight: 700; text-align: center; }
td:nth-child(1), td:nth-child(5), td:nth-child(6), td:nth-child(7), td:nth-child(8) { text-align: center; } .r { text-align: right; white-space: nowrap; }
td small { color: #64748B; } tr.m td:nth-child(7) { color: #B91C1C; font-weight: 800; } tr.b td:nth-child(8) { color: #B45309; font-weight: 800; } tr.x td { background: #EFF6FF; }
tfoot td { font-weight: 800; background: #F8FAFC; }
.mono { font-family: ui-monospace, Menlo, monospace; font-size: 7.6pt; overflow-wrap: anywhere; } td.mono { white-space: nowrap; overflow-wrap: normal; }
.sum { margin: 10px 0; } .sum p { margin: 0 0 4px; }
.sig { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 14px; }
.sig div { display: flex; flex-direction: column; gap: 2px; padding: 10px; border: 1px solid #CBD5E1; border-radius: 6px; }
.sig small { color: #64748B; font-size: 8.5pt; } .sig b { font-size: 11pt; } .sig span { font-size: 9pt; color: #047857; } .sig .ab { color: #B91C1C; } .sig .ln { color: #64748B; margin-top: 10px; }
footer { margin-top: 14px; padding-top: 6px; border-top: 1px solid #CBD5E1; display: flex; flex-direction: column; gap: 2px; font-size: 8pt; color: #64748B; }
@media print {
  .pa { background: #fff; padding: 0; } .no-print { display: none !important; }
  .sheet { box-shadow: none; width: auto; min-height: 0; padding: 0; }
  @page { size: A4; margin: 12mm; }
  tr { break-inside: avoid; }
}
@media (max-width: 820px) { .sheet { width: 100%; padding: 14px; } table { font-size: 7.5pt; } }
</style>
