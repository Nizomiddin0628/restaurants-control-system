<script setup lang="ts">
/**
 * QR skaner: telefon kamerasi bilan aktiv yorlig'ini o'qiydi (brauzerda BarcodeDetector bo'lsa).
 * Bo'lmasa yoki kamera ruxsati berilmasa — inventar raqamini qo'lda yozish. Natija: `found(invNo)`.
 * Telefonning oddiy kamerasi bilan skanerlash ham ishlaydi — QR'dagi havola aktiv kartasini ochadi.
 */
import { onBeforeUnmount, ref, watch } from 'vue'
import { UiButton, UiDrawer, UiIcon } from '@restopos/ui'
import { invFromScan } from './as'

const props = defineProps<{ open: boolean; title?: string; hint?: string }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'found', inv: string): void }>()
const video = ref<HTMLVideoElement | null>(null)
const manual = ref('')
const state = ref<'idle' | 'camera' | 'nocam' | 'unsupported'>('idle')
let stream: MediaStream | null = null
let timer: number | undefined

const supported = typeof window !== 'undefined' && 'BarcodeDetector' in window && !!navigator.mediaDevices?.getUserMedia

async function start() {
  if (!supported) { state.value = 'unsupported'; return }
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false })
    state.value = 'camera'
    await new Promise(r => setTimeout(r, 30))
    if (!video.value) return
    video.value.srcObject = stream
    await video.value.play()
    const det = new (window as any).BarcodeDetector({ formats: ['qr_code'] })
    timer = window.setInterval(async () => {
      if (!video.value || video.value.readyState < 2) return
      try {
        const codes = await det.detect(video.value)
        if (codes?.length) { const inv = invFromScan(codes[0].rawValue || ''); if (inv) { stop(); emit('found', inv) } }
      } catch { /* kadr o'qilmadi */ }
    }, 350)
  } catch { state.value = 'nocam' }
}
function stop() {
  if (timer) window.clearInterval(timer)
  timer = undefined
  stream?.getTracks().forEach(t => t.stop())
  stream = null
}
function submit() { const inv = invFromScan(manual.value); if (inv) { stop(); emit('found', inv); manual.value = '' } }
watch(() => props.open, (v) => { if (v) { state.value = 'idle'; start() } else stop() }, { immediate: true })
onBeforeUnmount(stop)
</script>

<template>
  <UiDrawer :open="open" :title="title ?? 'QR yorliqni skanerlash'" width="460px" no-guard @close="stop(); emit('close')">
    <div class="sc">
      <div v-if="state === 'camera' || state === 'idle'" class="cam">
        <video ref="video" muted playsinline aria-label="Kamera"></video>
        <span class="frame" aria-hidden="true"></span>
        <small>Kamerani aktiv yorlig'idagi QR kodga tuting</small>
      </div>
      <p v-else class="msg">
        <UiIcon name="camera" :size="18" />
        <span>{{ state === 'nocam' ? 'Kameraga ruxsat berilmadi yoki kamera topilmadi.' : "Bu brauzer QR kodni o'zi o'qiy olmaydi." }}
          Telefonning oddiy kamerasi bilan skanerlang — havola aktiv kartasini ochadi — yoki inventar raqamini quyida yozing.</span>
      </p>
      <form class="mn" @submit.prevent="submit">
        <label for="as-inv">Inventar raqami</label>
        <div class="row"><input id="as-inv" v-model="manual" placeholder="Masalan: OSH-0012" autocomplete="off" autocapitalize="characters" />
          <UiButton type="submit" variant="brand" :disabled="!manual.trim()">Ochish</UiButton></div>
        <small v-if="hint">{{ hint }}</small>
      </form>
    </div>
  </UiDrawer>
</template>

<style scoped>
.sc { display: flex; flex-direction: column; gap: 16px; font-size: var(--fs-b); }
.cam { position: relative; border-radius: var(--radius-l); overflow: hidden; background: #000; aspect-ratio: 1; display: grid; place-items: center; }
.cam video { width: 100%; height: 100%; object-fit: cover; display: block; }
.frame { position: absolute; inset: 18%; border: 3px solid rgba(255, 255, 255, .9); border-radius: 18px; box-shadow: 0 0 0 999px rgba(0, 0, 0, .35); }
.cam small { position: absolute; left: 0; right: 0; bottom: 12px; text-align: center; color: #fff; font-weight: 700; font-size: var(--fs-s); text-shadow: 0 1px 3px rgba(0, 0, 0, .7); padding: 0 12px; }
.msg { margin: 0; display: flex; gap: 10px; align-items: flex-start; padding: 12px 14px; border-radius: 12px; background: var(--surface-2); color: var(--ink-2); font-size: var(--fs-s); line-height: 1.5; }
.msg svg { flex-shrink: 0; margin-top: 2px; color: var(--accent); }
.mn { display: flex; flex-direction: column; gap: 6px; } .mn label { font-weight: 700; font-size: var(--fs-s); } .mn small { color: var(--muted); font-size: var(--fs-s); line-height: 1.4; }
.row { display: flex; gap: 8px; }
.row input { flex: 1; min-width: 0; min-height: 44px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); padding: 0 12px; font: inherit; font-weight: 700; letter-spacing: .03em; text-transform: uppercase; }
.row input::placeholder { text-transform: none; letter-spacing: 0; font-weight: 400; }
.row input:focus { outline: 0; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-tint); }
</style>
