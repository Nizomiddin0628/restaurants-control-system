/** Sozlamalar oynasi (mahalliy fayl) uchun. */
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('setup', {
  get: () => ipcRenderer.invoke('cfg:get'),
  printers: () => ipcRenderer.invoke('cfg:printers'),
  test: (url) => ipcRenderer.invoke('cfg:test', String(url || '')),
  save: (c) => ipcRenderer.invoke('cfg:save', c),
  unlock: (pin) => ipcRenderer.invoke('cfg:unlock', String(pin || '')),
  quit: () => ipcRenderer.invoke('app:quit'),
})
