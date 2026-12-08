import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/inter/400.css'
import '@fontsource/inter/600.css'
import '@fontsource/raleway/400.css'
import '@fontsource/raleway/400-italic.css'
import '@fontsource/raleway/500.css'
import '@fontsource/raleway/600.css'
import '@fontsource/raleway/700.css'
import App from './App.jsx'
import CrashScreen from './components/CrashScreen.jsx'
import './index.css'
import { connectCloud } from './experiments.js'

// The database of the open project is read first: views check `cloud` while they render
connectCloud().finally(() => {
  createRoot(document.getElementById('root')).render(
    <StrictMode>
      <CrashScreen>
        <App />
      </CrashScreen>
    </StrictMode>
  )
})
