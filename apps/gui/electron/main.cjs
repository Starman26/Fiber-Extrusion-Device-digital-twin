const path = require('path')
const { app, BrowserWindow, Menu } = require('electron')

const icon = path.join(__dirname, '..', 'assets', 'Digital_Twin_Modelator.ico')

const createWindow = () => {
  const win = new BrowserWindow({
    width: 1100,
    height: 720,
    minWidth: 640,
    minHeight: 420,
    title: 'Digital Twin Modeler',
    icon,
    backgroundColor: '#ffffff',
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false
    }
  })

  win.loadURL('http://127.0.0.1:5173')
}

app.whenReady().then(() => {
  app.setAppUserModelId('digital.twin.modeler')
  Menu.setApplicationMenu(null)
  createWindow()
})

app.on('window-all-closed', () => {
  app.quit()
})
