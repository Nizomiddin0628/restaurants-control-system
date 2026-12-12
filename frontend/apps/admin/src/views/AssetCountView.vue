<script setup lang="ts">
/**
 * Dalolatnoma: sanash → imzoga tayyor → ikki tomon elektron imzosi → imzolangan (o'zgarmaydi).
 * Sanash telefonga mos: har band uchun «Joyida» tugmasi yoki topilgan son, singanlar soni, izoh va rasm; QR skaner bilan bandni topish.
 * Imzo: tomon o'zi kiradi, to'liq ismini yozadi va rozilik belgisini qo'yadi — vaqt, ism va natija izi (sha256) saqlanadi.
 */
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, money, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { dmy, dmyHm } from '@/utils/dt'
import AssetScan from '@/components/assets/AssetScan.vue'
import { CSTATUS, KIND, LSTATUS, som } from '@/components/assets/as'
import { uploadWithProgress } from '@/components/training/upload'

const route = useRoute(), router = useRouter(), auth = useAuth()
const C = ref<any>(null)
const err = ref('')
const busy = ref(false)
async function load() { C.value = await api.get(`/assets/counts/${route.params.id}`) }
onMounted(async () => { try { await load() } catch (e: any) { err.value = e.detail ?? 'Dalolatnoma topilmadi' } })

const t = computed(() => C.value?.totals ?? {})
const edit = computed(() => !!C.value?.can_edit)
type F = 'all' | 'todo' | 'diff' | 'extra'
const filter = ref<F>('all')
const q = ref('')
const state = (i: any) => (i.found === null ? 'todo' : i.extra ? 'extra' : i.found < i.expected ? 'miss' : i.broken ? 'broken' : 'ok')
const shown = computed(() => {
  const s = q.value.trim().toLowerCase()
  return (C.value?.items_list ?? []).filter((i: any) => {
    if (filter.value === 'todo' && i.found !== null) return false
    if (filter.value === 'diff' && !['miss', 'broken'].includes(state(i))) return false
    if (filter.value === 'extra' && !i.extra) return false
    return !s || i.name.toLowerCase().includes(s) || (i.inv_no || '').toLowerCase().includes(s) || (i.location || '').toLowerCase().includes(s)
  })
})
const groups = computed(() => {
  const g: { name: string; items: any[] }[] = []
  for (const i of shown.value) { const n = i.extra ? "Ro'yxatda yo'q — joyida topildi" : i.category; let x = g.find(y => y.name === n); if (!x) g.push((x = { name: n, items: [] })); x.items.push(i) }
  return g
})
const left = computed(() => (t.value.items ?? 0) - (t.value.counted ?? 0))
const diffs = computed(() => (C.value?.items_list ?? []).filter((i: any) => ['miss', 'broken', 'extra'].includes(state(i))))

// ---------- sanash
const timers: Record<number, number> = {}
function patch(i: any, body: any, wait = 0) {
  window.clearTimeout(timers[i.id])
  timers[i.id] = window.setTimeout(async () => {
    try { const r = await api.patch<any>(`/assets/counts/items/${i.id}`, body); Object.assign(i, { found: r.item.found, broken: r.item.broken, note: r.item.note }); C.value.totals = r.totals }
    catch (e: any) { toast(e.detail ?? 'Xato', 'danger'); load() }
  }, wait)
}
function allHere(i: any) { i.found = i.expected; i.broken = 0; patch(i, { found_qty: i.expected, broken_qty: 0 }) }
function step(i: any, d: number) { i.found = Math.max(0, (i.found ?? i.expected) + d); if (i.broken > i.found) i.broken = i.found; patch(i, { found_qty: i.found, broken_qty: i.broken }, 450) }
function setFound(i: any, v: string) { const n = Math.max(0, parseInt(v, 10) || 0); i.found = n; if (i.broken > n) i.broken = n; patch(i, { found_qty: n, broken_qty: i.broken }, 450) }
function stepBroken(i: any, d: number) { const f = i.found ?? i.expected; i.found = f; i.broken = Math.min(f, Math.max(0, (i.broken ?? 0) + d)); patch(i, { found_qty: f, broken_qty: i.broken }, 450) }
function saveNote(i: any) { patch(i, { note: i.note ?? '' }) }
function clear(i: any) { i.found = null; i.broken = 0; patch(i, { clear: true }) }
const upId = ref<number | null>(null)
async function photo(i: any, e: Event) {
  const input = e.target as HTMLInputElement, f = input.files?.[0]; if (!f) return
  upId.value = i.id
  try { i.photo = (await uploadWithProgress<{ photo: string }>(`/assets/counts/items/${i.id}/photo`, f)).photo } catch (er: any) { toast(er.detail ?? 'Yuklab bo\'lmadi', 'danger') }
  finally { upId.value = null; input.value = '' }
}
async function fill() {
  if (!confirm(`Sanalmagan ${left.value} ta band «hammasi joyida» deb belgilansinmi? Faqat haqiqatan sanab chiqqan bo'lsangiz bosing.`)) return
  try { await api.post(`/assets/counts/${C.value.id}/fill`); await load(); toast('Belgilandi') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function ready() {
  busy.value = true
  try { C.value = await api.post(`/assets/counts/${C.value.id}/ready`); toast('Imzoga tayyor — tomonlarga xabar yuborildi'); window.scrollTo({ top: 0 }) }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function reopen() {
  if (!confirm('Dalolatnoma qayta sanashga qaytarilsinmi? Qo\'yilgan imzolar bekor bo\'ladi.')) return
  try { C.value = await api.post(`/assets/counts/${C.value.id}/reopen`); toast('Qayta sanash ochildi') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function cancel() {
  if (!confirm('Dalolatnoma bekor qilinsinmi? Sanash natijalari saqlanmaydi.')) return
  try { await api.post(`/assets/counts/${C.value.id}/cancel`); toast('Bekor qilindi'); router.replace('/assets?tab=acts') } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}

// ortiqcha buyum
const ex = ref<any>(null)
const cats = ref<any[]>([])
async function openExtra() {
  if (!cats.value.length) { try { cats.value = (await api.get<any>('/assets/meta')).categories } catch { /* toifasiz ham bo'ladi */ } }
  ex.value = { name: '', category_id: cats.value.find(c => c.code === 'BOS')?.id ?? '', qty: 1, unit_value: '', location: '', note: '' }
}
async function saveExtra() {
  try { await api.post(`/assets/counts/${C.value.id}/extra`, { ...ex.value, category_id: ex.value.category_id ? Number(ex.value.category_id) : null, qty: Number(ex.value.qty) || 0, unit_value: Number(ex.value.unit_value) || 0 }); ex.value = null; await load(); toast("Qo'shildi — imzodan keyin aktivlar ro'yxatiga tushadi") }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function delExtra(i: any) { try { await api.del(`/assets/counts/items/${i.id}`); await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }

// QR bilan topish
const scanning = ref(false)
const hl = ref<number | null>(null)
async function onScan(inv: string) {
  scanning.value = false
  const i = (C.value?.items_list ?? []).find((x: any) => (x.inv_no || '').toUpperCase() === inv)
  if (!i) { toast(`«${inv}» bu dalolatnomada yo'q — boshqa filialniki bo'lishi mumkin`, 'info'); return }
  filter.value = 'all'; q.value = ''
  await nextTick()
  hl.value = i.id
  document.getElementById(`it-${i.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  window.setTimeout(() => { hl.value = null }, 2500)
}

// ---------- imzo
const sig = ref({ name: '', agree: false })
const myName = computed(() => auth.me?.full_name || auth.me?.phone || '')
const agreeText = computed(() => {
  const c = C.value; if (!c?.my_side) return ''
  if (c.my_side === 'to') return c.kind === 'inventory' ? "Sanash natijasini tasdiqlayman. Aniqlangan kamomad va shikast mening nomimga yozilishini bilaman." : "Ro'yxatdagi aktivlarni sanab, yuqorida ko'rsatilgan miqdor va holatda qabul qildim. Endi ular uchun men mas'ulman."
  if (c.kind === 'takeover') return "Natija bilan tanishdim va aktivlarni topshirdim. Aniqlangan kamomad va shikast mening nomimga yozilishini bilaman."
  return c.kind === 'handover' ? "Ro'yxatdagi aktivlarni yuqorida ko'rsatilgan miqdorda topshirdim." : 'Sanash natijasini tasdiqlayman.'
})
async function sign() {
  busy.value = true
  try {
    C.value = await api.post(`/assets/counts/${C.value.id}/sign`, sig.value)
    toast(C.value.status === 'signed' ? 'Dalolatnoma imzolandi va yakunlandi' : "Imzoingiz qo'yildi — ikkinchi tomon imzosi kutilmoqda"); sig.value = { name: '', agree: false }
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
const ab = ref<any>(null)
async function signAbsent() {
  try { C.value = await api.post(`/assets/counts/${C.value.id}/sign-absent`, ab.value); ab.value = null; toast(C.value.status === 'signed' ? 'Dalolatnoma yakunlandi' : 'Tasdiqlandi') }
  catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const sides = computed(() => {
  const c = C.value; if (!c) return []
  const fromRole = c.kind === 'takeover' ? 'Topshiruvchi (eski direktor)' : c.kind === 'handover' ? 'Topshiruvchi (brend egasi)' : 'Sanashni o\'tkazgan rahbar'
  const toRole = c.kind === 'inventory' ? 'Filial direktori (mas\'ul)' : 'Qabul qiluvchi (direktor)'
  const out = [{ key: 'to', role: toRole, name: c.to, signed: c.to_signed, sname: c.to_sign_name, at: c.to_signed_at, absent: '' }]
  if (c.from_needed) out.unshift({ key: 'from', role: fromRole, name: c.from, signed: c.from_signed, sname: c.from_sign_name, at: c.from_signed_at, absent: c.from_absent })
  return out
})
const printAct = () => window.open(router.resolve({ path: `/print/act/${C.value.id}` }).href, '_blank')
</script>

<template>
  <div class="cv">
    <RouterLink to="/assets?tab=acts" class="back"><UiIcon name="chevron" :size="16" style="transform: rotate(90deg)" /> Dalolatnomalar</RouterLink>
    <UiEmpty v-if="err" :title="err" text="Havolani tekshiring yoki rahbaringizdan so'rang." />

    <template v-else-if="C">
      <header class="hd">
        <span class="ki">{{ KIND[C.kind]?.icon }}</span>
        <div class="ht"><h1>Dalolatnoma №{{ C.number }}</h1>
          <p>{{ KIND[C.kind]?.label }} · {{ C.branch.name }} · {{ dmy(C.date) }}</p></div>
        <UiChip :tone="CSTATUS[C.status]?.tone">{{ CSTATUS[C.status]?.label }}</UiChip>
      </header>

      <section class="pt">
        <div v-for="(s, i) in sides" :key="s.key" class="pc" :class="{ ok: s.signed, me: C.my_side === s.key }">
          <small>{{ s.role }}</small><b>{{ s.name ?? '—' }}</b>
          <em v-if="s.signed && s.absent" class="ab">imzolamadi: {{ s.absent }}</em>
          <em v-else-if="s.signed">✓ imzoladi · {{ dmyHm(s.at) }}</em>
          <em v-else-if="C.status === 'counting'">sanashdan keyin imzolaydi</em>
          <em v-else class="w">imzo kutilmoqda{{ C.my_side === s.key ? ' — siz' : '' }}</em>
          <span v-if="i < sides.length - 1" class="arr" aria-hidden="true">→</span>
        </div>
      </section>
      <p v-if="C.note" class="note">{{ C.note }}</p>

      <!-- ============ SANASH ============ -->
      <template v-if="C.status === 'counting'">
        <div class="prog">
          <div class="bar"><i :style="{ width: (t.items ? (100 * t.counted) / t.items : 0) + '%' }"></i></div>
          <span><b>{{ t.counted }}/{{ t.items }}</b> band sanaldi</span>
          <span v-if="t.missing_qty" class="bad">kamomad {{ t.missing_qty }} dona</span>
          <span v-if="t.broken_qty" class="wr">singan {{ t.broken_qty }}</span>
          <button type="button" class="qrb" @click="scanning = true"><UiIcon name="camera" :size="15" /> QR</button>
        </div>
        <p v-if="!edit" class="note">Bu dalolatnomada siz faqat ko'ra olasiz — sanashni direktor yoki mas'ul xodim o'tkazadi.</p>
        <div class="fl">
          <label class="sr"><UiIcon name="search" :size="15" /><input v-model="q" type="search" placeholder="Nomi, inventar raqami, joyi" aria-label="Qidirish" /></label>
          <div class="ch" role="group" aria-label="Filtr">
            <button v-for="f in ([['all', 'Hammasi'], ['todo', `Sanalmagan ${left}`], ['diff', 'Farqli'], ['extra', 'Ortiqcha']] as const)" :key="f[0]" type="button" :class="{ on: filter === f[0] }" @click="filter = f[0]">{{ f[1] }}</button>
          </div>
        </div>

        <section v-for="g in groups" :key="g.name" class="sec">
          <h2>{{ g.name }} <small>{{ g.items.filter(x => x.found !== null).length }}/{{ g.items.length }}</small></h2>
          <article v-for="i in g.items" :id="`it-${i.id}`" :key="i.id" class="it" :class="[state(i), { hl: hl === i.id }]">
            <div class="ih"><span class="in"><b>{{ i.name }}</b><small><template v-if="i.inv_no">{{ i.inv_no }} · </template>{{ i.location || 'joyi ko\'rsatilmagan' }} · {{ money(i.unit_value) }} so'm</small></span>
              <span class="ex"><small>{{ i.extra ? 'topildi' : 'kutilgan' }}</small><b>{{ i.extra ? i.found : i.expected }}</b></span></div>
            <div v-if="edit && !i.extra" class="ctl">
              <button type="button" class="here" :class="{ on: i.found === i.expected && !i.broken }" @click="allHere(i)"><UiIcon name="check" :size="16" /> Hammasi joyida</button>
              <div class="stp" :aria-label="`${i.name} — topilgan soni`"><button type="button" aria-label="Kamaytirish" @click="step(i, -1)">−</button>
                <input :value="i.found ?? ''" inputmode="numeric" :placeholder="String(i.expected)" aria-label="Topilgan soni" @change="setFound(i, ($event.target as HTMLInputElement).value)" />
                <button type="button" aria-label="Ko'paytirish" @click="step(i, 1)">+</button></div>
              <div class="stp sm" aria-label="Singanlar soni"><span>singan</span><button type="button" aria-label="Kamaytirish" @click="stepBroken(i, -1)">−</button><b>{{ i.broken }}</b><button type="button" aria-label="Ko'paytirish" @click="stepBroken(i, 1)">+</button></div>
            </div>
            <div v-if="edit && (state(i) === 'miss' || state(i) === 'broken' || i.note)" class="ev">
              <input v-model="i.note" class="nt" maxlength="300" placeholder="Izoh: nima bo'lgan? (masalan: 2 tasi singan, 1 tasi yo'q)" aria-label="Izoh" @blur="saveNote(i)" />
              <label class="up" :class="{ wait: upId === i.id }"><UiIcon name="camera" :size="15" /> {{ i.photo ? 'Rasm bor' : 'Rasm' }}<input type="file" accept="image/*" capture="environment" hidden @change="photo(i, $event)" /></label>
            </div>
            <div v-if="state(i) === 'miss'" class="df bad">Kamomad: {{ i.expected - i.found }} dona</div>
            <div v-if="edit && (i.found !== null || i.extra)" class="ra">
              <button v-if="i.extra" type="button" class="lnk" @click="delExtra(i)">O'chirish</button>
              <button v-else type="button" class="lnk" @click="clear(i)">Belgini olib tashlash</button>
            </div>
          </article>
        </section>
        <UiEmpty v-if="!groups.length" title="Bu filtrda band yo'q" />

        <div v-if="edit" class="ext">
          <UiButton variant="secondary" @click="openExtra"><UiIcon name="plus" :size="14" /> Ro'yxatda yo'q buyum topildi</UiButton>
          <UiButton v-if="left" variant="ghost" @click="fill">Qolgan {{ left }} tasi joyida</UiButton>
          <UiButton v-if="C.can_manage" variant="ghost" @click="cancel">Dalolatnomani bekor qilish</UiButton>
        </div>
        <footer v-if="edit" class="ft">
          <span class="fp">{{ left ? `${left} ta band hali sanalmagan` : 'Hamma band sanaldi — natijani tekshirib, imzoga yuboring' }}</span>
          <UiButton class="main" variant="brand" :loading="busy" :disabled="left > 0" @click="ready">{{ left ? `Yana ${left} ta band qoldi` : 'Imzoga yuborish' }}</UiButton>
        </footer>
      </template>

      <!-- ============ NATIJA, IMZO ============ -->
      <template v-else>
        <section class="res">
          <div><small>Sanaldi</small><b>{{ money(t.found) }}</b><em>dona, {{ t.items }} band · {{ som(t.value) }}</em></div>
          <div :class="{ bad: t.missing_qty }"><small>Kamomad</small><b>{{ t.missing_qty }}</b><em>{{ t.missing_qty ? som(t.missing_amount) : 'yo\'q' }}</em></div>
          <div :class="{ wr: t.broken_qty }"><small>Shikast</small><b>{{ t.broken_qty }}</b><em>{{ t.broken_qty ? som(t.broken_amount) : 'yo\'q' }}</em></div>
          <div><small>Ortiqcha topildi</small><b>{{ t.extra_qty }}</b><em>{{ t.extra_qty ? 'aktivlarga qo\'shiladi' : 'yo\'q' }}</em></div>
        </section>

        <section v-if="diffs.length" class="card">
          <h2>Farqlar <small>{{ diffs.length }} band</small></h2>
          <div v-for="i in diffs" :key="i.id" class="dr" :class="state(i)">
            <span class="dn"><b>{{ i.name }}</b><small>{{ i.inv_no }} · {{ i.location }}<template v-if="i.note"> · {{ i.note }}</template></small></span>
            <span class="dv"><template v-if="i.extra">+{{ i.found }} topildi</template><template v-else>{{ i.found }}/{{ i.expected }}<template v-if="i.broken"> · {{ i.broken }} singan</template></template></span>
            <a v-if="i.photo" :href="i.photo" target="_blank" rel="noopener" class="pv"><img :src="i.photo" alt="Rasm" /></a>
          </div>
        </section>
        <p v-else class="okm"><UiIcon name="check" :size="16" /> Hamma aktiv joyida — kamomad ham, shikast ham yo'q.</p>

        <!-- imzo -->
        <section v-if="C.status === 'review'" class="sg">
          <template v-if="C.my_side">
            <h2>Imzoyingiz</h2>
            <p class="agr">{{ agreeText }}</p>
            <UiInput v-model="sig.name" label="To'liq ismingiz (profildagidek)" :placeholder="myName" />
            <label class="cb"><input v-model="sig.agree" type="checkbox" /> Natija bilan tanishdim va tasdiqlayman</label>
            <div class="sb"><UiButton variant="brand" :loading="busy" :disabled="!sig.agree || !sig.name.trim()" @click="sign">Elektron imzo qo'yish</UiButton></div>
            <small class="mut2">Imzo vaqti, ismingiz va natija izi saqlanadi. Imzodan keyin dalolatnoma o'zgarmaydi.</small>
          </template>
          <p v-else class="mut2">Tomonlar imzosi kutilmoqda. Ular panelga kirganda dalolatnoma «Imzoyingiz kutilmoqda» deb chiqadi va Telegram'ga xabar boradi.</p>
          <div class="sb">
            <UiButton v-if="C.can_absent" variant="ghost" @click="ab = { reason: '' }">Eski direktor imzolay olmaydimi?</UiButton>
            <UiButton v-if="C.can_manage || C.my_side" variant="ghost" @click="reopen">Qayta sanash</UiButton>
            <UiButton v-if="C.can_manage" variant="ghost" @click="cancel">Bekor qilish</UiButton>
          </div>
        </section>

        <section v-if="C.status === 'signed'" class="card done">
          <h2>✓ Dalolatnoma yakunlangan</h2>
          <p class="hs">Elektron imzo izi (sha256): <code>{{ C.sign_hash }}</code>
            <UiChip :tone="C.hash_ok ? 'ok' : 'danger'">{{ C.hash_ok ? 'natija o\'zgarmagan' : 'natija mos emas!' }}</UiChip></p>
          <div v-if="C.losses.length" class="ls"><b>«Yo'qotishlar»ga yozildi:</b>
            <div v-for="x in C.losses" :key="x.id" class="lr"><span>{{ x.name }} — {{ x.qty }} dona, {{ x.reason_label.toLowerCase() }}</span><span>{{ money(x.amount) }} so'm · {{ x.responsible }}</span>
              <UiChip :tone="LSTATUS[x.status]?.tone">{{ x.status_label }}</UiChip></div></div>
          <div class="sb"><UiButton variant="secondary" @click="printAct"><UiIcon name="doc" :size="15" /> Chop etish / PDF</UiButton></div>
        </section>

        <details class="all"><summary>To'liq ro'yxat ({{ C.items_list.length }} band)</summary>
          <div v-for="i in C.items_list" :key="i.id" class="dr" :class="state(i)"><span class="dn"><b>{{ i.name }}</b><small>{{ i.inv_no }} · {{ i.category }}</small></span>
            <span class="dv">{{ i.found }}/{{ i.expected }}</span></div>
        </details>
      </template>
    </template>

    <AssetScan :open="scanning" title="Bandni QR bilan topish" @close="scanning = false" @found="onScan" />
    <UiDrawer :open="!!ex" title="Ro'yxatda yo'q buyum" width="480px" no-guard @close="ex = null">
      <template v-if="ex">
        <p class="hint">Joyida bor, lekin hisobda yo'q buyum (masalan, avval kiritilmagan). Imzodan keyin aktivlar ro'yxatiga yangi inventar raqami bilan qo'shiladi.</p>
        <UiInput v-model="ex.name" label="Nomi" />
        <div class="g2"><UiSelect v-model="ex.category_id" label="Toifa" :options="cats.map((c: any) => ({ value: c.id, label: `${c.icon} ${c.name}` }))" /><UiInput v-model="ex.qty" type="number" label="Soni" /></div>
        <div class="g2"><UiInput v-model="ex.unit_value" type="number" label="Taxminiy narxi (bittasi)" suffix="so'm" /><UiInput v-model="ex.location" label="Joyi" /></div>
        <UiInput v-model="ex.note" label="Izoh" />
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="ex = null">Bekor</UiButton><UiButton variant="brand" @click="saveExtra">Qo'shish</UiButton></template>
    </UiDrawer>
    <UiDrawer :open="!!ab" title="Eski direktor imzolay olmaydi" width="480px" no-guard @close="ab = null">
      <template v-if="ab">
        <p class="hint">Masalan, ishdan ketgan yoki aloqaga chiqmayapti. Siz sababini yozib tasdiqlaysiz — dalolatnomada «imzolamadi» deb aniq ko'rinadi, kamomad baribir uning nomiga yoziladi.</p>
        <UiInput v-model="ab.reason" label="Sababi" placeholder="Masalan: 15.10 da ishdan ketgan, telefoni o'chiq" />
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="ab = null">Bekor</UiButton><UiButton variant="brand" :disabled="(ab?.reason ?? '').trim().length < 5" @click="signAbsent">Tasdiqlash</UiButton></template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.cv { display: flex; flex-direction: column; gap: 14px; max-width: 60em; margin: 0 auto; width: 100%; font-size: var(--fs-b); }
.back { display: inline-flex; align-items: center; gap: 4px; color: var(--ink-2); font-weight: 700; font-size: var(--fs-s); text-decoration: none; padding: 6px 0; align-self: flex-start; }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; } .ki { font-size: 2em; line-height: 1; }
.ht { flex: 1 1 200px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); line-height: 1.2; letter-spacing: -.02em; } .ht p { margin: 3px 0 0; color: var(--muted); font-size: var(--fs-s); }
.pt { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15em), 1fr)); gap: 10px; }
.pc { position: relative; display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); min-width: 0; }
.pc.ok { border-color: color-mix(in srgb, var(--ok) 45%, var(--line)); } .pc.me { box-shadow: 0 0 0 3px var(--accent-tint); border-color: var(--accent); }
.pc small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .pc b { font-size: var(--fs-l); overflow-wrap: anywhere; }
.pc em { font-style: normal; font-size: var(--fs-s); color: var(--ok); font-weight: 700; } .pc em.w { color: var(--warn-ink); } .pc em.ab { color: var(--danger); }
.pc:not(.ok) em:not(.w):not(.ab) { color: var(--muted); }
.arr { position: absolute; right: -10px; top: 50%; transform: translateY(-50%); width: 20px; height: 20px; border-radius: 50%; background: var(--surface-3); display: grid; place-items: center; font-size: 12px; z-index: 1; color: var(--ink-2); }
.note { margin: 0; padding: 10px 14px; border-radius: 12px; background: var(--surface-2); color: var(--ink-2); font-size: var(--fs-s); line-height: 1.45; }
.prog { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: var(--fs-s); color: var(--muted); padding: 10px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); position: sticky; top: 8px; z-index: 3; box-shadow: var(--shadow-s); }
.prog .bar { flex: 1 1 120px; height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; } .prog .bar i { display: block; height: 100%; background: var(--grad); transition: width .3s; }
.prog b { color: var(--ink); } .bad { color: var(--danger); font-weight: 800; } .wr { color: var(--warn-ink); font-weight: 800; }
.qrb { display: inline-flex; align-items: center; gap: 5px; min-height: 36px; padding: 0 12px; border-radius: 99px; border: 1px solid var(--accent); background: var(--accent-tint); color: var(--accent); font: inherit; font-weight: 800; cursor: pointer; }
.fl { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.sr { flex: 1 1 220px; display: flex; align-items: center; gap: 8px; padding: 0 12px; min-height: 40px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--muted); }
.sr:focus-within { border-color: var(--accent); } .sr input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; font: inherit; color: var(--ink); }
.ch { display: flex; gap: 4px; flex-wrap: wrap; } .ch button { min-height: 36px; padding: 0 12px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; white-space: nowrap; }
.ch button.on { background: var(--ink); border-color: var(--ink); color: var(--surface); }
.sec { display: flex; flex-direction: column; gap: 8px; } .sec h2 { margin: 6px 0 0; font-size: var(--fs-l); font-weight: 800; display: flex; gap: 8px; align-items: baseline; } .sec h2 small { font-size: var(--fs-s); color: var(--muted); }
.it { display: flex; flex-direction: column; gap: 10px; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); transition: box-shadow .3s; }
.it.ok { border-color: color-mix(in srgb, var(--ok) 45%, var(--line)); } .it.miss { border-color: color-mix(in srgb, var(--danger) 45%, var(--line)); } .it.broken { border-color: color-mix(in srgb, var(--warn) 45%, var(--line)); } .it.extra { border-color: color-mix(in srgb, var(--info) 45%, var(--line)); }
.it.hl { box-shadow: 0 0 0 4px var(--accent-tint), var(--shadow-s); border-color: var(--accent); }
.ih { display: flex; gap: 10px; align-items: flex-start; } .in { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .in b { overflow-wrap: anywhere; } .in small { color: var(--muted); font-size: var(--fs-xs); line-height: 1.4; }
.ex { display: flex; flex-direction: column; align-items: flex-end; flex-shrink: 0; } .ex small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .ex b { font: 700 var(--fs-xl)/1 var(--font-display); }
.ctl { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.here { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 14px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface-2); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 800; cursor: pointer; flex: 1 1 10em; max-width: 22em; justify-content: center; }
.here.on { background: var(--ok); border-color: var(--ok); color: #fff; }
.stp { display: inline-flex; align-items: center; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; background: var(--surface); min-height: 44px; }
.stp button { width: 44px; height: 44px; border: 0; background: var(--surface-2); color: var(--ink); font: inherit; font-size: 1.25em; font-weight: 700; cursor: pointer; }
.stp input { width: 4em; height: 44px; border: 0; text-align: center; font: inherit; font-weight: 800; font-size: var(--fs-l); background: transparent; color: var(--ink); }
.stp input:focus { outline: 0; background: var(--accent-tint); }
.stp.sm { min-height: 38px; } .stp.sm span { padding: 0 8px; font-size: var(--fs-xs); color: var(--muted); font-weight: 700; } .stp.sm button { width: 36px; height: 38px; font-size: 1.05em; } .stp.sm b { min-width: 2em; text-align: center; }
.ev { display: flex; gap: 8px; flex-wrap: wrap; } .nt { flex: 1 1 14em; min-width: 0; min-height: 40px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); padding: 0 12px; font: inherit; font-size: var(--fs-s); }
.nt:focus { outline: 0; border-color: var(--accent); }
.up { display: inline-flex; align-items: center; gap: 5px; min-height: 40px; padding: 0 12px; border-radius: var(--radius); border: 1px dashed color-mix(in srgb, var(--accent) 55%, var(--line)); color: var(--accent); font-size: var(--fs-s); font-weight: 700; cursor: pointer; } .up.wait { opacity: .6; pointer-events: none; }
.df { font-size: var(--fs-s); }
.ra { display: flex; justify-content: flex-end; } .lnk { border: 0; background: transparent; color: var(--muted); font: inherit; font-size: var(--fs-xs); font-weight: 700; cursor: pointer; text-decoration: underline; padding: 0; }
.ft { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 12px 14px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); position: sticky; bottom: 8px; z-index: 3; box-shadow: var(--shadow-m, var(--shadow-s)); }
.ext { display: flex; gap: 8px; flex-wrap: wrap; } .fp { flex: 1; min-width: 0; color: var(--muted); font-size: var(--fs-s); font-weight: 600; }
.res { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10em), 1fr)); gap: 10px; }
.res div { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); min-width: 0; }
.res small { font-size: var(--fs-xs); color: var(--muted); font-weight: 800; text-transform: uppercase; letter-spacing: .04em; } .res b { font: 700 var(--fs-2xl)/1.1 var(--font-display); } .res em { font-style: normal; font-size: var(--fs-s); color: var(--muted); }
.res .bad b { color: var(--danger); } .res .wr b { color: var(--warn-ink); }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); padding: 6px 0 10px; display: flex; flex-direction: column; }
.card h2 { margin: 0; padding: 12px 16px 6px; font-size: var(--fs-l); font-weight: 800; display: flex; gap: 8px; align-items: baseline; } .card h2 small { font-size: var(--fs-s); color: var(--muted); }
.card.done { border-color: color-mix(in srgb, var(--ok) 40%, var(--line)); } .card.done h2 { color: var(--ok); }
.dr { display: flex; align-items: center; gap: 10px; padding: 9px 16px; border-top: 1px solid var(--line-2); }
.dn { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; } .dn b { font-size: var(--fs-s); overflow-wrap: anywhere; } .dn small { color: var(--muted); font-size: var(--fs-xs); }
.dv { font-weight: 800; font-size: var(--fs-s); white-space: nowrap; } .dr.miss .dv { color: var(--danger); } .dr.broken .dv { color: var(--warn-ink); } .dr.extra .dv { color: var(--info); }
.pv { width: 2.6em; height: 2.6em; border-radius: 8px; overflow: hidden; flex-shrink: 0; } .pv img { width: 100%; height: 100%; object-fit: cover; }
.okm { margin: 0; display: flex; gap: 8px; align-items: center; padding: 12px 14px; border-radius: 12px; background: var(--ok-tint); color: var(--ok); font-weight: 700; font-size: var(--fs-s); }
.sg { display: flex; flex-direction: column; gap: 10px; padding: 16px; border-radius: var(--radius-l); background: var(--surface); border: 2px solid var(--accent); box-shadow: var(--shadow-s); }
.sg h2 { margin: 0; font-size: var(--fs-l); } .agr { margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--accent-tint); line-height: 1.5; font-size: var(--fs-s); }
.cb { display: flex; gap: 8px; align-items: center; font-weight: 700; font-size: var(--fs-s); cursor: pointer; } .cb input { width: 20px; height: 20px; accent-color: var(--accent); }
.sb { display: flex; gap: 8px; flex-wrap: wrap; } .mut2 { color: var(--muted); font-size: var(--fs-s); margin: 0; line-height: 1.45; }
.hs { margin: 0; padding: 0 16px 8px; font-size: var(--fs-s); color: var(--ink-2); display: flex; flex-wrap: wrap; gap: 6px; align-items: center; } .hs code { font-size: var(--fs-xs); overflow-wrap: anywhere; background: var(--surface-2); padding: 2px 6px; border-radius: 6px; }
.ls { padding: 6px 16px; display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-s); }
.lr { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; padding: 8px 10px; border-radius: 10px; background: var(--surface-2); } .lr span:first-child { flex: 1 1 12em; font-weight: 700; } .lr span:nth-child(2) { color: var(--ink-2); }
.card .sb { padding: 8px 16px 0; }
.all { border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); overflow: hidden; } .all summary { padding: 12px 16px; cursor: pointer; font-weight: 700; font-size: var(--fs-s); color: var(--ink-2); }
.hint { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); }
.g2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11em), 1fr)); gap: 10px; }
@media (max-width: 600px) {
  .arr { display: none; } .stp input { width: 3.2em; }
  .ft { bottom: calc(76px + env(safe-area-inset-bottom)); padding: 8px; } .fp { display: none; } .ft :deep(.main) { flex: 1 1 100%; }
  .ext :deep(.ui-btn) { flex: 1 1 100%; }
}
</style>
