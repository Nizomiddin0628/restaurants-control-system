<script setup lang="ts">
/**
 * Standart matni: sarlavhalar va raqamli qadamlar (bitta qator bo'lsa — oddiy matn).
 * v66: ketma-ket rasmlar katakchada (2–3 ta yonma-yon, sarlavha tepada, izoh pastda — Dodo bazasi kabi);
 *      rasm bosilsa katta ochiladi (← → bilan keyingisi); qadamdagi havolalar bosiladi.
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { linkify, toBlocks, type Block, type Img } from './steps'

const props = defineProps<{ body?: string | null }>()
const blocks = computed(() => toBlocks(props.body))
type Part = { kind: 'h' | 'step' | 'gal'; b: Block; imgs: Img[] }
const parts = computed<Part[]>(() => {
  const out: Part[] = []
  for (const b of blocks.value) {
    if (b.img) {
      const last = out[out.length - 1]
      if (last && last.kind === 'gal') last.imgs.push(b.img)
      else out.push({ kind: 'gal', b, imgs: [b.img] })
    } else out.push({ kind: b.h ? 'h' : 'step', b, imgs: [] })
  }
  return out
})
const plain = computed(() => blocks.value.length === 1 && !blocks.value[0].h && !blocks.value[0].img)
const allImgs = computed(() => blocks.value.filter(b => b.img).map(b => b.img as Img))
const cols = (n: number) => (n === 1 ? 1 : n === 2 || n === 4 ? 2 : 3)
/** «Ko'pik: yupqa qatlam» — ikki nuqtagacha qismi qalin */
const capParts = (c: string) => { const i = c.indexOf(':'); return i > 0 && i < 40 ? [c.slice(0, i + 1), c.slice(i + 1)] : ['', c] }

const big = ref<number | null>(null)
const cur = computed(() => (big.value === null ? null : allImgs.value[big.value] ?? null))
function zoom(img: Img) { big.value = allImgs.value.indexOf(img) }
function step(d: number) { if (big.value === null) return; const n = allImgs.value.length; big.value = (big.value + d + n) % n }
const onKey = (e: KeyboardEvent) => { if (big.value === null) return; if (e.key === 'Escape') big.value = null; if (e.key === 'ArrowRight') step(1); if (e.key === 'ArrowLeft') step(-1) }
watch(big, (v) => { v === null ? removeEventListener('keydown', onKey) : addEventListener('keydown', onKey) })
onBeforeUnmount(() => removeEventListener('keydown', onKey))
</script>

<template>
  <p v-if="!blocks.length" class="sb-p mut">Matn yozilmagan</p>
  <p v-else-if="plain" class="sb-p"><template v-for="(g, j) in linkify(blocks[0].text)" :key="j"><a v-if="g.href" :href="g.href" target="_blank" rel="noopener noreferrer">{{ g.t }}</a><template v-else>{{ g.t }}</template></template></p>
  <div v-else class="sb">
    <template v-for="(p, i) in parts" :key="i">
      <h4 v-if="p.kind === 'h'">{{ p.b.text }}</h4>
      <div v-else-if="p.kind === 'step'" class="st"><span>{{ p.b.n }}</span>
        <p><template v-for="(g, j) in linkify(p.b.text)" :key="j"><a v-if="g.href" :href="g.href" target="_blank" rel="noopener noreferrer">{{ g.t }}</a><template v-else>{{ g.t }}</template></template></p></div>
      <div v-else class="gal" :class="`c${cols(p.imgs.length)}`">
        <figure v-for="(im, k) in p.imgs" :key="k">
          <b v-if="im.title" class="gt">{{ im.title }}</b>
          <button type="button" class="gi" :aria-label="`${im.title || 'Rasm'} — kattalashtirish`" @click="zoom(im)">
            <img :src="im.src" :alt="im.title" loading="lazy" referrerpolicy="no-referrer" />
          </button>
          <figcaption v-if="im.cap"><b v-if="capParts(im.cap)[0]">{{ capParts(im.cap)[0] }}</b>{{ capParts(im.cap)[1] }}</figcaption>
        </figure>
      </div>
    </template>
  </div>

  <Teleport to="body">
    <div v-if="cur" class="lb" role="dialog" aria-modal="true" :aria-label="cur.title || 'Rasm'" @click.self="big = null">
      <button type="button" class="lx" aria-label="Yopish" @click="big = null">✕</button>
      <button v-if="allImgs.length > 1" type="button" class="la l" aria-label="Oldingi rasm" @click="step(-1)">‹</button>
      <figure>
        <img :src="cur.src" :alt="cur.title" referrerpolicy="no-referrer" />
        <figcaption v-if="cur.title || cur.cap"><b>{{ cur.title }}</b><span v-if="cur.cap">{{ cur.cap }}</span><small v-if="allImgs.length > 1">{{ (big ?? 0) + 1 }} / {{ allImgs.length }}</small></figcaption>
      </figure>
      <button v-if="allImgs.length > 1" type="button" class="la r" aria-label="Keyingi rasm" @click="step(1)">›</button>
    </div>
  </Teleport>
</template>

<style scoped>
.sb { display: flex; flex-direction: column; gap: 8px; }
.sb h4 { margin: 10px 0 0; font-size: var(--fs-m); font-weight: 800; letter-spacing: -.01em; color: var(--ink); }
.sb h4:first-child { margin-top: 0; }
.st { display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: 14px; background: var(--surface-2); border: 1px solid var(--line-2); }
.st span { flex-shrink: 0; width: 2.1em; height: 2.1em; border-radius: 9px; display: grid; place-items: center; font-weight: 800; font-size: var(--fs-m); color: #fff; background: var(--grad); }
.st p { margin: .2em 0 0; line-height: 1.5; color: var(--ink); font-size: var(--fs-b); min-width: 0; overflow-wrap: anywhere; }
a { color: var(--accent); font-weight: 700; text-decoration: underline; text-underline-offset: 2px; overflow-wrap: anywhere; }
.sb-p { margin: 0; line-height: 1.6; white-space: pre-line; overflow-wrap: anywhere; }
.mut { color: var(--muted); }
/* rasmlar katakchasi */
.gal { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px 16px; margin: 6px 0 4px; }
.gal.c1 { grid-template-columns: minmax(0, 1fr); } .gal.c2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.gal figure { margin: 0; display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.gt { font-size: var(--fs-m); font-weight: 800; letter-spacing: -.01em; line-height: 1.25; }
.gi { padding: 0; border: 0; background: var(--surface-3); border-radius: 14px; overflow: hidden; cursor: zoom-in; display: block; aspect-ratio: 4 / 3.4; }
.gal.c1 .gi { aspect-ratio: auto; max-height: 34em; }
.gi img { width: 100%; height: 100%; object-fit: cover; display: block; transition: transform .35s cubic-bezier(.2,.8,.2,1); }
.gal.c1 .gi img { object-fit: contain; max-height: 34em; }
.gi:hover img { transform: scale(1.03); }
.gal figcaption { font-size: var(--fs-s); line-height: 1.45; color: var(--ink-2); } .gal figcaption b { color: var(--ink); margin-right: .25em; }
/* katta ko'rinish */
.lb { position: fixed; inset: 0; z-index: 200; background: rgba(6, 10, 20, .9); display: flex; align-items: center; justify-content: center; padding: 3vh 5vw; animation: lbf .2s ease; }
@keyframes lbf { from { opacity: 0 } to { opacity: 1 } }
.lb figure { margin: 0; display: flex; flex-direction: column; align-items: center; gap: 12px; max-width: 100%; max-height: 100%; }
.lb img { max-width: 100%; max-height: 80vh; object-fit: contain; border-radius: 12px; }
.lb figcaption { display: flex; flex-direction: column; align-items: center; gap: 2px; color: #fff; text-align: center; font-size: var(--fs-b); max-width: 60em; }
.lb figcaption span { color: rgba(255,255,255,.8); font-size: var(--fs-s); } .lb small { color: rgba(255,255,255,.55); font-size: var(--fs-xs); }
.lx, .la { position: absolute; border: 0; background: rgba(255,255,255,.12); color: #fff; cursor: pointer; display: grid; place-items: center; font: inherit; }
.lx { top: 16px; right: 16px; width: 44px; height: 44px; border-radius: 50%; font-size: var(--fs-l); }
.la { top: 50%; transform: translateY(-50%); width: 52px; height: 72px; border-radius: 14px; font-size: var(--fs-2xl); line-height: 1; }
.la.l { left: 12px; } .la.r { right: 12px; }
.lx:hover, .la:hover { background: rgba(255,255,255,.22); }
@media (max-width: 600px) { .gal.c3 { grid-template-columns: repeat(2, minmax(0, 1fr)); } .gal { gap: 12px 10px; } .la { width: 40px; height: 56px; } }
</style>
