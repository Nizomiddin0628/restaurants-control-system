<script setup lang="ts">
/**
 * v73 Modul sozlamalari: har modulning sozlamalari bitta sahifada (aylanma solig'i foizi, ertangi ro'yxat zaxirasi,
 * kechikishga ruxsat, oshxona ekrani ogohlantirishi…). Forma serverdagi sxemadan (module.json → settings_schema) quriladi —
 * yangi sozlama qo'shilsa, bu sahifaga tegmasdan o'zi paydo bo'ladi. Sirlar (token, kalit) bu yerda yo'q.
 */
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiEmpty, UiIcon, UiInput, UiSelect, UiToggle, t, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { useUi } from '@/stores/ui'

type Val = string | number | boolean | null
type Field = { key: string; type: 'integer' | 'number' | 'boolean' | 'string'; title: string; description: string; default: Val; value: Val;
               changed: boolean; suffix?: string; options?: { value: string; label: string }[] }
type Mod = { code: string; name: Record<string, string>; route: string | null; fields: Field[] }

const a = useAuth(), ui = useUi(), route = useRoute(), router = useRouter()
const mods = ref<Mod[]>([]), canEdit = ref(false), loading = ref(true), saving = ref(false), failed = ref('')
const code = ref(''), q = ref('')
const form = reactive<Record<string, Val>>({})

const nameOf = (m: Mod) => t(m.name, ui.lang)
const iconOf = (m: Mod) => ((a.me?.nav ?? []) as any[]).find(n => n.module === m.code)?.icon ?? 'sliders'
const cur = computed(() => mods.value.find(m => m.code === code.value) ?? null)
const needle = computed(() => q.value.trim().toLowerCase())
/** qidiruv modul nomi va sozlama nomi bo'yicha — «soliq» yozilsa Moliya chiqadi */
const shown = computed(() => !needle.value ? mods.value : mods.value.filter(m =>
  nameOf(m).toLowerCase().includes(needle.value) || m.fields.some(f => f.title.toLowerCase().includes(needle.value))))
const hit = (f: Field) => !!needle.value && f.title.toLowerCase().includes(needle.value)
const same = (x: Val, y: Val) => (x ?? '') === (y ?? '')
const dirty = computed(() => (cur.value?.fields ?? []).filter(f => !same(form[f.key], f.value)).map(f => f.key))
const changedCount = (m: Mod) => m.fields.filter(f => f.changed).length

function fill(m: Mod | null) {
  for (const k of Object.keys(form)) delete form[k]
  for (const f of m?.fields ?? []) form[f.key] = f.value
}
function pick(c: string) {
  if (c === code.value) return
  if (dirty.value.length && !confirm("Saqlanmagan o'zgarishlar bor. Ularni tashlab, boshqa modulga o'tasizmi?")) return
  code.value = c
}
watch(code, (c) => {
  fill(cur.value)
  if (c && route.query.m !== c) router.replace({ query: { ...route.query, m: c } })
})
onBeforeRouteLeave(() => !dirty.value.length || confirm("Saqlanmagan o'zgarishlar bor. Sahifadan chiqasizmi?"))

async function load() {
  loading.value = true; failed.value = ''
  try {
    const r = await api.get<{ can_edit: boolean; modules: Mod[] }>('/modules/settings')
    mods.value = r.modules; canEdit.value = r.can_edit
    const want = String(route.query.m ?? '')
    code.value = r.modules.some(m => m.code === want) ? want : (r.modules[0]?.code ?? '')
    fill(cur.value)
  } catch (e: any) { failed.value = e.detail ?? "Sozlamalarni yuklab bo'lmadi" } finally { loading.value = false }
  // havola orqali kelinganda (masalan ?m=finance) tanlangan modul ro'yxatda ko'rinib tursin
  nextTick(() => document.querySelector('.ms .list button.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }))
}
onMounted(load)

const show = (f: Field, v: Val) => f.type === 'boolean' ? (v ? 'ha' : "yo'q") : (f.options?.find(o => o.value === v)?.label ?? String(v ?? '—')) + (f.suffix && v !== null && v !== '' ? f.suffix : '')
function reset() { fill(cur.value) }
async function save() {
  const m = cur.value
  if (!m || !dirty.value.length) return
  const values: Record<string, Val> = {}
  for (const k of dirty.value) values[k] = form[k]
  saving.value = true
  try {
    const r = await api.put<Mod & { changed: string[] }>(`/modules/${m.code}/settings`, { values })
    const i = mods.value.findIndex(x => x.code === m.code)
    if (i >= 0) mods.value[i] = { code: r.code, name: r.name, route: r.route, fields: r.fields }
    fill(cur.value)
    toast(r.changed.length ? `Saqlandi — ${nameOf(m)}` : "O'zgarish yo'q")
  } catch (e: any) { toast(e.detail ?? 'Saqlanmadi', 'danger') } finally { saving.value = false }
}
</script>

<template>
  <div class="ms">
    <div class="hd">
      <div>
        <h1>Modul sozlamalari</h1>
        <p>Har bo'limning ish qoidalari bitta joyda. O'zgartirish darhol kuchga kiradi va «O'zgarishlar tarixi»ga yoziladi.</p>
      </div>
      <UiInput v-model="q" class="find" placeholder="Qidirish: soliq, zaxira, kechikish…" />
    </div>

    <UiEmpty v-if="failed" :title="failed" />
    <p v-else-if="loading" class="nt">Yuklanmoqda…</p>
    <UiEmpty v-else-if="!mods.length" title="Sozlanadigan modul yo'q" text="Avval «Modullar» sahifasida kerakli modullarni yoqing." />

    <div v-else class="two">
      <nav class="list" aria-label="Modullar">
        <button v-for="m in shown" :key="m.code" type="button" :class="{ on: m.code === code }" @click="pick(m.code)">
          <UiIcon :name="iconOf(m)" :size="18" />
          <span class="nm"><b>{{ nameOf(m) }}</b><small>{{ m.fields.length }} ta sozlama<template v-if="changedCount(m)"> · {{ changedCount(m) }} tasi o'zgartirilgan</template></small></span>
        </button>
        <p v-if="!shown.length" class="nt pad">«{{ q }}» bo'yicha hech narsa topilmadi.</p>
      </nav>

      <section v-if="cur" class="card">
        <header class="ch">
          <div><h2>{{ nameOf(cur) }}</h2><small v-if="!canEdit" class="ro">Faqat ko'rish — o'zgartirish uchun «Restoran sozlamalari»ni tahrirlash ruxsati kerak</small></div>
          <RouterLink v-if="cur.route" :to="cur.route" class="lnk">Bo'limni ochish</RouterLink>
        </header>

        <div v-for="f in cur.fields" :key="f.key" class="fr" :class="{ hit: hit(f), mod: !same(form[f.key], f.value), bool: f.type === 'boolean' }">
          <div class="ft">
            <b>{{ f.title }}</b>
            <small v-if="f.description">{{ f.description }}</small>
            <small class="df">
              Standart: {{ show(f, f.default) }}
              <button v-if="canEdit && !same(form[f.key], f.default)" type="button" class="rst" @click="form[f.key] = f.default">standartga qaytarish</button>
            </small>
          </div>
          <div class="fc">
            <UiToggle v-if="f.type === 'boolean'" :model-value="!!form[f.key]" :disabled="!canEdit" @update:model-value="form[f.key] = $event" />
            <UiSelect v-else-if="f.options" :model-value="(form[f.key] as string)" :options="f.options" :disabled="!canEdit" @update:model-value="form[f.key] = $event" />
            <UiInput v-else-if="f.type === 'string'" :model-value="(form[f.key] as string)" :disabled="!canEdit" @update:model-value="form[f.key] = $event" />
            <UiInput v-else :model-value="(form[f.key] as number)" type="number" :step="f.type === 'integer' ? 1 : 'any'" :suffix="f.suffix" :disabled="!canEdit"
                     @update:model-value="form[f.key] = $event" />
          </div>
        </div>

        <footer v-if="canEdit" class="cf">
          <UiChip v-if="dirty.length" tone="warn">{{ dirty.length }} ta saqlanmagan o'zgarish</UiChip>
          <span class="sp"></span>
          <UiButton variant="ghost" :disabled="!dirty.length || saving" @click="reset()">Bekor qilish</UiButton>
          <UiButton :disabled="!dirty.length || saving" @click="save()">{{ saving ? 'Saqlanmoqda…' : 'Saqlash' }}</UiButton>
        </footer>
      </section>
    </div>
  </div>
</template>

<style scoped>
.ms { display: flex; flex-direction: column; gap: 14px; }
.hd { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.hd h1 { margin: 0; font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; } .hd p { margin: 2px 0 0; color: var(--muted); font-size: var(--fs-s); max-width: 60ch; }
.find { width: min(100%, 22em); }
.nt { margin: 0; color: var(--muted); font-size: var(--fs-s); } .nt.pad { padding: 12px 14px; }
.two { display: grid; grid-template-columns: minmax(15em, 1fr) minmax(0, 2.6fr); gap: 14px; align-items: start; }
.list { display: flex; flex-direction: column; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); overflow: auto;
  max-height: calc(var(--vh100, 100vh) - 13.5em); position: sticky; top: 12px; }
.list button { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 10px; align-items: center; padding: 10px 14px; border: 0; border-top: 1px solid var(--line-2); background: transparent;
  font: inherit; text-align: left; color: var(--ink); cursor: pointer; }
.list button:first-child { border-top: 0; } .list button:hover { background: var(--surface-2); }
.list button.on { background: var(--accent-tint); color: var(--accent); }
.nm { display: flex; flex-direction: column; min-width: 0; } .nm b { font-size: var(--fs-s); font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nm small { color: var(--muted); font-size: var(--fs-xs); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; }
.ch { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 14px 16px; border-bottom: 1px solid var(--line); }
.ch h2 { margin: 0; font-size: var(--fs-l); font-weight: 800; } .ro { color: var(--muted); font-size: var(--fs-xs); }
.lnk { display: inline-flex; align-items: center; gap: 4px; font-size: var(--fs-s); font-weight: 700; color: var(--accent); text-decoration: none; white-space: nowrap; }
.fr { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(9em, 1fr); gap: 16px; align-items: center; padding: 12px 16px; border-top: 1px solid var(--line-2); }
.ch + .fr { border-top: 0; }
.fr.hit { background: var(--accent-tint); } .fr.mod { background: color-mix(in srgb, var(--accent) 5%, var(--surface)); }
.ft { display: flex; flex-direction: column; gap: 2px; min-width: 0; } .ft b { font-size: var(--fs-s); font-weight: 700; overflow-wrap: anywhere; }
.ft small { color: var(--muted); font-size: var(--fs-xs); line-height: 1.4; } .df { display: flex; gap: 8px; flex-wrap: wrap; align-items: baseline; }
.rst { border: 0; background: transparent; padding: 0; font: inherit; font-size: var(--fs-xs); font-weight: 700; color: var(--accent); cursor: pointer; }
.fc { display: flex; justify-content: flex-end; min-width: 0; } .fc > :deep(.ui-field) { width: 100%; }
.cf { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 12px 16px; border-top: 1px solid var(--line); position: sticky; bottom: 0; background: var(--surface);
  border-radius: 0 0 var(--radius-l) var(--radius-l); }
.sp { flex: 1; }
@media (max-width: 860px) {
  .two { grid-template-columns: minmax(0, 1fr); }
  .list { flex-direction: row; overflow-x: auto; max-height: none; position: static; }
  .list button { border-top: 0; border-right: 1px solid var(--line-2); flex-shrink: 0; max-width: 15em; }
  .fr { grid-template-columns: minmax(0, 1fr); gap: 8px; } .fc { justify-content: flex-start; }
  .fr.bool { grid-template-columns: minmax(0, 1fr) auto; }
}
</style>
