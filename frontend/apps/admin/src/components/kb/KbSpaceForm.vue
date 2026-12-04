<script setup lang="ts">
/**
 * Bilimlar bazasi bo'limi: nom, belgi, tavsif va mavzular ro'yxati.
 * Mavzu nomi o'zgartirilsa — shu mavzudagi standartlarda ham almashadi. Ichida standart bor mavzu o'chirilmaydi.
 */
import { computed, ref, watch } from 'vue'
import { KINDS, type KbKind } from '@/components/kb/kinds'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiIcon, UiInput, toast } from '@restopos/ui'

/** value: null — yopiq; {} — yangi; { id … } — tahrirlash. counts: mavzu → standartlar soni */
const props = withDefaults(defineProps<{ value: any | null; counts: Record<string, number>; total: number; canUp: boolean; canDown: boolean; kind?: KbKind }>(), { kind: 'standards' })
const W = computed(() => KINDS[props.kind])
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved', id: number): void; (e: 'removed'): void; (e: 'move', d: number): void }>()

const ICONS = ['👥', '🍳', '🤝', '🛡️', '💳', '🛵', '📣', '⭐', '🧭', '📘', '🧼', '🔥', '📦', '🧾', '☕', '🍽️', '🧑‍🍳', '🚪']
const f = ref<any>(null)
const saving = ref(false)
watch(() => props.value, (v) => {
  f.value = v ? { id: v.id, name: v.name ?? '', icon: v.icon ?? '📘', description: v.description ?? '', topics: (v.topics ?? []).map((t: string) => ({ orig: t, text: t })) } : null
  if (f.value && !f.value.topics.length) f.value.topics.push({ orig: null, text: '' })
}, { immediate: true })
const used = (t: { orig: string | null }) => (t.orig ? props.counts[t.orig] ?? 0 : 0)
const dupe = computed(() => {
  const seen = new Set<string>()
  for (const t of f.value?.topics ?? []) { const k = t.text.trim().toLowerCase(); if (!k) continue; if (seen.has(k)) return t.text.trim(); seen.add(k) }
  return ''
})

async function save() {
  const v = f.value
  if (!v.name.trim()) { toast("Bo'lim nomini yozing", 'danger'); return }
  if (dupe.value) { toast(`«${dupe.value}» mavzusi ikki marta yozilgan`, 'danger'); return }
  const rename: Record<string, string> = {}
  for (const t of v.topics) if (t.orig && t.text.trim() && t.text.trim() !== t.orig) rename[t.orig] = t.text.trim()
  const data = { name: v.name.trim(), icon: v.icon, description: v.description.trim(), topics: v.topics.map((t: any) => t.text.trim()).filter(Boolean), rename, kind: props.kind }
  saving.value = true
  try {
    const r = v.id ? await api.put<any>(`/training/kb/spaces/${v.id}`, data) : await api.post<any>('/training/kb/spaces', data)
    toast(v.id ? 'Saqlandi' : `Bo'lim qo'shildi — endi unga ${W.value.one} yozing`)
    emit('saved', r.id)
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { saving.value = false }
}
async function remove() {
  const n = props.total
  if (n && !W.value.orphan) { toast(`Bo'limda ${n} ta ${W.value.one} bor — avval ularni boshqa bo'limga o'tkazing`, 'danger'); return }
  if (!confirm(n ? `«${f.value.name}» bo'limi o'chirilsinmi? Ichidagi ${n} ta ${W.value.one} yo'qolmaydi — «Bo'limsiz»ga o'tadi.` : `«${f.value.name}» bo'limi o'chirilsinmi?`)) return
  try { await api.del(`/training/kb/spaces/${f.value.id}`); toast("Bo'lim o'chirildi"); emit('removed') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
</script>

<template>
  <UiDrawer :open="!!f" :title="f?.id ? 'Bo\'limni tahrirlash' : 'Yangi bo\'lim'" width="560px" @close="emit('close')">
    <template v-if="f">
      <UiInput v-model="f.name" label="Bo'lim nomi" placeholder="Masalan: Jamoa (HR), Oshxona, Xizmat" />
      <div class="grp"><span class="lb">Belgi</span>
        <div class="ic"><button v-for="i in ICONS" :key="i" type="button" :class="{ on: f.icon === i }" :aria-label="i" @click="f.icon = i">{{ i }}</button></div>
      </div>
      <UiInput v-model="f.description" label="Qisqa tavsif" placeholder="Bu bo'limda nimalar bo'ladi" />

      <div class="grp"><span class="lb">Mavzular</span><small>Bo'lim ichidagi {{ W.many }} shu mavzular bo'yicha saralanadi.</small>
        <div v-for="(t, k) in f.topics" :key="k" class="tr">
          <input v-model="t.text" maxlength="60" :placeholder="k === 0 ? 'Masalan: Gigiyena' : 'Mavzu nomi'" :aria-label="`Mavzu ${k + 1}`" @keydown.enter.prevent="f.topics.splice(k + 1, 0, { orig: null, text: '' })" />
          <em v-if="used(t)">{{ used(t) }} ta</em>
          <button type="button" :disabled="!!used(t)" :title="used(t) ? `Ichida ${W.one} bor — avval ularni boshqa mavzuga o'tkazing` : 'O\'chirish'" aria-label="Mavzuni o'chirish" @click="f.topics.splice(k, 1)"><UiIcon name="x" :size="14" /></button>
        </div>
        <UiButton variant="ghost" size="s" @click="f.topics.push({ orig: null, text: '' })"><UiIcon name="plus" :size="14" /> Mavzu qo'shish</UiButton>
      </div>

      <div v-if="f.id" class="grp"><span class="lb">Ro'yxatdagi o'rni</span>
        <div class="mv"><UiButton variant="secondary" size="s" :disabled="!canUp" @click="emit('move', -1)">↑ Yuqoriga</UiButton><UiButton variant="secondary" size="s" :disabled="!canDown" @click="emit('move', 1)">↓ Pastga</UiButton></div>
      </div>
    </template>
    <template #footer>
      <UiButton v-if="f?.id" variant="danger" aria-label="Bo'limni o'chirish" @click="remove"><UiIcon name="trash" :size="14" /></UiButton><span style="flex: 1"></span>
      <UiButton variant="ghost" @click="emit('close')">Bekor</UiButton><UiButton variant="brand" :loading="saving" @click="save">Saqlash</UiButton>
    </template>
  </UiDrawer>
</template>

<style scoped>
.grp { display: flex; flex-direction: column; gap: 8px; }
.lb { font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); } .grp small { color: var(--muted); font-size: var(--fs-s); margin-top: -4px; }
.ic { display: flex; flex-wrap: wrap; gap: 6px; }
.ic button { width: 42px; height: 42px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface); font-size: 20px; cursor: pointer; display: grid; place-items: center; }
.ic button.on { border-color: var(--accent); background: var(--accent-tint); box-shadow: 0 0 0 3px var(--accent-tint); }
.tr { display: flex; align-items: center; gap: 8px; }
.tr input { flex: 1; min-width: 0; min-height: 40px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); padding: 0 12px; font: inherit; }
.tr input:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.tr em { font-style: normal; font-size: var(--fs-s); font-weight: 700; color: var(--muted); white-space: nowrap; }
.tr button { width: 34px; height: 34px; flex-shrink: 0; border-radius: 9px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); cursor: pointer; display: grid; place-items: center; }
.tr button:disabled { opacity: .35; cursor: not-allowed; }
.mv { display: flex; gap: 8px; flex-wrap: wrap; }
</style>
