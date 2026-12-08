const fs = require('fs')
const path = require('path')
const { app, BrowserWindow, Menu, dialog } = require('electron')
const { startServer } = require('./server.cjs')
const { killAll } = require('./api.cjs')

const icon = path.join(__dirname, '..', 'assets', 'Digital_Twin_Modelator.ico')
let server = null

const createWindow = (url) => {
  const win = new BrowserWindow({
    width: 1100,
    height: 720,
    minWidth: 640,
    minHeight: 420,
    title: 'Digital Twin Modeler',
    icon: fs.existsSync(icon) ? icon : undefined,
    backgroundColor: '#ffffff',
    autoHideMenuBar: true,
    titleBarStyle: 'hidden',
    titleBarOverlay: {
      color: '#ffffff',
      symbolColor: '#3a3a3a',
      height: 24
    },
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false
    }
  })
  win.webContents.on('render-process-gone', (_event, details) => {
    if (details.reason === 'clean-exit') return
    console.error(`[window] render process gone: ${details.reason} (code ${details.exitCode})`)
    dialog.showMessageBox(win, {
      type: 'error',
      message: 'The window stopped working',
      detail: `Reason: ${details.reason} (code ${details.exitCode}). Recorded runs stay in outputs/.`,
      buttons: ['Reload', 'Close']
    }).then(({ response }) => (response === 0 ? win.reload() : win.close()))
  })
  win.loadURL(url)
}

app.whenReady().then(async () => {
  app.setAppUserModelId('digital.twin.modeler')
  Menu.setApplicationMenu(null)

  if (!app.isPackaged) {
    createWindow('http://127.0.0.1:5199')
    return
  }

  const root = path.join(process.resourcesPath, 'backend')
  const python = path.join(process.resourcesPath, 'python', 'python.exe')
  const staticDir = path.join(app.getAppPath(), 'dist')
  if (!fs.existsSync(python) || !fs.existsSync(staticDir)) {
    dialog.showErrorBox('Digital Twin Modeler', 'The application files are incomplete. Install it again.')
    app.quit()
    return
  }
  try {
    server = await startServer({ root, python, staticDir })
  } catch (error) {
    dialog.showErrorBox('Digital Twin Modeler', error.message)
    app.quit()
    return
  }
  const { port } = server.address()
  createWindow(`http://127.0.0.1:${port}`)
})

app.on('before-quit', () => {
  killAll()
  if (server) server.close()
})

app.on('window-all-closed', () => {
  app.quit()
})
