<script setup lang="ts">
/**
 * Rahbar hisobotlari Telegram'da (v64, Dodo IS'dagi AIDA boti uslubida).
 * Ulash botning o'zida: /hisobotlar → turi → filiallar → «Qo'llash» (shaxsiy chat yoki bot qo'shilgan guruh).
 * Bu yerda: qanday ulanadi, har hisobot hozir qanday ko'rinadi (namuna), kim qaysi chatga nimani ulagan — o'chirish/yoqish.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiEmpty, UiIcon, UiSelect, UiToggle, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { dmHm } from '@/utils/dt'

const a = useAuth()
const D = ref<any>(null)
const cur = ref('daily')
const branch = ref<string>('')
const prev = ref<any>(null)
const loadingPrev = ref(false)
const sending = ref(false)
const nowHm = new Date().toTimeString().slice(0, 5)

async function load() { D.value = await api.get('/bot/alerts') }
async function loadPrev() {
  loadingPrev.value = true
  try { prev.value = await api.get('/bot/alerts/preview', { kind: cur.value, ...(branch.value ? { branch_id: branch.value } : {}) }) }
  catch (e: any) { prev.value = { text: e.detail ?? 'Xato' } } finally { loadingPrev.value = false }
}
onMounted(async () => { await load(); loadPrev() })
watch([cur, branch], loadPrev)

const kinds = computed<any[]>(() => D.value?.kinds ?? [])
const groups = computed(() => [
  { title: '🔔 Ogohlantirishlar', sub: 'voqea bo\'lishi bilan keladi', list: kinds.value.filter(k => k.group === 'alert') },
  { title: '📋 Hisobotlar', sub: 'jadval bo\'yicha keladi', list: kinds.value.filter(k => k.group === 'report') },
])
const subs = computed<any[]>(() => D.value?.subs ?? [])
const nOn = (code: string) => subs.value.filter(s => s.kind === code && s.enabled).length
const K = computed(() => kinds.value.find(k => k.code === cur.value))
const brOpts = computed(() => [{ value: '', label: 'Barcha filiallar' }, ...(D.value?.branches ?? []).map((b: any) => ({ value: String(b.id), label: b.name }))])
const botLink = computed(() => (D.value?.bot_username ? `https://t.me/${D.value.bot_username}` : ''))
const groupLink = computed(() => (D.value?.bot_username ? `https://t.me/${D.value.bot_username}?startgroup=hisobot` : ''))

/** Telegram HTML (faqat b, i, code) — server qiymatlarni allaqachon ekranlagan */
const tgHtml = (t: string) => String(t || '')
  .replace(/<(\/?)(b|i|code)>/g, '\u0001$1$2\u0002').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/\u0001/g, '<').replace(/\u0002/g, '>').replace(/\n/g, '<br>')

async function toggle(s: any, v: boolean) {
  try { const r = await api.patch<any>(`/bot/alerts/${s.id}`, { enabled: v }); Object.assign(s, r); toast(v ? 'Yoqildi' : "O'chirildi") }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function remove(s: any) {
  if (!confirm(`«${s.chat_title}» chatidan «${s.title}» olib tashlansinmi?`)) return
  try { await api.del(`/bot/alerts/${s.id}`); await load(); toast("Olib tashlandi") } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function sendMe() {
  sending.value = true
  try { await api.post(`/bot/alerts/test?kind=${cur.value}`); toast("Telegram'ingizga yuborildi") } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { sending.value = false }
}
</script>

<template>
  <div v-if="D" class="al">
    <section class="intro">
      <div class="it">
        <h2>Rahbar hisobotlari Telegram'da</h2>
        <p>Restoranni masofadan boshqarish uchun: muhim voqea bo'lishi bilan ogohlantirish, jadval bo'yicha hisobot va istalgan paytda hozirgi raqamlar.
          Shaxsiy chatga ham, rahbarlar guruhiga ham ulanadi. Har kim faqat o'z filiallari bo'yicha ulay oladi.</p>
        <ol class="steps">
          <li><b>1</b><span>Botni oching yoki rahbarlar guruhiga qo'shing</span></li>
          <li><b>2</b><span>Chatda <code>/hisobotlar</code> deb yozing</span></li>
          <li><b>3</b><span>Hisobotni tanlang va filiallarni belgilang</span></li>
          <li><b>4</b><span>«✅ Qo'llash» — tayyor, hisobot o'zi keladi</span></li>
        </ol>
        <p class="cmd">Istalgan payt: <code>/tushum</code> — tarmoq tushumi, <code>/metrika</code> — asosiy ko'rsatkichlar.</p>
      </div>
      <div class="ib">
        <a v-if="botLink" :href="botLink" target="_blank" rel="noopener" class="lk"><UiIcon name="send" :size="15" /> Botni ochish</a>
        <a v-if="groupLink" :href="groupLink" target="_blank" rel="noopener" class="lk"><UiIcon name="users" :size="15" /> Guruhga qo'shish</a>
        <small v-if="!botLink">Bot hali ulanmagan — «Ulash va sozlash» tabida token kiriting.</small>
      </div>
    </section>

    <div class="cols">
      <div class="left">
        <section v-for="g in groups" :key="g.title" class="card">
          <header class="ch"><b>{{ g.title }}</b><small>{{ g.sub }}</small></header>
          <button v-for="k in g.list" :key="k.code" type="button" class="kd" :class="{ on: cur === k.code }" @click="cur = k.code">
            <span class="ki">{{ k.icon }}</span>
            <span class="kt"><b>{{ k.title }}</b><small>{{ k.desc }}</small><em>🕘 {{ k.when }}</em></span>
            <span v-if="nOn(k.code)" class="kn" :title="`${nOn(k.code)} ta chatga ulangan`">{{ nOn(k.code) }} chat</span>
          </button>
        </section>

        <section class="card">
          <header class="ch"><b>Ulangan chatlar</b><small>{{ subs.length ? `${subs.length} ta ulanish` : 'hali yo\'q' }}</small></header>
          <UiEmpty v-if="!subs.length" title="Hali hech kim ulamagan" text="Botda /hisobotlar yozing — ulangan hisobotlar shu yerda ko'rinadi." />
          <div v-for="s in subs" :key="s.id" class="sb" :class="{ off: !s.enabled }">
            <span class="si">{{ s.icon }}</span>
            <span class="st"><b>{{ s.title }}</b>
              <small>{{ s.group ? '👥' : '👤' }} {{ s.chat_title }} · {{ s.branches }}<template v-if="s.user"> · ulagan: {{ s.user }}</template></small>
              <small v-if="s.last_sent_at" class="ls">Oxirgi: {{ dmHm(s.last_sent_at) }}</small></span>
            <template v-if="D.can_manage">
              <UiToggle :model-value="s.enabled" :aria-label="`${s.title} — yoqish/o'chirish`" @update:model-value="(v: boolean) => toggle(s, v)" />
              <button type="button" class="x" aria-label="Olib tashlash" title="Olib tashlash" @click="remove(s)"><UiIcon name="trash" :size="15" /></button>
            </template>
          </div>
        </section>
      </div>

      <aside class="right">
        <header class="ph">
          <div><b>{{ K?.icon }} {{ K?.title }}</b><small>{{ prev?.live ? 'Hozirgi ma\'lumotlar bilan' : 'Namuna xabar' }} · {{ K?.when }}</small></div>
          <UiSelect v-if="prev?.live" v-model="branch" :options="brOpts" aria-label="Filial" />
        </header>
        <div class="chat">
          <div class="bub" :class="{ dim: loadingPrev }">
            <div v-if="prev" v-html="tgHtml(prev.text)"></div>
            <time>{{ nowHm }}</time>
          </div>
        </div>
        <div class="pa">
          <UiButton v-if="a.me?.telegram_linked !== false" size="s" variant="secondary" :loading="sending" @click="sendMe()"><UiIcon name="send" :size="14" /> O'zimga yuborib ko'rish</UiButton>
          <small>Hisobot sizga ham kelsin desangiz — botda /hisobotlar.</small>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.al { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.intro { display: flex; gap: 16px; flex-wrap: wrap; align-items: flex-start; padding: 18px 20px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); }
.it { flex: 1 1 32em; min-width: 0; }
.it h2 { margin: 0; font-family: var(--font-display); font-size: var(--fs-l); }
.it p { margin: 6px 0 0; color: var(--ink-2); font-size: var(--fs-s); line-height: 1.5; max-width: 60em; }
.steps { list-style: none; margin: 12px 0 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12em), 1fr)); gap: 8px; }
.steps li { display: flex; gap: 8px; align-items: center; padding: 8px 10px; border-radius: 10px; background: var(--surface-2); font-size: var(--fs-s); line-height: 1.35; }
.steps b { width: 1.8em; height: 1.8em; border-radius: 50%; background: var(--grad); color: #fff; display: grid; place-items: center; flex-shrink: 0; font-size: var(--fs-xs); }
code { font-family: var(--font-mono); font-size: .92em; background: var(--surface-3); padding: 1px 6px; border-radius: 6px; }
.cmd { font-size: var(--fs-s); }
.ib { display: flex; flex-direction: column; gap: 8px; align-items: stretch; min-width: 12em; }
.ib small { color: var(--muted); font-size: var(--fs-xs); max-width: 16em; }
.lk { display: inline-flex; align-items: center; justify-content: center; gap: 6px; padding: 9px 14px; border-radius: 10px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); text-decoration: none; font-weight: 700; font-size: var(--fs-s); }
.lk:hover { border-color: var(--accent); color: var(--accent); }
.cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 26em); gap: 14px; align-items: start; }
.left { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); overflow: hidden; }
.ch { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; padding: 12px 16px; border-bottom: 1px solid var(--line-2); }
.ch b { font-size: var(--fs-b); } .ch small { color: var(--muted); font-size: var(--fs-xs); }
.kd { display: grid; grid-template-columns: 2.2em minmax(0, 1fr) auto; gap: 10px; align-items: center; width: 100%; padding: 11px 16px; border: 0; border-top: 1px solid var(--line-2); border-left: 3px solid transparent; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.kd:first-of-type { border-top: 0; } .kd:hover { background: var(--surface-2); }
.kd.on { background: var(--accent-tint); border-left-color: var(--accent); }
.ki { font-size: 1.35em; text-align: center; }
.kt { display: flex; flex-direction: column; gap: 2px; min-width: 0; } .kt b { font-size: var(--fs-b); }
.kt small { color: var(--ink-2); font-size: var(--fs-s); line-height: 1.4; } .kt em { font-style: normal; color: var(--muted); font-size: var(--fs-xs); }
.kn { font-size: var(--fs-xs); font-weight: 800; color: var(--ok); background: var(--ok-tint); border-radius: 99px; padding: 3px 9px; white-space: nowrap; }
.sb { display: grid; grid-template-columns: 2em minmax(0, 1fr) auto auto; gap: 10px; align-items: center; padding: 10px 16px; border-top: 1px solid var(--line-2); }
.sb:first-of-type { border-top: 0; } .sb.off { opacity: .55; }
.si { font-size: 1.2em; text-align: center; }
.st { display: flex; flex-direction: column; min-width: 0; } .st b { font-size: var(--fs-s); } .st small { color: var(--muted); font-size: var(--fs-xs); overflow-wrap: anywhere; }
.x { width: 2.2em; height: 2.2em; border: 1px solid var(--line); border-radius: 9px; background: var(--surface); color: var(--muted); cursor: pointer; display: grid; place-items: center; }
.x:hover { color: var(--danger); border-color: var(--danger); }
/* namuna — Telegram xabari ko'rinishida */
.right { position: sticky; top: 12px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); overflow: hidden; min-width: 0; }
.ph { display: flex; gap: 10px; align-items: center; justify-content: space-between; flex-wrap: wrap; padding: 12px 14px; border-bottom: 1px solid var(--line-2); }
.ph > div { display: flex; flex-direction: column; min-width: 0; } .ph b { font-size: var(--fs-b); } .ph small { color: var(--muted); font-size: var(--fs-xs); }
.ph :deep(select) { max-width: 14em; }
.chat { padding: 16px 14px; background: color-mix(in srgb, var(--accent) 7%, var(--surface-2)); min-height: 14em; }
.bub { position: relative; max-width: 100%; padding: 10px 12px 18px; border-radius: 4px 14px 14px 14px; background: var(--surface); box-shadow: var(--shadow-s); font-size: var(--fs-s); line-height: 1.5; color: var(--ink); overflow-wrap: anywhere; transition: opacity .2s; }
.bub.dim { opacity: .5; }
.bub time { position: absolute; right: 10px; bottom: 4px; font-size: 10px; color: var(--muted); }
.pa { display: flex; flex-direction: column; gap: 6px; align-items: flex-start; padding: 12px 14px; border-top: 1px solid var(--line-2); }
.pa small { color: var(--muted); font-size: var(--fs-xs); }
@media (max-width: 1100px) { .cols { grid-template-columns: minmax(0, 1fr); } .right { position: static; } }
</style>
