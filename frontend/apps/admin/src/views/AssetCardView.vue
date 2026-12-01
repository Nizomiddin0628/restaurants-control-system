<script setup lang="ts">
/**
 * Aktiv kartasi — QR yorliqdan ochiladi (/assets/a/OSH-0012).
 * Qiymati va eskirishi, kafolat, mas'ul, hujjatlar (chek, hisob-faktura, kafolat taloni), ta'mir tarixi, dalolatnomalardagi natijalar.
 * Telefonda: «Ta'mirga berish» va rasm — bir tugma bilan.
 */
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, money, toast } from '@restopos/ui'
import { dmy } from '@/utils/dt'
import AssetForm from '@/components/assets/AssetForm.vue'
import AssetScan from '@/components/assets/AssetScan.vue'
import { COND, DOCS, KIND, LSTATUS, STATUS, som } from '@/components/assets/as'
import { uploadWithProgress } from '@/components/training/upload'

const route = useRoute(), router = useRouter()
const A = ref<any>(null)
const err = ref('')
const meta = ref<any>(null)
async function load() {
  err.value = ''
  try { A.value = await api.get(`/assets/a/${encodeURIComponent(String(route.params.inv))}`) }
  catch (e: any) { A.value = null; err.value = e.detail ?? 'Aktiv topilmadi' }
}
watch(() => route.params.inv, load, { immediate: true })
const can = computed(() => A.value?.can ?? {})
const wearPct = computed(() => (A.value?.life_months ? Math.min(100, Math.round((100 * A.value.months_used) / A.value.life_months)) : 0))
const gone = computed(() => ['lost', 'written_off'].includes(A.value?.status))

// tahrirlash
const editing = ref(false)
async function edit() { meta.value ??= await api.get('/assets/meta'); editing.value = true }
async function saved(a: any) { editing.value = false; if (a.inv_no !== route.params.inv) router.replace(`/assets/a/${encodeURIComponent(a.inv_no)}`); else await load() }

// rasm
const upPhoto = ref(false)
async function onPhoto(e: Event) {
  const input = e.target as HTMLInputElement, f = input.files?.[0]; if (!f) return
  upPhoto.value = true
  try { const r = await uploadWithProgress<{ photo: string }>(`/assets/item/${A.value.id}/photo`, f); A.value.photo = r.photo; toast('Rasm saqlandi') }
  catch (er: any) { toast(er.detail ?? 'Yuklab bo\'lmadi', 'danger') } finally { upPhoto.value = false; input.value = '' }
}

// ta'mir
const rp = ref<any>(null)
async function sendRepair() {
  if (!rp.value.problem.trim()) { toast('Nima buzilganini yozing', 'danger'); return }
  try { await api.post(`/assets/item/${A.value.id}/repairs`, rp.value); toast("Ta'mirga berildi"); rp.value = null; await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const openRepair = computed(() => (A.value?.repairs ?? []).find((r: any) => r.status === 'open'))
const rc = ref<any>(null)
async function closeRepair() {
  try { await api.post(`/assets/repairs/${rc.value.id}/close`, { cost: Number(rc.value.cost) || 0, note: rc.value.note }); toast("Ta'mir yopildi"); rc.value = null; await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}

// hujjat
const dc = ref<any>(null)
const dcBusy = ref(false)
async function onDoc(e: Event) {
  const input = e.target as HTMLInputElement, f = input.files?.[0]; if (!f) return
  dcBusy.value = true
  try {
    await api.upload(`/assets/item/${A.value.id}/docs`, f, { kind: dc.value.kind, title: dc.value.title })
    toast('Hujjat saqlandi'); dc.value = null; await load()
  } catch (er: any) { toast(er.detail ?? 'Yuklab bo\'lmadi', 'danger') } finally { dcBusy.value = false; input.value = '' }
}
async function delDoc(d: any) {
  if (!confirm(`«${d.title}» o'chirilsinmi?`)) return
  try { await api.del(`/assets/docs/${d.id}`); A.value.docs = A.value.docs.filter((x: any) => x.id !== d.id) } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const DOC_OPTS = [{ value: 'receipt', label: '🧾 Chek' }, { value: 'invoice', label: '📄 Hisob-faktura' }, { value: 'warranty', label: '🛡️ Kafolat taloni' },
  { value: 'contract', label: '📑 Shartnoma' }, { value: 'act', label: '📋 Dalolatnoma' }, { value: 'other', label: '📎 Boshqa' }]

// hisobdan chiqarish
const wo = ref<any>(null)
async function writeOff() {
  try { await api.post(`/assets/item/${A.value.id}/write-off`, { note: wo.value.note }); toast('Hisobdan chiqarildi'); wo.value = null; await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function remove() {
  if (!confirm("Bu yozuv xato kiritilganmi? U butunlay o'chiriladi. Haqiqiy chiqim uchun «Hisobdan chiqarish»ni ishlating.")) return
  try { await api.del(`/assets/item/${A.value.id}`); toast("O'chirildi"); router.replace('/assets?tab=list') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const scanning = ref(false)
const printLabel = () => window.open(router.resolve({ path: '/print/labels', query: { ids: String(A.value.id) } }).href, '_blank')
</script>

<template>
  <div class="ac">
    <div class="tp">
      <RouterLink to="/assets?tab=list" class="back"><UiIcon name="chevron" :size="16" style="transform: rotate(90deg)" /> Aktivlar</RouterLink>
      <button type="button" class="scn" @click="scanning = true"><UiIcon name="camera" :size="15" /> Boshqasini skanerlash</button>
    </div>
    <UiEmpty v-if="err" :title="err" text="Inventar raqamini tekshiring yoki QR skaner bilan qayta urinib ko'ring.">
      <UiButton variant="brand" @click="scanning = true"><UiIcon name="camera" :size="15" /> Skanerlash</UiButton>
    </UiEmpty>

    <template v-else-if="A">
      <header class="hd">
        <div class="ht">
          <span class="inv">{{ A.inv_no }}</span>
          <h1>{{ A.category?.icon }} {{ A.name }}</h1>
          <p>{{ A.category?.name ?? 'Toifasiz' }} · {{ A.branch?.name }}<template v-if="A.location"> · {{ A.location }}</template></p>
          <div class="cs"><UiChip :tone="STATUS[A.status]?.tone">{{ STATUS[A.status]?.label }}</UiChip><UiChip :tone="COND[A.condition]?.tone">{{ COND[A.condition]?.label }}</UiChip>
            <UiChip v-if="A.in_repair && A.qty > 1" tone="warn">{{ A.in_repair }} donasi ta'mirda</UiChip>
            <UiChip v-if="A.warranty_until" :tone="A.warranty_ok ? 'info' : 'neutral'">{{ A.warranty_ok ? `kafolat ${dmy(A.warranty_until)} gacha` : 'kafolat tugagan' }}</UiChip></div>
        </div>
      </header>

      <div class="ab" v-if="!gone">
        <UiButton v-if="can.count && (!openRepair || A.in_repair < A.qty)" variant="secondary" @click="rp = { problem: '', vendor: '' }"><UiIcon name="wrench" :size="15" /> Ta'mirga berish</UiButton>
        <UiButton v-if="can.count && openRepair" variant="brand" @click="rc = { ...openRepair, cost: '', note: '' }"><UiIcon name="check" :size="15" /> Ta'mir tugadi</UiButton>
        <label v-if="can.count" class="ub" :class="{ wait: upPhoto }"><UiIcon name="camera" :size="15" /> {{ upPhoto ? 'Yuklanmoqda…' : A.photo ? 'Rasmni yangilash' : 'Rasmga olish' }}
          <input type="file" accept="image/*" capture="environment" hidden @change="onPhoto" /></label>
        <UiButton v-if="can.manage" variant="ghost" @click="edit"><UiIcon name="edit" :size="15" /> Tahrirlash</UiButton>
        <UiButton variant="ghost" @click="printLabel"><UiIcon name="list" :size="15" /> Yorliq</UiButton>
      </div>

      <div class="g">
        <section class="card media">
          <div class="ph" :class="{ empty: !A.photo }"><img v-if="A.photo" :src="A.photo" :alt="A.name" /><span v-else class="np">{{ A.category?.icon ?? '📦' }}<small>rasm yo'q</small></span></div>
          <div class="qr"><span class="qs" v-html="A.qr"></span><div><b>{{ A.inv_no }}</b><small>Yorliqdagi QR kod shu kartani ochadi. Telefonning oddiy kamerasi ham o'qiydi.</small></div></div>
        </section>

        <section class="card">
          <h2>Qiymati</h2>
          <div class="vl">
            <div><small>Boshlang'ich</small><b>{{ money(A.total_cost) }}</b><em>{{ A.qty }} × {{ money(A.unit_cost) }}</em></div>
            <div class="hl"><small>Balans qiymati (bugun)</small><b>{{ money(A.book_value) }}</b><em>so'm</em></div>
          </div>
          <div class="wr"><div class="wb"><i :class="wearPct >= 90 ? 'hi' : wearPct >= 60 ? 'md' : ''" :style="{ width: wearPct + '%' }"></i></div>
            <small v-if="A.purchase_date">{{ A.months_used }} oy ishlatilgan · muddati {{ A.life_months }} oy · {{ wearPct }}% eskirgan<template v-if="A.monthly_dep && wearPct < 100"> · oyiga {{ money(A.monthly_dep) }} so'm</template></small>
            <small v-else>Sotib olingan sana kiritilmagan — eskirish hisoblanmaydi.</small></div>
          <dl class="dl">
            <div><dt>Soni</dt><dd>{{ A.qty }} dona</dd></div>
            <div><dt>Sotib olingan</dt><dd>{{ dmy(A.purchase_date) }}</dd></div>
            <div><dt>Yetkazib beruvchi</dt><dd>{{ A.supplier || '—' }}</dd></div>
            <div><dt>Seriya raqami</dt><dd>{{ A.serial_no || '—' }}</dd></div>
            <div><dt>Mas'ul</dt><dd>{{ A.responsible ?? 'biriktirilmagan' }}</dd></div>
            <div><dt>Filial</dt><dd>{{ A.branch?.name }}</dd></div>
          </dl>
          <p v-if="A.note" class="nt">{{ A.note }}</p>
        </section>
      </div>

      <section class="card">
        <div class="ch"><h2>Hujjatlar <small>chek, hisob-faktura, kafolat</small></h2><span style="flex: 1"></span>
          <UiButton v-if="can.manage" size="s" variant="secondary" @click="dc = { kind: 'receipt', title: '' }"><UiIcon name="paperclip" :size="14" /> Yuklash</UiButton></div>
        <p v-if="!A.docs.length" class="mut">Hujjat yuklanmagan. Kafolat ta'mirida chek va kafolat taloni so'raladi — shu yerda saqlang.</p>
        <div v-for="d in A.docs" :key="d.id" class="dr"><a :href="d.url" target="_blank" rel="noopener"><span>{{ DOCS[d.kind] }}</span><b>{{ d.title }}</b><small>{{ d.kind_label }} · {{ dmy(d.date) }}</small></a>
          <button v-if="can.manage" type="button" aria-label="Hujjatni o'chirish" @click="delDoc(d)"><UiIcon name="trash" :size="14" /></button></div>
      </section>

      <div class="g">
        <section class="card">
          <h2>Ta'mir tarixi <small>{{ A.repairs.length }}</small></h2>
          <p v-if="!A.repairs.length" class="mut">Ta'mirga berilmagan.</p>
          <div v-for="r in A.repairs" :key="r.id" class="hr"><span class="hn"><b>{{ r.problem }}</b><small>{{ dmy(r.opened_at) }}<template v-if="r.closed_at"> → {{ dmy(r.closed_at) }}</template> · {{ r.days }} kun<template v-if="r.vendor"> · {{ r.vendor }}</template><template v-if="r.note"> · {{ r.note }}</template></small></span>
            <span class="hv"><UiChip :tone="r.status === 'open' ? 'warn' : 'ok'">{{ r.status === 'open' ? "Ta'mirda" : 'Tuzatildi' }}</UiChip><small v-if="r.status !== 'open'">{{ r.cost ? money(r.cost) + " so'm" : 'bepul' }}</small></span></div>
        </section>
        <section class="card">
          <h2>Dalolatnomalarda</h2>
          <p v-if="!A.counts.length && !A.losses.length" class="mut">Hali sanalmagan.</p>
          <RouterLink v-for="c in A.counts" :key="c.count_id" :to="`/assets/count/${c.count_id}`" class="hr"><span class="hn"><b>№{{ c.number }} · {{ KIND[c.kind]?.short }}</b><small>{{ dmy(c.date) }}</small></span>
            <span class="hv"><b :class="{ d: c.found < c.expected }">{{ c.found }}/{{ c.expected }}</b><small v-if="c.broken" class="d">{{ c.broken }} singan</small></span></RouterLink>
          <div v-for="x in A.losses" :key="'l' + x.id" class="hr ls"><span class="hn"><b>{{ x.reason_label }} — {{ x.qty }} dona</b><small>{{ dmy(x.date) }} · javobgar: {{ x.responsible ?? '—' }}</small></span>
            <span class="hv"><b>{{ money(x.amount) }}</b><UiChip :tone="LSTATUS[x.status]?.tone">{{ x.status_label }}</UiChip></span></div>
        </section>
      </div>

      <footer v-if="can.manage && !gone" class="ft">
        <UiButton variant="ghost" @click="remove"><UiIcon name="trash" :size="14" /> Xato yozuvni o'chirish</UiButton><span style="flex: 1"></span>
        <UiButton variant="danger" @click="wo = { note: '' }">Hisobdan chiqarish</UiButton>
      </footer>
    </template>

    <AssetForm v-if="meta && A" :open="editing" :asset="A" :meta="meta" @close="editing = false" @saved="saved" />
    <AssetScan :open="scanning" @close="scanning = false" @found="(inv) => { scanning = false; router.push(`/assets/a/${encodeURIComponent(inv)}`) }" />

    <UiDrawer :open="!!rp" title="Ta'mirga berish" width="460px" no-guard @close="rp = null">
      <template v-if="rp">
        <p class="hint"><b>{{ A?.name }}</b> ({{ A?.inv_no }}) <template v-if="(A?.qty ?? 1) > 1">— bu yozuvda {{ A?.qty }} dona; ta'mirga 1 donasi beriladi, qolganlari ishlatilmoqda bo'lib qoladi.</template><template v-else>«Ta'mirda» holatiga o'tadi.</template> Tuzatilgach xarajati bilan yopasiz.</p>
        <UiInput v-model="rp.problem" label="Nima buzildi?" placeholder="Masalan: sovutmayapti, eshigi yopilmaydi" />
        <UiInput v-model="rp.vendor" label="Kim tuzatadi (usta, servis)" placeholder="ixtiyoriy" />
        <p v-if="A?.warranty_ok" class="hint ok">🛡️ Kafolat amal qilmoqda ({{ dmy(A.warranty_until) }} gacha) — servisga chek va kafolat talonini ko'rsating.</p>
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="rp = null">Bekor</UiButton><UiButton variant="brand" @click="sendRepair">Ta'mirga berish</UiButton></template>
    </UiDrawer>
    <UiDrawer :open="!!rc" title="Ta'mir yakunlandi" width="460px" no-guard @close="rc = null">
      <template v-if="rc">
        <p class="hint">{{ rc.problem }}</p>
        <UiInput v-model="rc.cost" type="number" label="Ta'mir xarajati" suffix="so'm" placeholder="kafolat bo'yicha bo'lsa — 0" />
        <UiInput v-model="rc.note" label="Nima qilindi" />
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="rc = null">Bekor</UiButton><UiButton variant="brand" @click="closeRepair">Yopish</UiButton></template>
    </UiDrawer>
    <UiDrawer :open="!!dc" title="Hujjat yuklash" width="460px" no-guard @close="dc = null">
      <template v-if="dc">
        <UiSelect v-model="dc.kind" label="Turi" :options="DOC_OPTS" />
        <UiInput v-model="dc.title" label="Nomi" placeholder="Masalan: Kafolat taloni №4512" />
        <label class="ub big" :class="{ wait: dcBusy }"><UiIcon name="upload" :size="18" /> {{ dcBusy ? 'Yuklanmoqda…' : 'Fayl yoki rasm tanlang' }}
          <input type="file" accept="image/*,.pdf,.doc,.docx,.xls,.xlsx" hidden @change="onDoc" /></label>
        <small class="mut2">PDF, rasm, Word yoki Excel — 20 MB gacha. Telefonda chekni shu yerda suratga olishingiz mumkin.</small>
      </template>
    </UiDrawer>
    <UiDrawer :open="!!wo" title="Hisobdan chiqarish" width="460px" no-guard @close="wo = null">
      <template v-if="wo && A">
        <p class="hint">Aktiv ro'yxatdan chiqadi, balans qiymati <b>{{ som(A.book_value) }}</b> «Yo'qotishlar»ga «hisobdan chiqarildi» deb yoziladi. Tarix saqlanadi.</p>
        <UiInput v-model="wo.note" label="Sababi" placeholder="Masalan: eskirgan, ta'mirga yaroqsiz" />
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="wo = null">Bekor</UiButton><UiButton variant="danger" @click="writeOff">Hisobdan chiqarish</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.ac { display: flex; flex-direction: column; gap: 14px; max-width: 64em; margin: 0 auto; width: 100%; font-size: var(--fs-b); }
.tp { display: flex; align-items: center; gap: 10px; justify-content: space-between; }
.back { display: inline-flex; align-items: center; gap: 4px; color: var(--ink-2); font-weight: 700; font-size: var(--fs-s); text-decoration: none; padding: 6px 0; }
.scn { display: inline-flex; align-items: center; gap: 6px; border: 0; background: transparent; color: var(--accent); font: inherit; font-weight: 700; font-size: var(--fs-s); cursor: pointer; padding: 6px 0; }
.hd { display: flex; gap: 12px; } .ht { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.inv { align-self: flex-start; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 800; font-size: var(--fs-s); padding: 3px 10px; border-radius: 8px; background: var(--surface-3); color: var(--ink-2); letter-spacing: .03em; }
.ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); line-height: 1.2; letter-spacing: -.02em; overflow-wrap: anywhere; }
.ht p { margin: 0; color: var(--muted); font-size: var(--fs-s); } .cs { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 4px; }
.ab { display: flex; gap: 8px; flex-wrap: wrap; }
.ub { display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 14px; border-radius: var(--radius); border: 1px solid var(--line); background: var(--surface); color: var(--ink); font-weight: 700; font-size: var(--fs-s); cursor: pointer; }
.ub.wait { opacity: .6; pointer-events: none; } .ub.big { justify-content: center; min-height: 64px; border-style: dashed; border-color: color-mix(in srgb, var(--accent) 55%, var(--line)); color: var(--accent); }
.g { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; align-items: start; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 6px 0 10px; min-width: 0; display: flex; flex-direction: column; }
.card h2 { margin: 0; padding: 12px 16px 8px; font-size: var(--fs-l); font-weight: 800; letter-spacing: -.01em; display: flex; gap: 8px; align-items: baseline; } .card h2 small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; }
.ch { display: flex; align-items: center; gap: 6px; padding-right: 12px; flex-wrap: wrap; }
.mut { margin: 0; padding: 4px 16px 8px; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; } .mut2 { color: var(--muted); font-size: var(--fs-s); }
.media { padding: 12px; gap: 12px; }
.ph { aspect-ratio: 4 / 3; border-radius: 14px; overflow: hidden; background: var(--surface-2); display: grid; place-items: center; } .ph img { width: 100%; height: 100%; object-fit: cover; }
.ph.empty { aspect-ratio: auto; height: 7em; } .ph.empty .np { font-size: 2.2em; } .np { font-size: 3.4em; display: flex; flex-direction: column; align-items: center; gap: 6px; } .np small { font-size: var(--fs-s); color: var(--muted); font-weight: 700; }
.qr { display: flex; gap: 12px; align-items: center; padding: 10px; border-radius: 14px; background: var(--surface-2); }
.qs { width: 7em; height: 7em; flex-shrink: 0; border-radius: 10px; overflow: hidden; background: #fff; padding: 4px; } .qs :deep(svg) { width: 100%; height: 100%; display: block; }
.qr div { display: flex; flex-direction: column; gap: 4px; min-width: 0; } .qr b { font-family: ui-monospace, Menlo, monospace; font-size: var(--fs-l); } .qr small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.vl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; padding: 0 16px; }
.vl div { padding: 12px; border-radius: 12px; background: var(--surface-2); display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.vl small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .vl b { font: 700 var(--fs-xl)/1.15 var(--font-display); overflow-wrap: anywhere; } .vl em { font-style: normal; font-size: var(--fs-xs); color: var(--muted); }
.vl .hl { background: var(--accent-tint); } .vl .hl b { color: var(--accent); }
.wr { padding: 12px 16px 4px; display: flex; flex-direction: column; gap: 6px; } .wr small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.wb { height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; } .wb i { display: block; height: 100%; background: var(--ok); border-radius: 4px; } .wb i.md { background: var(--warn); } .wb i.hi { background: var(--danger); }
.dl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 16px; margin: 8px 0 0; padding: 0 16px; }
.dl div { padding: 8px 0; border-top: 1px solid var(--line-2); min-width: 0; } .dl dt { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .dl dd { margin: 2px 0 0; font-weight: 700; overflow-wrap: anywhere; }
.nt { margin: 8px 16px 0; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); font-size: var(--fs-s); line-height: 1.5; white-space: pre-line; }
.dr { display: flex; align-items: center; gap: 8px; padding: 8px 16px; border-top: 1px solid var(--line-2); }
.dr a { flex: 1; min-width: 0; display: grid; grid-template-columns: 2em minmax(0, 1fr); grid-template-rows: auto auto; column-gap: 8px; text-decoration: none; color: var(--ink); }
.dr a span { grid-row: 1 / 3; font-size: 1.4em; align-self: center; } .dr a b { overflow-wrap: anywhere; } .dr a small { color: var(--muted); font-size: var(--fs-s); }
.dr button { width: 34px; height: 34px; border-radius: 9px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); display: grid; place-items: center; cursor: pointer; }
.hr { display: flex; align-items: center; gap: 10px; padding: 10px 16px; border-top: 1px solid var(--line-2); text-decoration: none; color: var(--ink); }
.hn { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .hn b { font-size: var(--fs-s); overflow-wrap: anywhere; } .hn small { color: var(--muted); font-size: var(--fs-xs); line-height: 1.4; }
.hv { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; flex-shrink: 0; } .hv small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; }
.d { color: var(--danger) !important; }
.ft { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); }
.hint { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); } .hint.ok { background: var(--info-tint); }
@media (max-width: 760px) { .g { grid-template-columns: minmax(0, 1fr); } .media { flex-direction: column; } }
</style>
