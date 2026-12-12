<script setup lang="ts">
/**
 * Bitta audit: o'tkazish (jarayonda) va hisobot (yakunlangan).
 * O'tkazish — telefonga mos: har band uchun uchta katta tugma (Joyida / Buzilish / Tegishli emas),
 * buzilishda izoh va foto/video dalil. Hisobot — ball, bo'limlar kesimi, oldingi audit bilan solishtirish,
 * buzilishlar ro'yxati; har buzilishdan bir tugma bilan vazifa ochiladi.
 */
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiEmpty, UiIcon, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { fmtDate, uploadWithProgress } from '@/components/training/upload'

const route = useRoute(), router = useRouter(), auth = useAuth()
const A = ref<any>(null)
const busy = ref(false)
const upId = ref<number | null>(null)
const showOk = ref(false)
const LV: Record<number, { code: string; label: string }> = { 1: { code: 'L1', label: 'Kichik' }, 2: { code: 'L2', label: 'Jiddiy' }, 3: { code: 'L3', label: 'Kritik' } }
const hasKb = computed(() => auth.hasModule('training'))

async function load() { A.value = await api.get(`/audits/${route.params.id}`) }
onMounted(async () => { try { await load() } catch (e: any) { toast(e.detail ?? 'Audit topilmadi', 'danger'); router.replace('/checks') } })

const edit = computed<boolean>(() => !!A.value?.can_edit)
const groups = computed(() => {
  const g: { name: string; items: any[] }[] = []
  for (const r of A.value?.results ?? []) { let s = g.find(x => x.name === r.section); if (!s) g.push((s = { name: r.section, items: [] })); s.items.push(r) }
  return g
})
const fails = computed<any[]>(() => (A.value?.results ?? []).filter((r: any) => r.result === 'fail'))
const oks = computed<any[]>(() => (A.value?.results ?? []).filter((r: any) => r.result === 'ok' || r.result === 'na'))
const c = computed(() => A.value?.counts ?? {})
const marked = computed(() => c.value.total - c.value.todo)
const tone = (s: number) => (s >= 90 ? 'ok' : s >= 70 ? 'mid' : 'low')
const delta = computed(() => (A.value?.previous ? A.value.score - A.value.previous.score : null))
const crit = (r: any) => (r.criteria || '').split('\n').map((x: string) => x.trim()).filter(Boolean)

async function mark(r: any, v: string) {
  const prev = r.result
  r.result = prev === v ? '' : v
  try { const x = await api.patch<any>(`/audits/results/${r.id}`, { result: r.result }); A.value.counts = x.counts; A.value.score = x.counts.score }
  catch (e: any) { r.result = prev; toast(e.detail ?? 'Xato', 'danger') }
}
async function saveComment(r: any) { try { await api.patch(`/audits/results/${r.id}`, { comment: r.comment }) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }
async function addPhotos(r: any, e: Event) {
  const input = e.target as HTMLInputElement
  upId.value = r.id
  try { for (const f of Array.from(input.files ?? [])) r.photos.push(await uploadWithProgress(`/audits/results/${r.id}/photos`, f)) }
  catch (err: any) { toast(err.detail ?? 'Yuklab bo\'lmadi', 'danger') } finally { upId.value = null; input.value = '' }
}
async function delPhoto(r: any, p: any) { try { await api.del(`/audits/photos/${p.id}`); r.photos = r.photos.filter((x: any) => x.id !== p.id) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }
async function saveSummary() { try { await api.patch(`/audits/${A.value.id}`, { summary: A.value.summary }) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }
async function finish() {
  busy.value = true
  try { await saveSummary(); A.value = await api.post(`/audits/${A.value.id}/finish`); toast(`Audit yakunlandi — ${A.value.score} ball`); window.scrollTo({ top: 0 }) }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function reopen() { try { A.value = await api.post(`/audits/${A.value.id}/reopen`); toast('Audit qayta ochildi') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }
async function remove() {
  if (!confirm("Bu audit o'chirilsinmi? Natijalar va rasmlar ham o'chadi.")) return
  try { await api.del(`/audits/${A.value.id}`); toast("O'chirildi"); router.replace('/checks') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function makeTask(r: any) {
  try { Object.assign(r, await api.post(`/audits/results/${r.id}/task`, {})); toast(`Vazifa ochildi — #${r.task.number}`) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
</script>

<template>
  <div v-if="A" class="ar">
    <header class="hd">
      <RouterLink to="/checks" class="back"><UiIcon name="chevron" :size="16" style="transform: rotate(90deg)" /> Auditlar</RouterLink>
      <div class="ht">
        <h1>{{ A.form_name }}</h1>
        <p>{{ A.branch?.name ?? 'Filial ko\'rsatilmagan' }} · {{ fmtDate(A.date) }}<template v-if="A.auditor"> · Auditor: {{ A.auditor.full_name }}</template></p>
      </div>
      <span class="stt" :class="A.status">{{ A.status === 'done' ? 'Yakunlangan' : 'Jarayonda' }}</span>
    </header>

    <!-- ============ O'TKAZISH ============ -->
    <template v-if="A.status === 'draft'">
      <div class="prog">
        <div class="bar"><i :style="{ width: (c.total ? (100 * marked) / c.total : 0) + '%' }"></i></div>
        <span><b>{{ marked }}/{{ c.total }}</b> band belgilandi</span>
        <span v-if="c.fail" class="bad">{{ c.fail }} ta buzilish</span>
      </div>
      <p v-if="!edit" class="note">Bu auditni {{ A.auditor?.full_name ?? 'auditor' }} o'tkazmoqda — yakunlangach hisobot shu yerda chiqadi.</p>

      <section v-for="g in groups" :key="g.name" class="sec">
        <h2>{{ g.name }} <small>{{ g.items.filter(x => x.result).length }}/{{ g.items.length }}</small></h2>
        <article v-for="r in g.items" :key="r.id" class="ck" :class="r.result || 'todo'">
          <div class="ct"><b>{{ r.title }}</b><span class="lv" :class="'l' + r.level">{{ LV[r.level].code }} · {{ LV[r.level].label }}</span></div>
          <ul v-if="crit(r).length" class="cr"><li v-for="(x, i) in crit(r)" :key="i">{{ x }}</li></ul>
          <RouterLink v-if="r.standard_id && hasKb" :to="`/kb?a=${r.standard_id}`" class="std"><UiIcon name="doc" :size="14" /> Standartni ochish</RouterLink>
          <div class="bt">
            <button type="button" class="b ok" :class="{ on: r.result === 'ok' }" :disabled="!edit" @click="mark(r, 'ok')"><UiIcon name="check" :size="16" /> Joyida</button>
            <button type="button" class="b fail" :class="{ on: r.result === 'fail' }" :disabled="!edit" @click="mark(r, 'fail')"><UiIcon name="x" :size="16" /> Buzilish</button>
            <button type="button" class="b na" :class="{ on: r.result === 'na' }" :disabled="!edit" @click="mark(r, 'na')">Tegishli emas</button>
          </div>
          <div v-if="r.result === 'fail'" class="ev">
            <textarea v-model="r.comment" rows="2" :disabled="!edit" placeholder="Nima topildi? Qisqa yozing" aria-label="Buzilish izohi" @blur="saveComment(r)"></textarea>
            <div class="ph">
              <span v-for="p in r.photos" :key="p.id" class="pt">
                <video v-if="p.kind === 'video'" :src="p.url" preload="metadata" muted playsinline></video><img v-else :src="p.url" alt="Dalil" loading="lazy" />
                <button v-if="edit" type="button" aria-label="Faylni o'chirish" @click="delPhoto(r, p)"><UiIcon name="x" :size="12" /></button>
              </span>
              <label v-if="edit" class="up" :class="{ wait: upId === r.id }"><UiIcon name="camera" :size="18" /><span>{{ upId === r.id ? 'Yuklanmoqda…' : 'Foto / video' }}</span>
                <input type="file" accept="image/*,video/*" multiple hidden @change="addPhotos(r, $event)" /></label>
            </div>
          </div>
        </article>
      </section>

      <section v-if="edit" class="sec">
        <h2>Auditor xulosasi</h2>
        <textarea v-model="A.summary" class="sum" rows="3" placeholder="Restoran haqida umumiy fikr: nima yaxshi, nimaga e'tibor berish kerak" aria-label="Auditor xulosasi" @blur="saveSummary"></textarea>
      </section>
      <footer v-if="edit" class="ft">
        <UiButton variant="ghost" @click="remove"><UiIcon name="trash" :size="14" /> O'chirish</UiButton><span style="flex: 1"></span>
        <UiButton variant="brand" :loading="busy" :disabled="c.todo > 0" @click="finish">{{ c.todo ? `Yana ${c.todo} ta band qoldi` : 'Auditni yakunlash' }}</UiButton>
      </footer>
    </template>

    <!-- ============ HISOBOT ============ -->
    <template v-else>
      <section class="top">
        <div class="score" :class="tone(A.score)">
          <span class="ring" :style="{ '--p': A.score / 100 }"><b>{{ A.score }}</b></span>
          <div><b>{{ A.score >= 90 ? 'Juda yaxshi' : A.score >= 70 ? 'Qoniqarli' : 'Jiddiy kamchiliklar bor' }}</b>
            <small>{{ c.ok }} ta band joyida · {{ c.fail }} ta buzilish<template v-if="c.na"> · {{ c.na }} ta tegishli emas</template></small>
            <small v-if="A.previous" class="cmp" :class="{ better: delta! > 0, worse: delta! < 0 }">Oldingi audit ({{ fmtDate(A.previous.date) }}): {{ A.previous.score }} ball · {{ delta! > 0 ? '▲ +' + delta : delta! < 0 ? '▼ ' + delta : 'o\'zgarmagan' }}</small>
            <small v-else>Bu filialda shu shablon bo'yicha birinchi audit</small></div>
        </div>
        <div class="lvs"><span class="lv l1">L1 · Kichik <b>{{ c.l1 }}</b></span><span class="lv l2">L2 · Jiddiy <b>{{ c.l2 }}</b></span><span class="lv l3">L3 · Kritik <b>{{ c.l3 }}</b></span></div>
      </section>

      <section class="sec">
        <h2>Bo'limlar kesimida</h2>
        <div class="tb" role="table">
          <div class="tr th" role="row"><span>Bo'lim</span><span>Joyida</span><span>L1</span><span>L2</span><span>L3</span></div>
          <div v-for="s in A.sections" :key="s.name" class="tr" role="row"><span>{{ s.name }}</span><span>{{ s.ok }}/{{ s.total }}</span><span :class="{ z: !s.l1 }">{{ s.l1 }}</span><span :class="{ z: !s.l2 }">{{ s.l2 }}</span><span :class="{ z: !s.l3, cr3: s.l3 }">{{ s.l3 }}</span></div>
        </div>
      </section>

      <section v-if="A.summary" class="sec"><h2>Auditor xulosasi</h2><p class="sm">{{ A.summary }}</p></section>

      <section class="sec">
        <h2>Buzilishlar <small>{{ fails.length }}</small></h2>
        <UiEmpty v-if="!fails.length" title="Buzilish topilmadi" text="Hamma band standartga mos." />
        <article v-for="r in fails" :key="r.id" class="ck fail rep">
          <div class="ct"><b>{{ r.title }}</b><span class="lv" :class="'l' + r.level">{{ LV[r.level].code }} · {{ LV[r.level].label }}</span></div>
          <small class="sn">{{ r.section }}</small>
          <p v-if="r.comment" class="cm">{{ r.comment }}</p>
          <div v-if="r.photos.length" class="ph"><a v-for="p in r.photos" :key="p.id" :href="p.url" target="_blank" rel="noopener" class="pt big">
            <video v-if="p.kind === 'video'" :src="p.url" preload="metadata" muted playsinline></video><img v-else :src="p.url" alt="Dalil" loading="lazy" /></a></div>
          <div class="ra">
            <RouterLink v-if="r.task" :to="`/tasks?open=${r.task.id}`" class="tk"><UiIcon name="check" :size="14" /> Vazifa #{{ r.task.number }} ochilgan</RouterLink>
            <UiButton v-else-if="A.can_task" size="s" variant="secondary" @click="makeTask(r)"><UiIcon name="plus" :size="14" /> Vazifa ochish</UiButton>
            <RouterLink v-if="r.standard_id && hasKb" :to="`/kb?a=${r.standard_id}`" class="std"><UiIcon name="doc" :size="14" /> Standart</RouterLink>
          </div>
        </article>
      </section>

      <section v-if="oks.length" class="sec">
        <button type="button" class="tg" :aria-expanded="showOk" @click="showOk = !showOk"><UiIcon name="chevron" :size="14" :style="{ transform: showOk ? 'rotate(180deg)' : '' }" /> Joyida bo'lgan bandlar ({{ oks.length }})</button>
        <ul v-if="showOk" class="okl"><li v-for="r in oks" :key="r.id"><UiIcon :name="r.result === 'ok' ? 'check' : 'x'" :size="14" /> {{ r.title }}<em v-if="r.result === 'na'"> — tegishli emas</em></li></ul>
      </section>

      <footer v-if="A.can_reopen" class="ft"><UiButton variant="ghost" @click="remove"><UiIcon name="trash" :size="14" /> O'chirish</UiButton><span style="flex: 1"></span><UiButton variant="secondary" @click="reopen">Qayta ochish</UiButton></footer>
    </template>
  </div>
</template>

<style scoped>
.ar { display: flex; flex-direction: column; gap: 14px; max-width: 60em; margin: 0 auto; width: 100%; font-size: var(--fs-b); }
.hd { display: flex; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.back { display: inline-flex; align-items: center; gap: 4px; color: var(--ink-2); font-weight: 700; font-size: var(--fs-s); text-decoration: none; padding: 6px 0; flex-basis: 100%; }
.ht { flex: 1 1 200px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); line-height: 1.2; letter-spacing: -.02em; overflow-wrap: anywhere; } .ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.stt { font-size: var(--fs-s); font-weight: 800; padding: 5px 12px; border-radius: 99px; white-space: nowrap; background: var(--accent-tint); color: var(--accent); } .stt.done { background: var(--ok-tint); color: var(--ok); }
.prog { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: var(--fs-s); color: var(--muted); padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); position: sticky; top: 8px; z-index: 2; box-shadow: var(--shadow-s); }
.prog .bar { flex: 1 1 140px; height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; } .prog .bar i { display: block; height: 100%; background: var(--grad); transition: width .4s; }
.prog b { color: var(--ink); } .bad { color: var(--danger); font-weight: 800; }
.note { margin: 0; padding: 10px 14px; border-radius: 12px; background: var(--surface-2); color: var(--ink-2); font-size: var(--fs-s); }
.sec { display: flex; flex-direction: column; gap: 10px; }
.sec h2 { margin: 6px 0 0; font-size: var(--fs-l); font-weight: 800; letter-spacing: -.01em; display: flex; align-items: baseline; gap: 8px; } .sec h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 700; }
.ck { display: flex; flex-direction: column; gap: 10px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); }
.ck.ok { border-color: color-mix(in srgb, var(--ok) 45%, var(--line)); } .ck.fail { border-color: color-mix(in srgb, var(--danger) 45%, var(--line)); } .ck.na { border-color: color-mix(in srgb, var(--muted) 45%, var(--line)); }
.ct { display: flex; gap: 10px; align-items: flex-start; justify-content: space-between; } .ct b { font-size: var(--fs-b); line-height: 1.35; overflow-wrap: anywhere; }
.lv { flex-shrink: 0; font-size: var(--fs-xs); font-weight: 800; padding: 3px 9px; border-radius: 99px; white-space: nowrap; background: var(--info-tint); color: var(--info); }
.lv.l2 { background: var(--warn-tint); color: var(--warn-ink); } .lv.l3 { background: var(--danger-tint); color: var(--danger); } .lv b { margin-left: 4px; }
.cr { margin: 0; padding-left: 1.2em; display: flex; flex-direction: column; gap: 3px; color: var(--ink-2); font-size: var(--fs-s); line-height: 1.45; }
.std { display: inline-flex; align-items: center; gap: 5px; align-self: flex-start; color: var(--accent); font-size: var(--fs-s); font-weight: 700; text-decoration: none; }
.bt { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.b { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 46px; padding: 0 8px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface-2); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 800; cursor: pointer; transition: background-color .2s, border-color .2s, color .2s; }
.b:disabled { cursor: default; opacity: .7; }
.b.ok.on { background: var(--ok); border-color: var(--ok); color: #fff; } .b.fail.on { background: var(--danger); border-color: var(--danger); color: #fff; } .b.na.on { background: var(--ink-2); border-color: var(--ink-2); color: var(--surface); }
.ev { display: flex; flex-direction: column; gap: 8px; }
textarea { width: 100%; min-height: 3em; resize: vertical; padding: 10px 12px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; line-height: 1.45; }
textarea:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.ph { display: flex; gap: 8px; flex-wrap: wrap; }
.pt { position: relative; width: 5.2em; height: 5.2em; border-radius: 12px; overflow: hidden; background: var(--surface-3); display: block; } .pt.big { width: 8em; height: 8em; }
.pt img, .pt video { width: 100%; height: 100%; object-fit: cover; display: block; }
.pt button { position: absolute; top: 4px; right: 4px; width: 22px; height: 22px; border-radius: 50%; border: 0; background: rgba(0, 0, 0, .65); color: #fff; display: grid; place-items: center; cursor: pointer; }
.up { width: 5.2em; height: 5.2em; border-radius: 12px; border: 1px dashed color-mix(in srgb, var(--accent) 55%, var(--line)); color: var(--accent); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; cursor: pointer; font-size: var(--fs-xs); font-weight: 700; text-align: center; }
.up.wait { opacity: .6; pointer-events: none; }
.sum { min-height: 5em; }
.ft { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); }
/* hisobot */
.top { display: flex; gap: 16px; align-items: center; justify-content: space-between; flex-wrap: wrap; padding: 18px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); }
.score { --c: var(--accent); display: flex; align-items: center; gap: 16px; min-width: 0; flex: 1 1 280px; } .score.ok { --c: var(--ok); } .score.low { --c: var(--danger); }
.ring { width: 5.6em; height: 5.6em; border-radius: 50%; flex-shrink: 0; display: grid; place-items: center; background: conic-gradient(var(--c) calc(var(--p) * 360deg), var(--surface-3) 0); position: relative; }
.ring::after { content: ''; position: absolute; inset: .5em; border-radius: 50%; background: var(--surface); }
.ring b { position: relative; z-index: 1; font-family: var(--font-display); font-size: var(--fs-2xl); color: var(--c); }
.score div { display: flex; flex-direction: column; gap: 3px; min-width: 0; } .score div > b { font-size: var(--fs-l); } .score small { font-size: var(--fs-s); color: var(--muted); line-height: 1.4; }
.cmp.better { color: var(--ok); font-weight: 700; } .cmp.worse { color: var(--danger); font-weight: 700; }
.lvs { display: flex; gap: 6px; flex-wrap: wrap; }
.tb { border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); overflow: hidden; }
.tr { display: grid; grid-template-columns: minmax(0, 1fr) 5em 3em 3em 3em; gap: 8px; padding: 10px 14px; border-top: 1px solid var(--line-2); font-size: var(--fs-s); align-items: center; }
.tr span:not(:first-child) { text-align: center; font-weight: 800; } .tr span:first-child { overflow-wrap: anywhere; font-weight: 600; }
.th { border-top: 0; background: var(--surface-2); color: var(--muted); } .th span { font-weight: 700 !important; }
.z { color: var(--muted); font-weight: 600 !important; } .cr3 { color: var(--danger); }
.sm { margin: 0; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); line-height: 1.55; white-space: pre-line; }
.rep .sn { color: var(--muted); font-size: var(--fs-s); margin-top: -6px; } .cm { margin: 0; line-height: 1.5; }
.ra { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.tk { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 99px; background: var(--ok-tint); color: var(--ok); font-size: var(--fs-s); font-weight: 700; text-decoration: none; }
.tg { align-self: flex-start; display: inline-flex; align-items: center; gap: 6px; border: 0; background: transparent; color: var(--ink-2); font: inherit; font-weight: 700; font-size: var(--fs-s); cursor: pointer; padding: 6px 0; }
.okl { list-style: none; margin: 0; padding: 12px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; font-size: var(--fs-s); color: var(--ink-2); }
.okl li { display: flex; gap: 8px; align-items: flex-start; } .okl svg { color: var(--ok); flex-shrink: 0; margin-top: 2px; } .okl em { color: var(--muted); }
@media (max-width: 600px) { .ct { flex-direction: column; gap: 6px; } .tr { grid-template-columns: minmax(0, 1fr) 4em 2.4em 2.4em 2.4em; padding: 10px; } }
</style>
