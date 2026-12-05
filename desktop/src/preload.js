/** Kassa sahifasiga beriladigan yagona imkoniyatlar: chekni printerga chiqarish va sozlamalarni ochish. */
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('restoposDesktop', {
  version: 1,
  printHtml: (html) => ipcRenderer.invoke('print:html', String(html || '')),
  openSettings: () => ipcRenderer.invoke('app:settings'),
  retry: () => ipcRenderer.invoke('app:retry'),
})
