<script setup lang="ts">
/**
 * Integratsiyalar — tashqi xizmatlar holati bitta sahifada: to'lov, Telegram, SMS, AI, sayt, ma'lumot almashish.
 * Bu yerda faqat holat va «qayerda sozlanadi»; kalitlar o'z sahifasida kiritiladi va ko'rsatilmaydi.
 */
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api } from '@restopos/api'
import { UiChip, UiIcon, toast } from '@restopos/ui'

const D = ref<any>(null)
const TONE: Record<string, 'ok' | 'warn' | 'neutral' | 'info'> = { on: 'ok', auto: 'ok', setup: 'warn', test: 'warn', off: 'neutral', none: 'neutral' }
const ACT: Record<string, string> = { on: 'Ochish', auto: 'Ochish', setup: 'Sozlash', test: 'Platformaga yozish', off: 'Modullar', none: "So'rov qoldirish" }
onMounted(async () => { try { D.value = await api.get('/sys/integrations') } catch (e: any) { toast(e.detail ?? 'Yuklab bo\'lmadi', 'danger') } })
</script>

<template>
  <div v-if="D" class="ig">
    <header class="hd">
      <div class="ht"><h1>Integratsiyalar</h1>
        <p>Restoraningiz qaysi tashqi xizmatlarga ulangan va nimani hali sozlash kerak. Kalit va parollar shu yerda ko'rsatilmaydi.</p></div>
      <div class="sm"><span class="ok"><b>{{ D.kpi.on }}</b> ishlayapti</span><span v-if="D.kpi.setup" class="wr"><b>{{ D.kpi.setup }}</b> sozlash kerak</span></div>
    </header>
    <section v-for="g in D.groups" :key="g.title" class="gr">
      <h2>{{ g.title }}</h2>
      <div class="cg">
        <article v-for="i in g.items" :key="i.code" class="it" :class="i.status">
          <div class="top"><span class="em">{{ i.icon }}</span><b>{{ i.title }}</b><UiChip :tone="TONE[i.status]">{{ i.status_label }}</UiChip></div>
          <p>{{ i.desc }}</p>
          <small>{{ i.detail }}</small>
          <RouterLink v-if="i.route" :to="i.route" class="go">{{ ACT[i.status] }} <UiIcon name="chevron" :size="14" style="transform: rotate(-90deg)" /></RouterLink>
          <a v-else-if="i.href" :href="i.href" target="_blank" rel="noopener" class="go">Ochish <UiIcon name="chevron" :size="14" style="transform: rotate(-90deg)" /></a>
        </article>
      </div>
    </section>
  </div>
</template>

<style scoped>
.ig { display: flex; flex-direction: column; gap: 18px; font-size: var(--fs-b); }
.hd { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ht { flex: 1 1 280px; min-width: 0; } .ht h1 { margin: 0; font-family: var(--font-display); font-size: var(--fs-2xl); letter-spacing: -.02em; line-height: 1.2; }
.ht p { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-s); line-height: 1.45; max-width: 62em; }
.sm { display: flex; gap: 8px; flex-wrap: wrap; } .sm span { padding: 8px 14px; border-radius: 12px; font-size: var(--fs-s); font-weight: 700; } .sm b { font-size: var(--fs-l); margin-right: 4px; }
.sm .ok { background: var(--ok-tint); color: var(--ok); } .sm .wr { background: var(--warn-tint); color: var(--warn-ink); }
.gr { display: flex; flex-direction: column; gap: 10px; } .gr h2 { margin: 0; font-size: var(--fs-s); font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
.cg { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 19em), 1fr)); gap: 12px; }
.it { display: flex; flex-direction: column; gap: 8px; padding: 16px; border-radius: var(--radius-l); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow-s); min-width: 0; }
.it.none { background: transparent; box-shadow: none; border-style: dashed; }
.top { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; } .top b { flex: 1 1 8em; min-width: 0; font-size: var(--fs-l); letter-spacing: -.01em; overflow-wrap: anywhere; }
.em { width: 2.2em; height: 2.2em; border-radius: 12px; background: var(--surface-2); display: grid; place-items: center; font-size: 1.15em; flex-shrink: 0; }
.it p { margin: 0; font-size: var(--fs-s); color: var(--ink-2); line-height: 1.45; }
.it small { font-size: var(--fs-s); color: var(--muted); font-weight: 600; overflow-wrap: anywhere; flex: 1; }
.go { align-self: flex-start; display: inline-flex; align-items: center; gap: 4px; font-weight: 800; font-size: var(--fs-s); color: var(--accent); text-decoration: none; padding: 4px 0; }
</style>
