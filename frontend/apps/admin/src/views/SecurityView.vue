<script setup lang="ts">
/**
 * Xavfsizlik — kim, qachon, qaysi qurilmadan kirdi. Diqqat talab qiladiganlar (yangi qurilma, uzoq kirmagan, Telegram'siz rahbar),
 * kirish tarixi va xodimlar holati bitta sahifada. Ruxsatlar — «Xodimlar va kirish»da, o'zgarishlar — «O'zgarishlar tarixi»da.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiEmpty, UiIcon, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { dmHm, dmyHm } from '@/utils/dt'

type Tab = 'attention' | 'logins' | 'people'
const TABS: { v: Tab; label: string }[] = [{ v: 'attention', label: 'Diqqat' }, { v: 'logins', label: 'Kirish tarixi' }, { v: 'people', label: 'Xodimlar holati' }]
const PERIODS = [{ v: 1, label: 'Bugun' }, { v: 7, label: '7 kun' }, { v: 30, label: '30 kun' }]
const route = useRoute(), router = useRouter(), a = useAuth()
const D = ref<any>(null), days = ref(7), q = ref(''), onlyNew = ref(false)
const tab = ref<Tab>((TABS.some(t => t.v === route.query.tab) ? route.query.tab : 'attention') as Tab)
const k = computed(() => D.value?.kpi ?? {})
const logins = computed(() => (D.value?.logins ?? []).filter((e: any) => (!onlyNew.value || e.new_device) && (!q.value.trim() || `${e.user} ${e.device} ${e.ip}`.toLowerCase().includes(q.value.trim().toLowerCase()))))
async function load() { try { D.value = await api.get('/sys/security', { days: days.value }) } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } }
onMounted(load)
watch(days, load)
watch(tab, (v) => router.replace({ query: v === 'attention' ? {} : { tab: v } }))
async function logoutAll(id: string, name: string) {
  if (!confirm(`${name} hamma qurilmadan chiqarilsinmi? U qaytadan kirishi kerak bo'ladi.`)) return
  try { await api.post(`/access/users/${id}/logout-all`); toast(`${name} hamma qurilmadan chiqarildi`) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
</script>

<template>
  <div v-if="D" class="sx">
    <header class="hd">
      <div class="ht"><h1>Xavfsizlik</h1>
        <p>Panelga kim, qachon va qaysi qurilmadan kirgani. Shubhali kirishni ko'rsangiz — xodimni bir bosishda hamma qurilmadan chiqaring.</p></div>
      <div class="hb">
        <RouterLink to="/users" class="lk"><UiIcon name="users" :size="15" /> Ruxsatlar</RouterLink>
        <RouterLink v-if="a.can('core.settings.view')" to="/audit" class="lk"><UiIcon name="clock" :size="15" /> O'zgarishlar tarixi</RouterLink>
      </div>
    </header>

    <div class="per" role="group" aria-label="Davr"><button v-for="p in PERIODS" :key="p.v" type="button" :class="{ on: days === p.v }" @click="days = p.v">{{ p.label }}</button></div>
    <section class="kpi">
      <div class="k hero"><span class="kl">Kirishlar</span><b>{{ k.logins }}</b><small>{{ k.people }} / {{ k.users }} xodim kirgan</small></div>
      <div class="k" :class="{ warn: k.new_devices }"><span class="kl">Yangi qurilma</span><b>{{ k.new_devices }}</b><small>{{ k.new_devices ? 'avval ko\'rilmagan qurilmadan kirish' : 'hamma odatdagi qurilmasidan' }}</small></div>
      <div class="k"><span class="kl">Parol yoki kod bilan</span><b>{{ k.by_password }}</b><small>qolganlari Telegram tasdig'i bilan</small></div>
      <div class="k" :class="{ warn: k.no_telegram }"><span class="kl">Telegram ulanmagan</span><b>{{ k.no_telegram }}</b><small>ularga kirish ogohlantirishi bormaydi</small></div>
      <div class="k" :class="{ warn: k.stale }"><span class="kl">Uzoq kirmagan</span><b>{{ k.stale }}</b><small>30 kundan ortiq{{ k.never ? ` · ${k.never} tasi hech kirmagan` : '' }}</small></div>
      <RouterLink v-if="a.can('core.settings.view')" to="/audit" class="k lnk"><span class="kl">O'zgarishlar</span><b>{{ k.changes }}</b><small>{{ k.deletes ? `${k.deletes} tasi o'chirish` : 'shu davrda' }} · ochish</small></RouterLink>
    </section>

    <nav class="tabs" role="tablist">
      <button v-for="t in TABS" :key="t.v" type="button" role="tab" :aria-selected="tab === t.v" :class="{ on: tab === t.v }" @click="tab = t.v">{{ t.label }}
        <i v-if="t.v === 'attention' && D.attention.length">{{ D.attention.length }}</i></button>
    </nav>

    <template v-if="tab === 'attention'">
      <UiEmpty v-if="!D.attention.length" title="Hammasi joyida" text="Yangi qurilmadan kirish yo'q, hamma rahbar Telegram'ga ulangan, uzoq kirmagan xodim yo'q." />
      <section v-else class="card ls">
        <div v-for="(x, i) in D.attention" :key="i" class="rw">
          <span class="ic" :class="x.tone">{{ x.tone === 'danger' ? '!' : '•' }}</span>
          <span class="fm"><b>{{ x.title }}</b><small>{{ x.text }}<template v-if="x.at"> · {{ dmHm(x.at) }}</template></small></span>
          <UiButton v-if="x.action === 'logout'" size="s" variant="secondary" @click="logoutAll(x.user_id, x.name)">Hamma qurilmadan chiqarish</UiButton>
          <RouterLink v-else to="/users" class="lk sm">Xodimlar va kirish</RouterLink>
        </div>
      </section>
    </template>

    <template v-else-if="tab === 'logins'">
      <div class="tb">
        <label class="sr"><UiIcon name="search" :size="16" /><input v-model="q" type="search" placeholder="Xodim, qurilma yoki IP…" aria-label="Qidirish" /></label>
        <div class="per"><button type="button" :class="{ on: !onlyNew }" @click="onlyNew = false">Hammasi</button><button type="button" :class="{ on: onlyNew }" @click="onlyNew = true">Yangi qurilma</button></div>
      </div>
      <UiEmpty v-if="!logins.length" title="Kirish topilmadi" text="Davrni yoki filtrni o'zgartirib ko'ring." />
      <section v-else class="card ls">
        <div v-for="e in logins" :key="e.id" class="rw">
          <span class="ic" :class="{ warn: e.new_device }">{{ e.user.slice(0, 1) }}</span>
          <span class="fm"><b>{{ e.user }}</b><small>{{ e.device }}<template v-if="e.ip"> · {{ e.ip }}</template></small></span>
          <UiChip v-if="e.new_device" tone="warn">yangi qurilma</UiChip>
          <UiChip :tone="e.method === 'telegram' ? 'ok' : 'neutral'">{{ e.method_label }}</UiChip>
          <time class="tm">{{ dmyHm(e.at) }}</time>
        </div>
      </section>
    </template>

    <template v-else>
      <section class="card ls">
        <div v-for="p in D.people" :key="p.id" class="rw">
          <span class="ic" :class="{ full: p.full }">{{ p.name.slice(0, 1) }}</span>
          <span class="fm"><b>{{ p.name }}</b><small>{{ p.roles }} · {{ p.never ? 'hali kirmagan' : `oxirgi kirish ${dmyHm(p.last_at)}` }}<template v-if="p.devices > 1"> · {{ p.devices }} ta qurilma</template></small></span>
          <UiChip v-if="p.full" tone="accent">to'liq ruxsat</UiChip>
          <UiChip :tone="p.telegram ? 'ok' : 'warn'">{{ p.telegram ? 'Telegram ulangan' : 'Telegram yo\'q' }}</UiChip>
          <UiChip v-if="p.stale" tone="warn">uzoq kirmagan</UiChip>
          <button v-if="!p.never" type="button" class="ib" title="Hamma qurilmadan chiqarish" :aria-label="`${p.name}: hamma qurilmadan chiqarish`" @click="logoutAll(p.id, p.name)"><UiIcon name="logout" :size="15" /></button>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.sx { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.hb { display: flex; gap: 8px; flex-wrap: wrap; }
.lk { display: inline-flex; align-items: center; gap: 6px; min-height: 2.8em; padding: 0 14px; border-radius: 12px; background: var(--surface); border: 1px solid var(--line); color: var(--ink); font-weight: 700; font-size: var(--fs-s); text-decoration: none; }
.lk:hover { background: var(--surface-2); } .lk.sm { min-height: 2.3em; padding: 0 12px; }
.per { display: inline-flex; gap: 4px; padding: 3px; border-radius: 12px; background: var(--surface-2); align-self: flex-start; flex-wrap: wrap; }
.per button { border: 0; background: transparent; font: inherit; font-size: var(--fs-s); font-weight: 700; color: var(--muted); padding: 6px 12px; border-radius: 9px; cursor: pointer; white-space: nowrap; }
.per button.on { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; text-decoration: none; color: var(--ink); }
.k .kl { font-size: var(--fs-xs); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
.k b { font: 700 var(--fs-2xl)/1.15 var(--font-display); letter-spacing: -.02em; white-space: nowrap; }
.k > small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.k.hero { background: var(--grad); border-color: transparent; color: #fff; } .k.hero .kl, .k.hero > small { color: rgba(255, 255, 255, .85); }
.k.warn b { color: var(--warn-ink); } .k.lnk:hover { border-color: var(--accent); }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs button { border: 0; background: transparent; padding: 10px 14px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; border-bottom: 2.5px solid transparent; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink); border-bottom-color: var(--accent); }
.tabs i { font-style: normal; font-size: var(--fs-xs); background: var(--warn); color: #fff; border-radius: 99px; padding: 1px 7px; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); min-width: 0; display: flex; flex-direction: column; }
.rw { display: flex; align-items: center; gap: 10px; padding: 11px 16px; border-top: 1px solid var(--line-2); min-width: 0; flex-wrap: wrap; } .rw:first-child { border-top: 0; }
.ic { width: 2.3em; height: 2.3em; flex-shrink: 0; border-radius: 50%; display: grid; place-items: center; font-weight: 800; background: var(--surface-3); color: var(--ink-2); text-transform: uppercase; }
.ic.warn { background: var(--warn-tint); color: var(--warn-ink); } .ic.danger { background: var(--danger-tint); color: var(--danger); } .ic.full { background: var(--accent-tint); color: var(--accent); }
.fm { flex: 1 1 12em; min-width: 0; display: flex; flex-direction: column; gap: 3px; } .fm b { font-weight: 700; overflow-wrap: anywhere; } .fm small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; overflow-wrap: anywhere; }
.tm { font-size: var(--fs-s); color: var(--muted); font-weight: 700; white-space: nowrap; min-width: 8.5em; text-align: right; }
.tb { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.sr { flex: 1 1 14em; min-width: 0; display: flex; align-items: center; gap: 8px; padding: 0 12px; min-height: 2.9em; border-radius: 12px; background: var(--surface); border: 1px solid var(--line); color: var(--muted); }
.sr input { flex: 1; min-width: 0; border: 0; background: transparent; font: inherit; color: var(--ink); outline: 0; }
.ib { width: 2.4em; height: 2.4em; flex-shrink: 0; border: 0; border-radius: 10px; background: transparent; color: var(--muted); cursor: pointer; display: grid; place-items: center; } .ib:hover { background: var(--surface-3); color: var(--ink); }
@media (max-width: 640px) { .rw { padding: 11px 12px; } .tm { min-width: 0; text-align: left; flex-basis: 100%; padding-left: 3.1em; } .hb { width: 100%; } .lk { flex: 1 1 auto; justify-content: center; } }
</style>
