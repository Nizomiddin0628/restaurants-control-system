<script setup lang="ts">
/** Aktiv qo'shish / tahrirlash. Inventar raqami bo'sh qolsa — toifa kodi bo'yicha o'zi beriladi (OSH-0001). */
import { computed, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiInput, UiSelect, money, toast } from '@restopos/ui'

const props = defineProps<{ open: boolean; asset?: any | null; meta: any; branchId?: string | number | null }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved', a: any): void }>()
const f = ref<any>(null)
const busy = ref(false)

watch(() => props.open, (v) => {
  if (!v) return
  const a = props.asset
  f.value = a ? {
    name: a.name, branch_id: a.branch_id, category_id: a.category_id ?? '', inv_no: a.inv_no, qty: a.qty, unit_cost: a.unit_cost, purchase_date: a.purchase_date ?? '',
    supplier: a.supplier, serial_no: a.serial_no, warranty_until: a.warranty_until ?? '', location: a.location, status: a.status, condition: a.condition, note: a.note,
  } : { name: '', branch_id: props.branchId || props.meta.branches[0]?.id || '', category_id: props.meta.categories[0]?.id ?? '', inv_no: '', qty: 1, unit_cost: 0,
    purchase_date: '', supplier: '', serial_no: '', warranty_until: '', location: '', status: 'in_use', condition: 'new', note: '' }
}, { immediate: true })

const cat = computed(() => props.meta.categories.find((c: any) => String(c.id) === String(f.value?.category_id)))
const total = computed(() => (Number(f.value?.qty) || 0) * (Number(f.value?.unit_cost) || 0))
async function save() {
  const x = f.value
  if (!x.name.trim()) { toast('Aktiv nomini yozing', 'danger'); return }
  busy.value = true
  try {
    const body = { ...x, branch_id: Number(x.branch_id), category_id: x.category_id ? Number(x.category_id) : null, qty: Number(x.qty) || 0, unit_cost: Number(String(x.unit_cost).replace(/\s/g, '')) || 0,
      purchase_date: x.purchase_date || null, warranty_until: x.warranty_until || null }
    const r = props.asset ? await api.put(`/assets/item/${props.asset.id}`, body) : await api.post('/assets/item', body)
    toast(props.asset ? 'Saqlandi' : `Aktiv qo'shildi — ${r.inv_no}`); emit('saved', r)
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
</script>

<template>
  <UiDrawer :open="open" :title="asset ? 'Aktivni tahrirlash' : 'Yangi aktiv'" width="620px" @close="emit('close')">
    <template v-if="f">
      <UiInput v-model="f.name" label="Nomi" placeholder="Masalan: Parokonvektomat 10 GN" />
      <div class="g2">
        <UiSelect v-model="f.category_id" label="Toifa" :options="meta.categories.map((c: any) => ({ value: c.id, label: `${c.icon} ${c.name}` }))" />
        <UiSelect v-model="f.branch_id" label="Filial" :options="meta.branches.map((b: any) => ({ value: b.id, label: b.name }))" />
      </div>
      <div class="g3">
        <UiInput v-model="f.qty" type="number" label="Soni" />
        <UiInput v-model="f.unit_cost" type="number" label="Narxi (bittasi)" suffix="so'm" />
        <UiInput v-model="f.purchase_date" type="date" label="Sotib olingan sana" />
      </div>
      <p class="sum">Jami qiymati: <b>{{ money(total) }} so'm</b><template v-if="cat?.life_months"> · foydalanish muddati {{ cat.life_months }} oy — har oy {{ money(Math.round(total / cat.life_months)) }} so'm eskiradi</template></p>
      <div class="g2">
        <UiInput v-model="f.location" label="Joyi" placeholder="Oshxona, Zal, Bar…" />
        <UiInput v-model="f.inv_no" label="Inventar raqami" :placeholder="asset ? '' : `bo'sh qolsa o'zi beriladi: ${cat?.code ?? 'BOS'}-0001`" />
      </div>
      <div class="g2">
        <UiInput v-model="f.supplier" label="Yetkazib beruvchi" />
        <UiInput v-model="f.serial_no" label="Seriya raqami" />
      </div>
      <div class="g3">
        <UiInput v-model="f.warranty_until" type="date" label="Kafolat muddati" />
        <UiSelect v-model="f.status" label="Holati" :options="meta.statuses.filter((s: any) => ['in_use', 'repair', 'stored'].includes(s.value) || s.value === f.status)" />
        <UiSelect v-model="f.condition" label="Ahvoli" :options="meta.conditions" />
      </div>
      <label class="nt"><span>Izoh</span><textarea v-model="f.note" rows="2" placeholder="Rangi, o'lchami, qo'shimcha ma'lumot"></textarea></label>
      <p class="hint">Chek, hisob-faktura va kafolat talonini aktiv kartasida yuklaysiz. Aktiv filial direktori nomiga yoziladi.</p>
    </template>
    <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="emit('close')">Bekor</UiButton><UiButton variant="brand" :loading="busy" @click="save">Saqlash</UiButton></template>
  </UiDrawer>
</template>

<style scoped>
.g2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 14em), 1fr)); gap: 10px; }
.g3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10em), 1fr)); gap: 10px; }
.sum { margin: -2px 0 0; font-size: var(--fs-s); color: var(--muted); line-height: 1.45; } .sum b { color: var(--ink); }
.nt { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-s); font-weight: 700; }
.nt textarea { width: 100%; resize: vertical; padding: 10px 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; font-size: var(--fs-b); line-height: 1.45; }
.nt textarea:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.hint { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); }
</style>
