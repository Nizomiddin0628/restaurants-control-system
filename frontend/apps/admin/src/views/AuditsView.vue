<script setup lang="ts">
/**
 * Audit va reyting: restoran standartlar bo'yicha ishlayaptimi.
 *   • Filiallar reytingi — oxirgi audit bali, oldingisiga nisbatan o'zgarish, buzilishlar darajalar bo'yicha.
 *   • Auditlar ro'yxati — jarayondagi va yakunlanganlar.
 *   • Shablonlar — tekshiruv bandlari (bo'lim, mezonlar, daraja, standart); tayyor «Filial auditi» shabloni bor.
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '@restopos/api'
import { UiButton, UiDrawer, UiEmpty, UiIcon, UiInput, UiSelect, toast } from '@restopos/ui'
import { useAuth } from '@/stores/auth'
import { fmtDate } from '@/components/training/upload'

const router = useRouter(), auth = useAuth()
const H = ref<any>(null)
const stds = ref<{ id: number; title: string }[]>([])
async function load() { H.value = await api.get('/audits/home') }
onMounted(async () => {
  await load()
  if (H.value.can.manage && auth.hasModule('training')) {
    try { stds.value = (await api.get<any>('/training/kb')).articles.filter((a: any) => !a.is_draft).map((a: any) => ({ id: a.id, title: a.title })) } catch { /* bilimlar bazasisiz ham ishlaydi */ }
  }
})
const can = computed(() => H.value?.can ?? {})
const tone = (s: number) => (s >= 90 ? 'ok' : s >= 70 ? 'mid' : 'low')
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }

// ---------- yangi audit
const st = ref<any>(null)
const starting = ref(false)
function openStart(branchId?: number) {
  if (!H.value.forms.length) { toast('Avval audit shablonini qo\'shing', 'info'); return }
  st.value = { form_id: H.value.forms[0].id, branch_id: branchId ?? H.value.branches[0]?.id ?? '', date: today() }
}
async function start() {
  starting.value = true
  try {
    const r = await api.post<{ id: number }>('/audits/start', { form_id: Number(st.value.form_id), branch_id: st.value.branch_id ? Number(st.value.branch_id) : null, date: st.value.date || null })
    router.push(`/checks/${r.id}`)
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { starting.value = false }
}

// ---------- shablonlar
const form = ref<any>(null)
const saving = ref(false)
const sections = computed<string[]>(() => [...new Set<string>((form.value?.checks ?? []).map((c: any) => c.section).filter(Boolean))])
async function addDefault() { try { await api.post('/audits/forms/default'); toast('Tayyor shablon qo\'shildi — bandlarini o\'zingizga moslab oling'); await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } }
async function editForm(f?: any) {
  form.value = f ? await api.get(`/audits/forms/${f.id}`) : { name: '', description: '', checks: [{ section: '', title: '', criteria: '', level: 1, standard_id: null }] }
}
function addCheck(i?: number) {
  const prev = form.value.checks[i ?? form.value.checks.length - 1]
  form.value.checks.splice(i === undefined ? form.value.checks.length : i + 1, 0, { section: prev?.section ?? '', title: '', criteria: '', level: 1, standard_id: null })
}
function move(i: number, d: number) { const a = form.value.checks, j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]] }
async function saveForm() {
  const f = form.value
  if (!f.name.trim()) { toast('Shablon nomini yozing', 'danger'); return }
  if (!f.checks.some((c: any) => c.title.trim())) { toast('Kamida bitta tekshiruv bandini yozing', 'danger'); return }
  saving.value = true
  try {
    const data = { name: f.name, description: f.description, checks: f.checks.filter((c: any) => c.title.trim()).map((c: any) => ({ ...c, standard_id: c.standard_id ? Number(c.standard_id) : null })) }
    if (f.id) await api.put(`/audits/forms/${f.id}`, data); else await api.post('/audits/forms', data)
    toast('Shablon saqlandi'); form.value = null; await load()
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { saving.value = false }
}
async function removeForm() {
  if (!confirm(`«${form.value.name}» shabloni o'chirilsinmi? O'tkazilgan auditlar hisoboti saqlanadi.`)) return
  try { await api.del(`/audits/forms/${form.value.id}`); toast("O'chirildi"); form.value = null; await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
const stdOpts = computed(() => [{ value: '', label: '— bog\'lanmagan —' }, ...stds.value.map(s => ({ value: s.id, label: s.title }))])
</script>

<template>
  <div v-if="H" class="au">
    <header class="hd">
      <div class="ht"><h1>Audit va reyting</h1><p>Filiallar standartlar bo'yicha ishlayaptimi: auditor tekshiradi, buzilishni foto bilan qayd etadi, ball chiqadi.</p></div>
      <UiButton v-if="can.run" variant="brand" @click="openStart()"><UiIcon name="plus" :size="15" /> Yangi audit</UiButton>
    </header>

    <UiEmpty v-if="!H.forms.length && !H.audits.length" title="Hali audit o'tkazilmagan"
      :text="can.manage ? 'Avval shablon kerak: nimalar tekshirilishi ro\'yxati. Tayyor «Filial auditi» shablonidan boshlang — 14 ta band, o\'zingizga moslab o\'zgartirasiz.' : 'Rahbar audit shablonini qo\'shgach, shu yerda audit o\'tkaziladi.'">
      <template v-if="can.manage"><UiButton variant="brand" @click="addDefault"><UiIcon name="spark" :size="15" /> Tayyor shablonni qo'shish</UiButton>
        <UiButton variant="ghost" @click="editForm()"><UiIcon name="plus" :size="15" /> O'zim tuzaman</UiButton></template>
    </UiEmpty>

    <template v-else>
      <section v-if="H.kpi.audits" class="kpi">
        <div class="k"><b :class="tone(H.kpi.avg)">{{ H.kpi.avg }}</b><small>o'rtacha ball (filiallar oxirgi auditi)</small></div>
        <div class="k"><b>{{ H.kpi.audits }}</b><small>yakunlangan audit</small></div>
        <div class="k"><b :class="{ low: H.kpi.open }">{{ H.kpi.open }}</b><small>buzilish oxirgi auditlarda</small></div>
        <div class="k"><b :class="{ low: H.kpi.critical }">{{ H.kpi.critical }}</b><small>shundan kritik (L3)</small></div>
      </section>

      <div class="cols">
        <section class="card">
          <h2>Filiallar reytingi</h2>
          <p v-if="!H.rating.length" class="mut">Birinchi audit yakunlangach reyting chiqadi.</p>
          <button v-for="(r, i) in H.rating" :key="r.branch.id ?? 0" type="button" class="rt" @click="router.push(`/checks/${r.audit_id}`)">
            <span class="no">{{ i + 1 }}</span>
            <span class="rn"><b>{{ r.branch.name }}</b><small>{{ fmtDate(r.date) }} · {{ r.audits }} ta audit</small>
              <span class="lvs"><i v-if="r.l1" class="l1">L1 · {{ r.l1 }}</i><i v-if="r.l2" class="l2">L2 · {{ r.l2 }}</i><i v-if="r.l3" class="l3">L3 · {{ r.l3 }}</i><i v-if="!r.l1 && !r.l2 && !r.l3" class="l0">buzilishsiz</i></span></span>
            <span class="rs" :class="tone(r.score)"><b>{{ r.score }}</b>
              <small v-if="r.prev !== null" :class="{ up: r.score > r.prev, down: r.score < r.prev }">{{ r.score > r.prev ? '▲ +' + (r.score - r.prev) : r.score < r.prev ? '▼ ' + (r.score - r.prev) : '=' }}</small></span>
          </button>
        </section>

        <section class="card">
          <h2>Auditlar</h2>
          <p v-if="!H.audits.length" class="mut">Hali audit yo'q — «Yangi audit» tugmasini bosing.</p>
          <button v-for="a in H.audits" :key="a.id" type="button" class="al" @click="router.push(`/checks/${a.id}`)">
            <span class="an"><b>{{ a.branch?.name ?? 'Filial ko\'rsatilmagan' }}</b><small>{{ fmtDate(a.date) }} · {{ a.form_name }}<template v-if="a.auditor"> · {{ a.auditor.full_name }}</template></small></span>
            <span v-if="a.status === 'done'" class="as" :class="tone(a.score)"><b>{{ a.score }}</b><small>{{ a.fail ? a.fail + ' ta buzilish' : 'buzilishsiz' }}</small></span>
            <span v-else class="dr">Jarayonda</span>
          </button>
        </section>
      </div>

      <section v-if="can.manage" class="card">
        <div class="ch"><h2>Shablonlar</h2><span style="flex: 1"></span>
          <UiButton v-if="!H.has_default" size="s" variant="ghost" @click="addDefault"><UiIcon name="spark" :size="14" /> Tayyor shablon</UiButton>
          <UiButton size="s" variant="secondary" @click="editForm()"><UiIcon name="plus" :size="14" /> Yangi shablon</UiButton></div>
        <button v-for="f in H.forms" :key="f.id" type="button" class="al" @click="editForm(f)">
          <span class="an"><b>{{ f.name }}</b><small>{{ f.checks_count }} ta band · {{ f.sections.join(', ') }}</small></span><UiIcon name="edit" :size="15" />
        </button>
        <p v-if="!H.forms.length" class="mut">Shablon yo'q.</p>
      </section>
    </template>

    <!-- YANGI AUDIT -->
    <UiDrawer :open="!!st" title="Yangi audit" width="480px" no-guard @close="st = null">
      <template v-if="st">
        <UiSelect v-model="st.form_id" label="Shablon" :options="H.forms.map((f: any) => ({ value: f.id, label: `${f.name} (${f.checks_count} band)` }))" />
        <UiSelect v-model="st.branch_id" label="Filial" :options="H.branches.map((b: any) => ({ value: b.id, label: b.name }))" />
        <UiInput v-model="st.date" type="date" label="Sana" />
        <p class="hint">Audit telefonda ham qulay: har bandni «Joyida» yoki «Buzilish» deb belgilaysiz, buzilishni suratga olasiz. Yarim yo'lda to'xtasangiz — saqlanib qoladi.</p>
      </template>
      <template #footer><span style="flex: 1"></span><UiButton variant="ghost" @click="st = null">Bekor</UiButton><UiButton variant="brand" :loading="starting" @click="start">Boshlash</UiButton></template>
    </UiDrawer>

    <!-- SHABLON -->
    <UiDrawer :open="!!form" :title="form?.id ? 'Shablonni tahrirlash' : 'Yangi shablon'" width="760px" @close="form = null">
      <template v-if="form">
        <UiInput v-model="form.name" label="Nomi" placeholder="Masalan: Filial auditi" />
        <UiInput v-model="form.description" label="Qisqa tavsif" placeholder="Nima tekshiriladi" />
        <div class="sh"><b>Tekshiruv bandlari</b><small>Har band — bitta tekshiruv. Mezonlarni alohida qatorlarga yozing. Daraja: buzilsa qanchalik jiddiy (L3 ball­ni eng ko'p tushiradi).</small></div>
        <datalist id="au-secs"><option v-for="s in sections" :key="s" :value="s" /></datalist>
        <article v-for="(c, k) in form.checks" :key="k" class="fc">
          <div class="f1"><span class="n">{{ k + 1 }}</span>
            <input v-model="c.section" list="au-secs" maxlength="80" placeholder="Bo'lim: Oziq-ovqat xavfsizligi" aria-label="Bo'lim" />
            <span class="ea"><button type="button" :disabled="k === 0" aria-label="Yuqoriga" @click="move(k, -1)">↑</button><button type="button" :disabled="k === form.checks.length - 1" aria-label="Pastga" @click="move(k, 1)">↓</button>
              <button type="button" :disabled="form.checks.length === 1" aria-label="Bandni o'chirish" @click="form.checks.splice(k, 1)"><UiIcon name="x" :size="14" /></button></span></div>
          <input v-model="c.title" class="ti" maxlength="240" placeholder="Nima tekshiriladi? Masalan: Sovutgichlar toza va harorati me'yorda" aria-label="Band nomi" />
          <textarea v-model="c.criteria" rows="2" placeholder="Mezonlar — har qatorda bittadan" aria-label="Mezonlar"></textarea>
          <div class="f2">
            <div class="lvb" role="group" aria-label="Daraja"><button v-for="l in H.levels" :key="l.value" type="button" :class="['l' + l.value, { on: c.level === l.value }]" @click="c.level = l.value">{{ l.code }} · {{ l.label }}</button></div>
            <UiSelect v-if="stds.length" :model-value="c.standard_id ?? ''" :options="stdOpts" @update:model-value="(v) => (c.standard_id = v || null)" />
          </div>
        </article>
        <UiButton variant="ghost" size="s" @click="addCheck()"><UiIcon name="plus" :size="14" /> Band qo'shish</UiButton>
      </template>
      <template #footer>
        <UiButton v-if="form?.id" variant="danger" aria-label="Shablonni o'chirish" @click="removeForm"><UiIcon name="trash" :size="14" /></UiButton><span style="flex: 1"></span>
        <UiButton variant="ghost" @click="form = null">Bekor</UiButton><UiButton variant="brand" :loading="saving" @click="saveForm">Saqlash</UiButton>
      </template>
    </UiDrawer>
  </div>
</template>

<style scoped>
.au { display: flex; flex-direction: column; gap: 14px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 260px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; } .ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 60em; }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11em), 1fr)); gap: 10px; }
.k { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.k b { font: 700 var(--fs-2xl)/1.1 var(--font-display); letter-spacing: -.02em; } .k small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.ok { color: var(--ok); } .low { color: var(--danger); } .mid { color: var(--ink); }
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 24em), 1fr)); gap: 14px; align-items: start; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 6px 0 8px; min-width: 0; display: flex; flex-direction: column; }
.card h2 { margin: 0; padding: 12px 16px 8px; font-size: var(--fs-l); font-weight: 800; letter-spacing: -.01em; }
.ch { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-right: 12px; }
.mut { margin: 0; padding: 8px 16px 12px; color: var(--muted); font-size: var(--fs-s); }
.rt, .al { display: flex; align-items: center; gap: 12px; width: 100%; padding: 12px 16px; border: 0; border-top: 1px solid var(--line-2); background: transparent; font: inherit; text-align: left; cursor: pointer; color: var(--ink); transition: background-color .2s; }
.rt:hover, .al:hover { background: var(--surface-2); }
.no { width: 2em; height: 2em; border-radius: 10px; background: var(--surface-3); display: grid; place-items: center; font-weight: 800; font-size: var(--fs-s); flex-shrink: 0; }
.rn, .an { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; } .rn b, .an b { font-size: var(--fs-b); overflow-wrap: anywhere; } .rn small, .an small { font-size: var(--fs-s); color: var(--muted); line-height: 1.35; }
.lvs { display: flex; gap: 5px; flex-wrap: wrap; margin-top: 2px; }
.lvs i { font-style: normal; font-size: var(--fs-xs); font-weight: 800; padding: 2px 8px; border-radius: 99px; background: var(--info-tint); color: var(--info); }
.lvs .l2 { background: var(--warn-tint); color: var(--warn-ink); } .lvs .l3 { background: var(--danger-tint); color: var(--danger); } .lvs .l0 { background: var(--ok-tint); color: var(--ok); }
.rs, .as { display: flex; flex-direction: column; align-items: flex-end; flex-shrink: 0; } .rs b, .as b { font: 700 var(--fs-xl)/1.1 var(--font-display); } .rs small, .as small { font-size: var(--fs-xs); color: var(--muted); font-weight: 700; white-space: nowrap; }
.up { color: var(--ok) !important; } .down { color: var(--danger) !important; }
.dr { font-size: var(--fs-xs); font-weight: 800; padding: 4px 10px; border-radius: 99px; background: var(--accent-tint); color: var(--accent); white-space: nowrap; }
.hint { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); }
/* shablon muharriri */
.sh { display: flex; flex-direction: column; gap: 2px; margin-top: 4px; } .sh small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.fc { display: flex; flex-direction: column; gap: 8px; padding: 12px; border-radius: 14px; border: 1px solid var(--line); background: var(--surface-2); }
.f1 { display: flex; gap: 8px; align-items: center; } .f1 input { flex: 1; }
.n { width: 2em; height: 2em; border-radius: 9px; display: grid; place-items: center; background: var(--grad); color: #fff; font-weight: 800; font-size: var(--fs-s); flex-shrink: 0; }
.fc input, .fc textarea { min-width: 0; width: 100%; min-height: 40px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); padding: 8px 12px; font: inherit; line-height: 1.45; }
.fc textarea { resize: vertical; field-sizing: content; } .fc .ti { font-weight: 700; }
.fc input:focus, .fc textarea:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
.ea { display: flex; gap: 2px; flex-shrink: 0; } .ea button { width: 30px; height: 30px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); cursor: pointer; display: grid; place-items: center; font: inherit; } .ea button:disabled { opacity: .35; cursor: default; }
.f2 { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; } .f2 > :last-child { flex: 1 1 200px; min-width: 0; }
.lvb { display: flex; gap: 4px; flex-wrap: wrap; }
.lvb button { min-height: 34px; padding: 0 11px; border-radius: 99px; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-s); font-weight: 700; cursor: pointer; white-space: nowrap; }
.lvb .l1.on { background: var(--info-tint); border-color: var(--info); color: var(--info); } .lvb .l2.on { background: var(--warn-tint); border-color: var(--warn); color: var(--warn-ink); } .lvb .l3.on { background: var(--danger-tint); border-color: var(--danger); color: var(--danger); }
</style>
