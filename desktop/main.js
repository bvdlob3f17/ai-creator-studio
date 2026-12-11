const { app, BrowserWindow, ipcMain, dialog, shell, Tray, Menu, nativeImage, Notification } = require('electron')
const { spawn } = require('child_process')
const http = require('http')
const fs = require('fs')
const path = require('path')

const URL = 'http://127.0.0.1:8000'

function findRoot() {
  const cands = []
  if (process.env.ACS_ROOT) cands.push(process.env.ACS_ROOT)
  cands.push(__dirname, path.dirname(process.execPath), process.cwd())
  for (const start of cands) {
    let d = path.resolve(start)
    for (let i = 0; i < 8; i++) {
      if (fs.existsSync(path.join(d, 'backend', 'main.py'))) return d
      const p = path.dirname(d)
      if (p === d) break
      d = p
    }
  }
  return null
}

const ROOT = findRoot()
const LOG_DIR = ROOT ? path.join(ROOT, 'data', 'logs') : app.getPath('userData')
try { fs.mkdirSync(LOG_DIR, { recursive: true }) } catch { /* ignore */ }
const DESKTOP_LOG = path.join(LOG_DIR, 'desktop.log')

function log(msg) {
  try { fs.appendFileSync(DESKTOP_LOG, `[${new Date().toISOString()}] ${msg}\n`) } catch { /* ignore */ }
}
process.on('uncaughtException', (e) => { log(`uncaughtException: ${e && e.stack || e}`) })

let mainWin = null
let tray = null
let backendProc = null
let startedBackend = false
let quitting = false
let trayMode = false

const gotLock = app.requestSingleInstanceLock()
if (!gotLock) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (mainWin) {
      if (mainWin.isMinimized()) mainWin.restore()
      mainWin.show()
      mainWin.focus()
    }
  })
}

function checkHealth() {
  return new Promise((resolve) => {
    const req = http.get(`${URL}/api/health`, { timeout: 1500 }, (res) => {
      res.resume()
      resolve(res.statusCode === 200)
    })
    req.on('error', () => resolve(false))
    req.on('timeout', () => { req.destroy(); resolve(false) })
  })
}

async function ensureBackend() {
  if (await checkHealth()) { log('attached to existing backend'); return }
  if (!ROOT) throw new Error('未找到项目目录（缺少 backend/main.py）。请把应用放在 ai-creator-studio 项目内，或设置环境变量 ACS_ROOT。')
  const py = path.join(ROOT, 'backend', '.venv', 'Scripts', 'python.exe')
  if (!fs.existsSync(py)) throw new Error(`未找到 Python 虚拟环境：${py}\n请先运行项目根目录的 start.bat 初始化环境。`)
  const out = fs.openSync(path.join(LOG_DIR, 'uvicorn.log'), 'a')
  backendProc = spawn(py, ['-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000'], {
    cwd: ROOT, stdio: ['ignore', out, out], windowsHide: true,
  })
  startedBackend = true
  log(`spawned backend pid=${backendProc.pid}`)
  for (let i = 0; i < 75; i++) {
    if (await checkHealth()) { log('backend healthy'); return }
    await new Promise((r) => setTimeout(r, 400))
  }
  throw new Error('后端服务启动超时，请查看 data/logs/uvicorn.log')
}

function stopBackend() {
  if (startedBackend && backendProc && !backendProc.killed) {
    try {
      if (process.platform === 'win32') spawn('taskkill', ['/PID', String(backendProc.pid), '/T', '/F'], { windowsHide: true })
      else backendProc.kill('SIGTERM')
    } catch { /* ignore */ }
  }
  backendProc = null
  startedBackend = false
}

async function reloadFresh() {
  if (!mainWin || mainWin.isDestroyed()) return
  try {
    await mainWin.webContents.session.clearCache()
  } catch { /* ignore */ }
  mainWin.webContents.reloadIgnoringCache()
}

async function restartBackendAndReload() {
  stopBackend()
  if (process.platform === 'win32') {
    try {
      const { execSync } = require('child_process')
      execSync(
        'powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like \'*backend\\\\.venv\\\\Scripts\\\\python.exe\' -and $_.CommandLine -like \'*uvicorn*\' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"',
        { windowsHide: true }
      )
    } catch { /* ignore */ }
  }
  await new Promise((r) => setTimeout(r, 800))
  await ensureBackend()
  await reloadFresh()
}

const SPLASH = `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><html><body style="margin:0;height:100vh;display:grid;place-items:center;font-family:'Microsoft YaHei',sans-serif;background:linear-gradient(135deg,#F5F6FC,#EEF0FF);color:#16182E;-webkit-app-region:drag"><div style="text-align:center"><div style="width:56px;height:56px;margin:0 auto 14px;border-radius:16px;background:linear-gradient(135deg,#6D5EF5,#9B5CF6);color:#fff;font-weight:900;font-size:22px;display:grid;place-items:center;box-shadow:0 10px 25px rgba(109,94,245,.35)">AI</div><div style="font-size:18px;font-weight:700">AI Creator Studio</div><div style="font-size:13px;color:#6C708C;margin-top:6px">正在启动本地工作台与 CLI Agent 引擎…</div></div></body></html>`)}`

function iconImage() {
  const p = path.join(__dirname, 'icon.png')
  return fs.existsSync(p) ? nativeImage.createFromPath(p) : undefined
}

function createWindow() {
  mainWin = new BrowserWindow({
    width: 1440, height: 900, minWidth: 1180, minHeight: 740,
    title: 'AI Creator Studio', show: true, frame: false, backgroundColor: '#F5F6FC',
    icon: iconImage(),
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false },
  })
  mainWin.loadURL(SPLASH)
  mainWin.show()
  mainWin.focus()
  mainWin.on('maximize', () => mainWin.webContents.send('win:maximized', true))
  mainWin.on('unmaximize', () => mainWin.webContents.send('win:maximized', false))
  mainWin.webContents.on('before-input-event', (event, input) => {
    if (input.type === 'keyDown' && (input.key === 'F5' || ((input.control || input.meta) && input.shift && input.key.toLowerCase() === 'r'))) {
      event.preventDefault()
      reloadFresh()
    }
  })
  mainWin.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: 'deny' } })
  mainWin.on('close', (e) => {
    if (!quitting && trayMode) { e.preventDefault(); mainWin.hide() }
  })
  mainWin.on('closed', () => { mainWin = null })
}

function createTray() {
  const img = iconImage()
  if (!img) return
  tray = new Tray(img.resize({ width: 24, height: 24 }))
  tray.setToolTip('AI Creator Studio')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '显示窗口', click: () => { mainWin?.show(); mainWin?.focus() } },
    { label: '刷新界面（清除缓存）', click: () => { reloadFresh() } },
    { label: '重启后端并刷新', click: () => { restartBackendAndReload().catch((e) => log(`restart err: ${e}`)) } },
    { label: '在浏览器打开网页版 (127.0.0.1:8000)', click: () => shell.openExternal(URL) },
    { label: '最小化到托盘（关闭按钮不退出）', type: 'checkbox', checked: false, click: (m) => { trayMode = m.checked } },
    { type: 'separator' },
    { label: '退出 AI Creator Studio', click: () => { quitting = true; app.quit() } },
  ]))
  tray.on('double-click', () => { mainWin?.show(); mainWin?.focus() })
}

app.whenReady().then(async () => {
  log(`app ready; ROOT=${ROOT}; execPath=${process.execPath}`)
  createWindow()
  createTray()
  try {
    await ensureBackend()
    if (mainWin && !mainWin.isDestroyed()) {
      try { await mainWin.webContents.session.clearCache() } catch { /* ignore */ }
      mainWin.loadURL(URL)
    }
  } catch (err) {
    log(`startup error: ${err}`)
    dialog.showErrorBox('AI Creator Studio 启动失败', String(err.message || err))
    quitting = true
    app.quit()
  }
})

app.on('before-quit', () => { quitting = true; stopBackend() })
app.on('window-all-closed', () => { quitting = true; app.quit() })

ipcMain.on('win:minimize', () => mainWin?.minimize())
ipcMain.on('win:maximize', () => (mainWin?.isMaximized() ? mainWin.unmaximize() : mainWin?.maximize()))
ipcMain.on('win:close', () => mainWin?.close())
ipcMain.handle('win:isMaximized', () => mainWin?.isMaximized() ?? false)
ipcMain.handle('dialog:selectDir', async () => {
  const r = await dialog.showOpenDialog(mainWin, { properties: ['openDirectory'] })
  return r.canceled ? null : r.filePaths[0]
})
ipcMain.handle('shell:openPath', (_, p) => shell.openPath(p))
ipcMain.handle('shell:showItemInFolder', (_, p) => shell.showItemInFolder(p))
ipcMain.handle('shell:openExternal', (_, u) => shell.openExternal(u))
ipcMain.on('app:notify', (_, { title, body }) => { if (Notification.isSupported()) new Notification({ title, body }).show() })
ipcMain.on('app:reload', () => { reloadFresh() })
