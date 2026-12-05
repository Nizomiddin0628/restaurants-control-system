import { createApp } from 'vue'
import { createPinia } from 'pinia'
import '@restopos/tokens/tokens.css'
import './styles/mobile.css'
import './styles/kpi.css'
import { IS_HQ, auth } from '@restopos/api'
import { applyTheme } from './stores/ui'

applyTheme()

/** Katta monitor / TV (≥2200px): panel ekranga mutanosib kattalashadi (CSS zoom, --z). Kichik ekranlarda — 1.
 *  Balandlik ham hisobga olinadi (keng, lekin past ekranlarda — ultrawide — haddan tashqari kattalashmasin). */
function fitScreen() {
  const w = innerWidth, h = innerHeight
  const z = w >= 2200 ? Math.max(1, Math.min(w / 1920, h / 1000)) : 1
  document.documentElement.style.setProperty('--z', String(Math.round(z * 100) / 100))
}
fitScreen()
addEventListener('resize', fitScreen, { passive: true })

// Platforma yordami: HQ dan «Kirish» → ?support_token=... (egasi bergan ruxsat muddatigacha amal qiladi)
const sp = new URLSearchParams(location.search)
const st = sp.get('support_token')
if (st && !IS_HQ) {
  auth.set(st)
  sp.delete('support_token')
  history.replaceState(null, '', location.pathname + (sp.toString() ? `?${sp}` : ''))
}

async function boot() {
  if (IS_HQ) {
    const [{ default: HqApp }, { hqRouter }] = await Promise.all([import('./hq/HqApp.vue'), import('./hq/router')])
    createApp(HqApp).use(createPinia()).use(hqRouter).mount('#app')
  } else {
    const [{ default: App }, { router }] = await Promise.all([import('./App.vue'), import('./router')])
    createApp(App).use(createPinia()).use(router).mount('#app')
  }
}
boot()

// v66: internet uzilsa ham panel (kassa) ochilsin — ilova fayllari qurilmada saqlanadi
if (!IS_HQ && 'serviceWorker' in navigator && (import.meta as any).env?.PROD && location.pathname.startsWith('/admin')) {
  addEventListener('load', () => { navigator.serviceWorker.register('/admin-sw.js', { scope: '/admin/' }).catch(() => { /* http yoki eski brauzer */ }) })
}
