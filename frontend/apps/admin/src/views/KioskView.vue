<script setup lang="ts">
/**
 * v66: Kiosk va kassa dasturi.
 *  • Kiosklar — zaldagi sensorli ekran/planshet: mehmon o'zi buyurtma beradi, kassada to'laydi. Har kiosk filialga bog'langan,
 *    maxfiy havola bilan ochiladi; havolani yangilash yoki kioskni o'chirish mumkin.
 *  • Windows kassa dasturi — internet uzilsa ham sotuv davom etadi, chek printerga oynasiz chiqadi, kiosk rejimi ham bor.
 *  • Agregatorlar (Uzum Tezkor, Yandex Eats) — komissiya foizi kassa sozlamalarida.
 */
import { computed, onMounted, ref } from 'vue'
import { api } from '@restopos/api'
import { UiButton, UiChip, UiEmpty, UiIcon, UiInput, UiSelect, money, toast } from '@restopos/ui'
import { fmtDateTime } from '@/components/training/upload'
import { useUi } from '@/stores/ui'

const ui = useUi()
const D = ref<any>(null)
const adding = ref(false)
const f = ref({ branch_id: '' as number | '', name: '' })
const busy = ref(false)

async function load() {
  D.value = await api.get('/pos/kiosks')
  if (!f.value.branch_id) f.value.branch_id = ui.branch || D.value.branches[0]?.id || ''
}
onMounted(load)

const list = computed<any[]>(() => (D.value?.kiosks ?? []).filter((k: any) => !ui.branch || k.branch_id === ui.branch))
const branchOpts = computed(() => (D.value?.branches ?? []).map((b: any) => ({ value: b.id, label: b.name })))
/** «Ishlayapti» — oxirgi 10 daqiqada menyuni so'ragan (kiosk ekrani har 2 daqiqada yangilanadi) */
const alive = (k: any) => !!k.last_seen_at && Date.now() - new Date(k.last_seen_at).getTime() < 10 * 60_000

async function add() {
  if (!f.value.branch_id) { toast('Filialni tanlang', 'danger'); return }
  busy.value = true
  try {
    const k = await api.post('/pos/kiosks', { branch_id: Number(f.value.branch_id), name: f.value.name })
    toast(`«${k.name}» qo'shildi — havolani planshetda oching`); adding.value = false; f.value.name = ''; await load()
  } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') } finally { busy.value = false }
}
async function copy(text: string, what = 'Havola') {
  try { await navigator.clipboard.writeText(text); toast(`${what} nusxalandi`) } catch { prompt('Nusxalang:', text) }
}
async function toggle(k: any) {
  try { await api.patch(`/pos/kiosks/${k.id}`, { is_active: !k.is_active }); toast(k.is_active ? 'Kiosk to\'xtatildi' : 'Kiosk yoqildi'); await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function renew(k: any) {
  if (!confirm(`«${k.name}» uchun yangi havola beriladi. Eski havola darhol ishlamay qoladi — kiosk ekranida yangisini ochish kerak bo'ladi. Davom etasizmi?`)) return
  try { await api.post(`/pos/kiosks/${k.id}/token`); toast('Yangi havola tayyor'); await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
async function remove(k: any) {
  if (!confirm(`«${k.name}» o'chirilsinmi? Havola ishlamay qoladi. Buyurtmalar tarixi saqlanadi.`)) return
  try { await api.del(`/pos/kiosks/${k.id}`); toast("O'chirildi"); await load() } catch (e: any) { toast(e.detail ?? 'Xato', 'danger') }
}
</script>

<template>
  <div v-if="D" class="kv">
    <section class="kpis">
      <div class="kp"><small>Bugun kioskdan</small><b>{{ D.today.orders }}</b><span>buyurtma</span></div>
      <div class="kp"><small>To'langan</small><b>{{ D.today.paid }}</b><span>{{ money(D.today.total) }}</span></div>
      <div class="kp" :class="{ warn: D.today.waiting }"><small>Kassada to'lov kutmoqda</small><b>{{ D.today.waiting }}</b><span>{{ D.today.waiting ? 'Kassa sahifasida tepada' : 'kutayotgan yo\'q' }}</span></div>
      <div class="kp"><small>Kiosklar</small><b>{{ D.kiosks.filter((k: any) => k.is_active).length }}</b><span>{{ D.kiosks.filter(alive).length }} tasi hozir ishlayapti</span></div>
    </section>

    <div class="cols">
      <section class="card">
        <header class="ch">
          <span class="ci">🖥️</span>
          <div><h2>Buyurtma kiosklari</h2><p>Zaldagi planshet yoki sensorli ekran: mehmon taomni o'zi tanlaydi, raqam oladi va kassada to'laydi. Oshxonaga to'lovdan keyin tushadi.</p></div>
          <UiButton variant="brand" size="s" @click="adding = !adding"><UiIcon name="plus" :size="14" /> Kiosk</UiButton>
        </header>

        <form v-if="adding" class="add" @submit.prevent="add">
          <UiSelect v-model="f.branch_id" label="Filial" :options="branchOpts" />
          <UiInput v-model="f.name" label="Nomi" placeholder="Masalan: Kirishdagi kiosk" />
          <UiButton type="submit" variant="brand" :loading="busy">Qo'shish</UiButton>
        </form>

        <div v-for="k in list" :key="k.id" class="kk" :class="{ off: !k.is_active }">
          <span class="qr" aria-hidden="true" v-html="k.qr"></span>
          <div class="kb">
            <div class="k1"><b>{{ k.name }}</b><UiChip :tone="!k.is_active ? 'neutral' : alive(k) ? 'ok' : 'warn'">{{ !k.is_active ? "To'xtatilgan" : alive(k) ? 'Ishlayapti' : 'Ekranda ochilmagan' }}</UiChip></div>
            <small>{{ k.branch }} · {{ k.last_seen_at ? `oxirgi marta: ${fmtDateTime(k.last_seen_at)}` : 'hali ochilmagan' }}</small>
            <code class="url">{{ k.url }}</code>
            <div class="ka">
              <UiButton size="s" variant="secondary" :disabled="!k.is_active" @click="copy(k.url)"><UiIcon name="paperclip" :size="14" /> Havolani nusxalash</UiButton>
              <a class="lk" :class="{ dis: !k.is_active }" :href="k.path" target="_blank" rel="noopener"><UiIcon name="eye" :size="14" /> Ochib ko'rish</a>
              <UiButton size="s" variant="ghost" @click="renew(k)"><UiIcon name="repeat" :size="14" /> Yangi havola</UiButton>
              <UiButton size="s" variant="ghost" @click="toggle(k)">{{ k.is_active ? "To'xtatish" : 'Yoqish' }}</UiButton>
              <UiButton size="s" variant="ghost" @click="remove(k)"><UiIcon name="trash" :size="14" /></UiButton>
            </div>
          </div>
        </div>
        <UiEmpty v-if="!list.length && !adding" title="Hali kiosk yo'q" text="«+ Kiosk» ni bosing — havola va QR kod chiqadi. Planshet kamerasini QR kodga tuting yoki havolani kassa dasturiga qo'ying.">
          <UiButton variant="brand" @click="adding = true"><UiIcon name="plus" :size="15" /> Kiosk qo'shish</UiButton>
        </UiEmpty>
        <ol class="how">
          <li>Planshetni filialdagi Wi-Fi'ga ulang va QR kodni kamerasi bilan oching (yoki havolani yozing).</li>
          <li>Brauzerda «To'liq ekran» qiling. Windows sensorli ekran bo'lsa — kassa dasturini kiosk rejimida oching.</li>
          <li>Mehmon buyurtma bersa — kassada tepada «To'lov kutmoqda» qatorida chiqadi. Kassir bosadi va to'lovni oladi.</li>
        </ol>
      </section>

      <div class="rc">
        <section class="card desk">
          <header class="ch">
            <span class="ci">💻</span>
            <div><h2>Windows kassa dasturi</h2><p>Kassa kompyuteri uchun alohida dastur. Brauzersiz, o'zi ochiladi.</p></div>
          </header>
          <ul class="pros">
            <li><b>Internet uzilsa ham ishlaydi.</b> Cheklar kompyuterda saqlanadi va internet qaytishi bilan o'zi yuboriladi.</li>
            <li><b>Chek printerga to'g'ridan-to'g'ri</b> — har safar oyna ochilmaydi.</li>
            <li><b>To'liq ekran</b>, Windows bilan birga ochiladi. Kiosk rejimi ham bor.</li>
          </ul>
          <a class="dl" :href="D.desktop_url" target="_blank" rel="noopener"><UiIcon name="upload" :size="16" style="transform: rotate(180deg)" /> Dasturni yuklab olish (.exe)</a>
          <ol class="how">
            <li>Yuklab oling va o'rnating. Windows «noma'lum dastur» desa — «Подробнее / Batafsil» → «Baribir ishga tushirish».</li>
            <li>Birinchi ochilganda restoran manzilini qo'ying: <button type="button" class="cp" @click="copy(D.server_url, 'Manzil')">{{ D.server_url }} <UiIcon name="paperclip" :size="12" /></button></li>
            <li>Kassir o'z telefon raqami bilan kiradi — keyin dastur kassa sahifasini o'zi ochadi.</li>
          </ol>
        </section>

        <section class="card">
          <header class="ch">
            <span class="ci"><UiIcon name="truck" :size="16" /></span>
            <div><h2>Uzum Tezkor va Yandex Eats</h2><p>Kassada buyurtma manbasini tanlaysiz — komissiya foyda-zarar hisobotida chiqim bo'lib ko'rinadi, kuryerni agregator yuboradi.</p></div>
          </header>
          <div v-if="D.aggregators.length" class="aggs">
            <span v-for="g in D.aggregators" :key="g.code" class="ag"><b>{{ g.name }}</b><em>{{ g.fee }}%</em></span>
          </div>
          <p v-else class="mut">Hozir o'chiq. Yoqish: <RouterLink to="/modules">Modullar</RouterLink> → Kassa → sozlamalar → «Uzum Tezkor komissiyasi, %».</p>
          <p class="mut">Agregator API orqali avtomatik ulash — ular bilan shartnomadan keyin.</p>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.kv { display: flex; flex-direction: column; gap: 14px; }
.kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.kp { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.kp small { font-size: var(--fs-s); color: var(--muted); font-weight: 700; } .kp b { font-family: var(--font-display); font-size: var(--fs-2xl); line-height: 1.15; } .kp span { font-size: var(--fs-s); color: var(--ink-2); }
.kp.warn { border-color: color-mix(in srgb, var(--danger) 45%, var(--line)); } .kp.warn b { color: var(--danger); }
.cols { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 14px; align-items: start; }
.rc { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-l); box-shadow: var(--shadow-s); padding: 18px; display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.ch { display: flex; gap: 12px; align-items: flex-start; }
.ch > div { flex: 1; min-width: 0; } .ch h2 { margin: 0; font-family: var(--font-display); font-size: var(--fs-l); letter-spacing: -.01em; } .ch p { margin: 3px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; }
.ci { width: 2.4em; height: 2.4em; border-radius: 12px; background: var(--accent-tint); display: grid; place-items: center; font-size: 1.3em; flex-shrink: 0; }
.add { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto; gap: 10px; align-items: end; padding: 12px; border-radius: 14px; background: var(--surface-2); border: 1px solid var(--line-2); }
.kk { display: flex; gap: 14px; padding: 14px; border-radius: 14px; border: 1px solid var(--line); }
.kk.off { opacity: .6; }
.qr { width: 108px; height: 108px; flex-shrink: 0; border-radius: 10px; overflow: hidden; background: #fff; padding: 4px; border: 1px solid var(--line-2); }
.qr :deep(svg) { width: 100%; height: 100%; display: block; }
.kb { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.k1 { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; } .k1 b { font-size: var(--fs-b); }
.kb small { color: var(--muted); font-size: var(--fs-s); }
.url { font: 600 var(--fs-xs) var(--font-mono); color: var(--ink-2); background: var(--surface-2); border-radius: 8px; padding: 5px 8px; overflow-wrap: anywhere; margin-top: 2px; }
.ka { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 4px; align-items: center; }
.lk { display: inline-flex; align-items: center; gap: 6px; min-height: 34px; padding: 0 12px; border-radius: var(--radius); border: 1px solid var(--line); color: var(--ink); text-decoration: none; font-size: var(--fs-s); font-weight: 700; }
.lk:hover { border-color: var(--accent); } .lk.dis { pointer-events: none; opacity: .5; }
.how { margin: 0; padding-left: 1.3em; display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.5; }
.pros { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }
.pros li { font-size: var(--fs-s); color: var(--ink-2); line-height: 1.45; padding-left: 1.6em; position: relative; }
.pros li::before { content: '✓'; position: absolute; left: 0; top: 0; color: var(--ok); font-weight: 800; }
.pros b { color: var(--ink); }
.dl { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: 48px; border-radius: 14px; background: var(--grad); color: #fff; text-decoration: none; font-weight: 800; font-size: var(--fs-b); box-shadow: 0 10px 26px color-mix(in srgb, var(--accent) 30%, transparent); }
.cp { display: inline-flex; align-items: center; gap: 5px; border: 1px dashed var(--line); background: var(--surface-2); border-radius: 8px; padding: 2px 8px; font: 600 var(--fs-xs) var(--font-mono); color: var(--ink); cursor: pointer; overflow-wrap: anywhere; text-align: left; }
.aggs { display: flex; gap: 8px; flex-wrap: wrap; }
.ag { display: inline-flex; align-items: center; gap: 8px; padding: 8px 12px; border-radius: 12px; background: var(--surface-2); border: 1px solid var(--line-2); font-size: var(--fs-s); }
.ag em { font-style: normal; font-weight: 800; color: var(--accent); }
.mut { margin: 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; } .mut a { color: var(--accent); font-weight: 700; }
@media (max-width: 1100px) { .cols { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 760px) { .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } .add { grid-template-columns: minmax(0, 1fr); } .kk { flex-direction: column; } .qr { width: 96px; height: 96px; } }
</style>
