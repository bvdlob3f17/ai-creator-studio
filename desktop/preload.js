const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('desktopAPI', {
  isDesktop: true,
  platform: process.platform,
  minimize: () => ipcRenderer.send('win:minimize'),
  maximize: () => ipcRenderer.send('win:maximize'),
  close: () => ipcRenderer.send('win:close'),
  isMaximized: () => ipcRenderer.invoke('win:isMaximized'),
  onMaximizeChange: (cb) => {
    const fn = (_, v) => cb(v)
    ipcRenderer.on('win:maximized', fn)
    return () => ipcRenderer.removeListener('win:maximized', fn)
  },
  selectDirectory: () => ipcRenderer.invoke('dialog:selectDir'),
  openPath: (p) => ipcRenderer.invoke('shell:openPath', p),
  showItemInFolder: (p) => ipcRenderer.invoke('shell:showItemInFolder', p),
  openExternal: (u) => ipcRenderer.invoke('shell:openExternal', u),
  notify: (title, body) => ipcRenderer.send('app:notify', { title, body }),
  reload: () => ipcRenderer.send('app:reload'),
})
