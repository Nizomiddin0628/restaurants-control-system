/**
 * RestoPOS Kassa — Windows dasturi (v66).
 *
 * Bu — restoran panelining kassa sahifasini alohida oynada ochadigan qobiq. Kassa sahifasining o'zi internet uzilganda ham
 * ishlaydi (cheklar kompyuterda saqlanadi, internet qaytgach o'zi yuboriladi); dastur esa qo'shimcha beradi:
 *   • brauzersiz, Windows bilan birga ochiladi, to'liq ekran;
 *   • chek printerga oynasiz chiqadi (sozlamada printer tanlanadi);
 *   • kiosk rejimi — zaldagi sensorli ekran uchun (mehmon chiqib keta olmaydi);
 *   • faqat restoran manziliga kiradi — boshqa saytlar oddiy brauzerda ochiladi.
 * Sozlamalar: Ctrl+Shift+S (yoki birinchi ochilganda). Chiqish: Ctrl+Shift+Q. Yangilash: F5. To'liq ekran: F11.
 */
const { app, BrowserWindow, Menu, ipcMain, net, shell } = require('electron')
const fs = require('fs')
const path = require('path')

const CFG = () => path.join(app.getPath('userData'), 'config.json')
const ICON = path.join(__dirname, 'icon.png')
let cfg = {}
let win = null
let setup = null

function loadCfg() { try { cfg = JSON.parse(fs.readFileSync(CFG(), 'utf8')) } catch { cfg = {} } }
function saveCfg(c) {
  cfg = { ...cfg, ...c }
  fs.mkdirSync(path.dirname(CFG()), { recursive: true })
  fs.writeFileSync(CFG(), JSON.stringify(cfg, null, 2), 'utf8')
  app.setLoginItemSettings({ openAtLogin: !!cfg.autostart })
}

/** «namuna.restopos.uz», «https://namuna.restopos.uz/admin/» → «https://namuna.restopos.uz» */
function origin(u) {
  let s = String(u || '').trim()
  if (!s) return ''
  if (!/^https?:\/\//i.test(s)) s = 'https://' + s
  try { const x = new URL(s); return x.origin } catch { return '' }
}
function kioskLink(u) {
  try { const x = new URL(/^https?:\/\//i.test(u) ? u : 'https://' + u); return /^\/kiosk\/[\w-]{16,}\/?$/.test(x.pathname) ? x.origin + x.pathname : '' } catch { return '' }
}
const isKiosk = () => cfg.mode === 'kiosk' && !!cfg.kioskUrl
const target = () => (isKiosk() ? cfg.kioskUrl : `${cfg.server}/admin/pos`)
const home = () => origin(isKiosk() ? cfg.kioskUrl : cfg.server)
const sameOrigin = (u) => { try { return new URL(u).origin === home() } catch { return false } }

function openMain() {
  if (win) { win.loadURL(target()); return }
  win = new BrowserWindow({
    width: 1366, height: 820, minWidth: 900, minHeight: 600, show: false, backgroundColor: '#0E1424', icon: ICON,
    title: 'RestoPOS Kassa', autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true, spellcheck: false },
  })
  if (isKiosk()) win.setKiosk(true)
  else if (cfg.fullscreen) win.setFullScreen(true)
  else win.maximize()
  win.once('ready-to-show', () => win.show())
  // faqat restoran manzili shu oynada; boshqa havolalar — oddiy brauzerda
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (sameOrigin(url) && !isKiosk()) return { action: 'allow', overrideBrowserWindowOptions: { autoHideMenuBar: true, icon: ICON } }
    if (/^https?:/i.test(url) && !isKiosk()) shell.openExternal(url)
    return { action: 'deny' }
  })
  win.webContents.on('will-navigate', (e, url) => {
    if (sameOrigin(url) || url.startsWith('file:')) return
    e.preventDefault()
    if (/^https?:/i.test(url) && !isKiosk()) shell.openExternal(url)
  })
  // birinchi marta ochilganda internet yo'q bo'lsa (keyingi safar kassa o'zi saqlangan nusxadan ochiladi)
  win.webContents.on('did-fail-load', (_e, code, _desc, _url, isMain) => {
    if (isMain && code !== -3) win.loadFile(path.join(__dirname, 'offline.html'))
  })
  win.on('closed', () => { win = null })
  win.loadURL(target())
}

function openSetup() {
  if (setup) { setup.focus(); return }
  setup = new BrowserWindow({
    width: 620, height: 760, resizable: true, minimizable: false, show: false, backgroundColor: '#0E1424', icon: ICON,
    title: 'RestoPOS Kassa — sozlamalar', autoHideMenuBar: true, parent: win && !win.isKiosk() ? win : undefined,
    webPreferences: { preload: path.join(__dirname, 'setup-preload.js'), contextIsolation: true, sandbox: true },
  })
  if (win && win.isKiosk()) win.setKiosk(false)
  setup.once('ready-to-show', () => setup.show())
  setup.on('closed', () => { setup = null; if (win && isKiosk()) win.setKiosk(true); if (!win && !cfg.server) app.quit() })
  setup.loadFile(path.join(__dirname, 'setup.html'))
}

// ------------------------------------------------------------------ oynalardan keladigan so'rovlar
ipcMain.handle('cfg:get', () => ({ ...cfg, version: app.getVersion() }))
ipcMain.handle('cfg:printers', async () => {
  const w = win || setup
  if (!w) return []
  try { return (await w.webContents.getPrintersAsync()).map((p) => ({ name: p.name, label: p.displayName || p.name, isDefault: !!p.isDefault })) } catch { return [] }
})
ipcMain.handle('cfg:test', async (_e, raw) => {
  const o = origin(raw)
  if (!o) return { ok: false, error: "Manzil noto'g'ri. Masalan: namuna.restopos.uz" }
  try {
    const r = await net.fetch(`${o}/api/v1/health`, { cache: 'no-store' })
    const j = await r.json().catch(() => null)
    if (!r.ok || !j || !j.ok) return { ok: false, error: 'Bu manzilda RestoPOS restorani topilmadi' }
    if (!(j.modules || []).includes('pos')) return { ok: false, error: "Bu restoranda «Kassa» bo'limi yoqilmagan" }
    return { ok: true, origin: o, tenant: j.tenant }
  } catch { return { ok: false, error: "Ulanib bo'lmadi — internetni va manzilni tekshiring" } }
})
ipcMain.handle('cfg:save', (_e, c) => {
  const server = origin(c.server)
  if (!server) return { ok: false, error: 'Restoran manzilini yozing' }
  const mode = c.mode === 'kiosk' ? 'kiosk' : 'pos'
  const kioskUrl = mode === 'kiosk' ? kioskLink(c.kioskUrl) : ''
  if (mode === 'kiosk' && !kioskUrl) return { ok: false, error: "Kiosk havolasini to'liq qo'ying (panel: Savdo va xizmat → Kiosk)" }
  if (kioskUrl && origin(kioskUrl) !== server) return { ok: false, error: 'Kiosk havolasi boshqa restoranniki' }
  saveCfg({ server, mode, kioskUrl, printer: String(c.printer || ''), fullscreen: !!c.fullscreen, autostart: !!c.autostart })
  if (setup) setup.close()
  if (win) { win.setKiosk(isKiosk()); if (!isKiosk()) win.setFullScreen(!!cfg.fullscreen) }
  openMain()
  return { ok: true }
})
ipcMain.handle('app:retry', () => { if (win) win.loadURL(target()) })
ipcMain.handle('app:settings', () => openSetup())

/** Chek: oynasiz, tanlangan (yoki asosiy) printerga. HTML alohida, skriptsiz oynada chop etiladi. */
ipcMain.handle('print:html', async (_e, html) => {
  if (typeof html !== 'string' || html.length > 200000) return { ok: false, error: "Chek noto'g'ri" }
  const w = new BrowserWindow({ show: false, webPreferences: { javascript: false, sandbox: true } })
  try {
    const page = '<!doctype html><meta charset="utf-8"><style>@page{margin:0}html,body{margin:0}pre{white-space:pre-wrap;word-break:break-word}</style>' + html
    await w.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(page))
    return await new Promise((resolve) => {
      w.webContents.print({ silent: true, printBackground: false, deviceName: cfg.printer || undefined, margins: { marginType: 'none' } }, (ok, reason) => {
        resolve(ok ? { ok: true } : { ok: false, error: /deviceName/i.test(reason || '') ? 'Printer topilmadi — sozlamalarda tanlang (Ctrl+Shift+S)' : 'Chek chiqmadi: ' + (reason || 'printer javob bermadi') })
      })
    })
  } catch (e) { return { ok: false, error: 'Chek chiqmadi' } } finally { setTimeout(() => { if (!w.isDestroyed()) w.destroy() }, 500) }
})

// ------------------------------------------------------------------ menyu (ko'rinmaydi, faqat tugmalar)
function menu() {
  Menu.setApplicationMenu(Menu.buildFromTemplate([{
    label: 'Kassa',
    submenu: [
      { label: 'Yangilash', accelerator: 'F5', click: () => win && win.webContents.reload() },
      { label: "To'liq ekran", accelerator: 'F11', click: () => win && !win.isKiosk() && win.setFullScreen(!win.isFullScreen()) },
      { label: 'Sozlamalar', accelerator: 'CmdOrCtrl+Shift+S', click: () => openSetup() },
      { label: 'Tekshiruv oynasi', accelerator: 'CmdOrCtrl+Shift+I', click: () => win && win.webContents.toggleDevTools() },
      { label: 'Chiqish', accelerator: 'CmdOrCtrl+Shift+Q', click: () => app.quit() },
    ],
  }]))
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => { const w = win || setup; if (w) { if (w.isMinimized()) w.restore(); w.focus() } })
  app.whenReady().then(() => {
    loadCfg()
    menu()
    if (cfg.server) openMain()
    else openSetup()
  })
  app.on('window-all-closed', () => app.quit())
}
