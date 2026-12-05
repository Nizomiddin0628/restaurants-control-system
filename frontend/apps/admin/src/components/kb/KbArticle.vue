<script setup lang="ts">
/**
 * Bilimlar bazasi — bitta standart: matn (sarlavha va qadamlar), material, «Tanishdim» tasdig'i.
 * Rahbar uchun qo'shimcha: kim tanishdi (tanishmaganlar tepada), eslatma, yangi versiya, qoralamani e'lon qilish.
 */
import { computed, ref, watch } from 'vue'
import { KINDS, type KbKind } from '@/components/kb/kinds'
import { api } from '@restopos/api'
import { UiAvatar, UiButton, UiEmpty, UiIcon, toast } from '@restopos/ui'
import MediaView from '@/components/training/MediaView.vue'
import StdBody from '@/components/training/StdBody.vue'
import { fmtDate } from '@/components/training/upload'
import { catColor } from '@/components/training/steps'

const props = withDefaults(defineProps<{ a: any; space?: any; can: boolean; audText?: string; tab: 'rule' | 'who'; kind?: KbKind; full?: boolean }>(), { kind: 'standards', full: false })
const W = computed(() => KINDS[props.kind])
const emit = defineEmits<{ (e: 'edit'): void; (e: 'changed'): void; (e: 'update:tab', v: 'rule' | 'who'): void }>()

const rows = ref<any[] | null>(null)
const whoQ = ref('')
const agree = ref(false)
const busy = ref(false)
async function loadWho() { rows.value = null; rows.value = await api.get(`/training/standards/${props.a.id}/acks`) }
watch(() => [props.a.id, props.a.version, props.a.acked], () => { agree.value = false; whoQ.value = ''; rows.value = null; if (props.tab === 'who') loadWho() })
watch(() => props.tab, (t) => { if (t === 'who' && rows.value === null) loadWho() }, { immediate: true })

const pct = computed(() => (props.a.audience ? Math.round((100 * props.a.acked) / props.a.audience) : 0))
const tone = computed(() => (pct.value >= 90 ? 'ok' : pct.value >= 50 ? 'mid' : 'low'))
const pend = computed(() => (rows.value ?? []).filter(r => !r.acked_at))
const whoShown = computed(() => {
  const s = whoQ.value.trim().toLowerCase()
  return (rows.value ?? []).filter(r => !s || r.user.full_name.toLowerCase().includes(s) || (r.user.position || '').toLowerCase().includes(s))
})

async function ack() {
  busy.value = true
  try { await api.post(`/training/my/standards/${props.a.id}/ack`); toast('Tasdiqlandi ✓ Rahmat!'); emit('changed') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function remind() {
  busy.value = true
  try {
    const r = await api.post<{ pending: number; sent: number }>(`/training/standards/${props.a.id}/remind`)
    toast(r.sent ? `${r.sent} kishiga Telegram eslatma yuborildi` : r.pending ? `${r.pending} kishi tanishmagan — ularda Telegram ulanmagan, og'zaki ayting` : 'Hamma tanishgan ✓', r.sent || !r.pending ? 'ok' : 'info')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function newVersion() {
  const a = props.a
  if (!confirm(`«${a.title}» o'zgardimi? Yangi versiya (v${a.version + 1}) chiqadi va hamma qaytadan tanishib chiqishi kerak bo'ladi.`)) return
  try { await api.post(`/training/standards/${a.id}/new-version`); toast(`v${a.version + 1} chiqdi — xodimlarga xabar yuborildi`); emit('changed') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function publish() {
  const a = props.a
  busy.value = true
  try {
    await api.put(`/training/standards/${a.id}`, { title: a.title, category: a.category, body: a.body, file_url: a.file_url || '', responsible_id: a.responsible_id, is_active: true,
      roles: a.roles, positions: a.positions, user_ids: a.user_ids, everyone: a.everyone, space_id: a.space_id, is_draft: false })
    toast("E'lon qilindi — xodimlar endi ko'radi"); emit('changed')
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
</script>

<template>
  <article class="ka" :class="{ full }" :style="{ '--cc': catColor(a.category) }">
    <header class="kh">
      <div class="kc">
        <span class="sp">{{ space ? `${space.icon} ${space.name}` : "Bo'limsiz" }}</span>
        <span v-if="a.category" class="tp"><i></i>{{ a.category }}</span>
        <span class="ver">v{{ a.version }}</span>
        <span v-if="a.is_draft" class="dr">Qoralama</span>
      </div>
      <h2>{{ a.title }}</h2>
      <p class="km">Yangilangan: {{ fmtDate(a.updated_at) }}<template v-if="a.responsible"> · Mas'ul: {{ a.responsible.full_name }}</template><template v-if="can && audText"> · Kim uchun: {{ audText }}</template></p>
      <div v-if="can" class="act">
        <UiButton size="s" variant="secondary" @click="emit('edit')"><UiIcon name="edit" :size="14" /> Tahrirlash</UiButton>
        <UiButton v-if="!a.is_draft" size="s" variant="ghost" @click="newVersion"><UiIcon name="repeat" :size="14" /> Yangi versiya</UiButton>
      </div>
    </header>

    <div v-if="can && a.is_draft" class="draft">
      <div><b>Bu qoralama — xodimlar hali ko'rmaydi.</b><span>Matnni restoraningizga moslab tahrirlang, keyin e'lon qiling.</span></div>
      <UiButton size="s" variant="brand" :loading="busy" @click="publish">E'lon qilish</UiButton>
    </div>

    <nav v-if="can && !a.is_draft" class="vt">
      <button type="button" :class="{ on: tab === 'rule' }" @click="emit('update:tab', 'rule')">Qoida</button>
      <button type="button" :class="{ on: tab === 'who' }" @click="emit('update:tab', 'who')">Kim tanishdi <em :class="{ bad: a.audience - a.acked > 0 }">{{ a.acked }}/{{ a.audience }}</em></button>
    </nav>

    <template v-if="tab === 'rule' || !can || a.is_draft">
      <StdBody :body="a.body" />
      <MediaView v-if="a.file_view" :media="a.file_view" label="Materialni ochish" />
      <div v-if="a.must_ack && !a.acked_at" class="ackb">
        <span class="nw">{{ a.prev_acked ? `Qoida yangilandi (v${a.version}) — qaytadan tanishing` : `Siz bu ${W.one} bilan hali tanishmagansiz` }}</span>
        <label class="agree"><input v-model="agree" type="checkbox" /> <span>{{ W.One }}ni o'qidim, tushundim va bajaraman</span></label>
        <UiButton variant="brand" :disabled="!agree" :loading="busy" @click="ack"><UiIcon name="check" :size="15" /> Tasdiqlash</UiButton>
      </div>
      <p v-else-if="a.must_ack" class="done"><UiIcon name="check" :size="15" /> Tanishgansiz · {{ fmtDate(a.acked_at) }}</p>
    </template>

    <template v-else>
      <div class="pr" :class="tone"><div class="bar"><i :style="{ width: pct + '%' }"></i></div><span><b>{{ pct }}%</b> tanishgan</span></div>
      <div class="who-t">
        <label class="srch"><UiIcon name="search" :size="15" /><input v-model="whoQ" type="search" placeholder="Xodim yoki lavozim" aria-label="Xodim yoki lavozim" /></label>
        <UiButton v-if="pend.length" size="s" variant="brand" :loading="busy" @click="remind"><UiIcon name="bell" :size="14" /> {{ pend.length }} kishiga eslatish</UiButton>
      </div>
      <p v-if="rows === null" class="mut">Yuklanmoqda…</p>
      <div v-for="r in whoShown" :key="r.user.id" class="wr">
        <UiAvatar :name="r.user.full_name" :src="r.user.avatar" :size="34" />
        <span class="wn"><b>{{ r.user.full_name }}</b><small>{{ [r.user.position, r.user.branch].filter(Boolean).join(' · ') || r.user.phone }}</small></span>
        <span v-if="r.acked_at" class="st ok">✓ {{ fmtDate(r.acked_at) }}</span><span v-else class="st no">Tanishmagan</span>
      </div>
      <UiEmpty v-if="rows && !rows.length" :title="`Bu ${W.one} hech kimga biriktirilmagan`" text="«Tahrirlash» → «Kim tanishishi kerak»." />
    </template>
  </article>
</template>

<style scoped>
.ka { --cc: var(--accent); display: flex; flex-direction: column; gap: 14px; min-width: 0; }
/* v66: standart ichida (butun sahifa) — o'qishga qulay kenglik, katta sarlavha */
.ka.full { max-width: 58em; margin: 0 auto; width: 100%; gap: 18px; }
.ka.full .kh h2 { font-size: var(--fs-3xl); letter-spacing: -.025em; }
.ka.full .kh { padding-bottom: 18px; }
.kh { display: flex; flex-direction: column; gap: 8px; padding-bottom: 14px; border-bottom: 1px solid var(--line); }
.kc { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.sp { font-size: var(--fs-s); font-weight: 700; color: var(--ink-2); padding: 3px 10px; border-radius: 99px; background: var(--surface-2); border: 1px solid var(--line-2); }
.tp { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 99px; font-size: var(--fs-s); font-weight: 700; color: var(--cc); background: color-mix(in srgb, var(--cc) 13%, transparent); }
.tp i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.ver { font: 700 var(--fs-xs) var(--font-mono); color: var(--muted); border: 1px solid var(--line); border-radius: 6px; padding: 1px 6px; }
.dr { font-size: var(--fs-xs); font-weight: 800; color: var(--ink-2); border: 1px dashed var(--muted); border-radius: 6px; padding: 1px 7px; }
.kh h2 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); line-height: 1.2; letter-spacing: -.02em; overflow-wrap: anywhere; }
.km { margin: 0; font-size: var(--fs-s); color: var(--muted); line-height: 1.45; }
.act { display: flex; gap: 8px; flex-wrap: wrap; }
.draft { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 12px 14px; border-radius: 14px; border: 1px dashed color-mix(in srgb, var(--accent) 55%, var(--line)); background: var(--accent-tint); }
.draft div { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1 1 240px; } .draft b { font-size: var(--fs-s); } .draft span { font-size: var(--fs-s); color: var(--ink-2); }
.vt { display: flex; gap: 4px; border-bottom: 1px solid var(--line); }
.vt button { position: relative; border: 0; background: transparent; padding: 10px 12px; font: inherit; font-weight: 700; font-size: var(--fs-s); color: var(--muted); cursor: pointer; display: inline-flex; gap: 6px; align-items: center; }
.vt button::after { content: ''; position: absolute; left: 8px; right: 8px; bottom: -1px; height: 2.5px; border-radius: 2px; background: var(--grad); transform: scaleX(0); transition: transform .3s cubic-bezier(.2,.8,.2,1); }
.vt button.on { color: var(--ink); } .vt button.on::after { transform: scaleX(1); }
.vt em { font-style: normal; font-size: var(--fs-xs); padding: 1px 7px; border-radius: 99px; background: color-mix(in srgb, var(--ok) 15%, transparent); color: var(--ok); } .vt em.bad { background: color-mix(in srgb, var(--danger) 13%, transparent); color: var(--danger); }
.ackb { display: flex; flex-direction: column; gap: 10px; align-items: flex-start; padding: 14px 16px; border-radius: 16px; border: 1px solid color-mix(in srgb, var(--accent) 40%, var(--line)); background: var(--accent-tint); }
.nw { font-size: var(--fs-s); font-weight: 800; color: var(--accent); }
.agree { display: flex; gap: 10px; align-items: center; cursor: pointer; font-weight: 600; font-size: var(--fs-b); min-height: var(--touch); }
.agree input { width: 1.5em; height: 1.5em; flex-shrink: 0; accent-color: var(--accent); }
.done { margin: 0; display: inline-flex; align-items: center; gap: 6px; align-self: flex-start; padding: 8px 14px; border-radius: 99px; font-size: var(--fs-s); font-weight: 700; color: var(--ok); background: color-mix(in srgb, var(--ok) 13%, transparent); }
.pr { --bc: var(--accent); display: flex; align-items: center; gap: 10px; font-size: var(--fs-s); color: var(--muted); }
.pr.ok { --bc: var(--ok); } .pr.low { --bc: var(--danger); }
.pr .bar { flex: 1; height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; }
.pr .bar i { display: block; height: 100%; border-radius: inherit; background: var(--bc); transition: width .8s cubic-bezier(.2,.8,.2,1); }
.pr b { color: var(--ink); }
.who-t { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.srch { display: flex; align-items: center; gap: 8px; min-height: 36px; padding: 0 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--muted); flex: 1 1 200px; min-width: 0; }
.srch:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.srch input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-size: var(--fs-s); }
.wr { display: flex; align-items: center; gap: 10px; padding: 9px 2px; border-bottom: 1px solid var(--line-2); }
.wn { flex: 1; min-width: 0; display: flex; flex-direction: column; } .wn b { font-size: var(--fs-s); overflow-wrap: anywhere; } .wn small { font-size: var(--fs-s); color: var(--muted); }
.st { font-size: var(--fs-s); font-weight: 700; white-space: nowrap; } .st.ok { color: var(--ok); } .st.no { color: var(--danger); }
.mut { color: var(--muted); font-size: var(--fs-s); margin: 0; }
@media (max-width: 600px) { .ackb { align-items: stretch; } }
</style>
