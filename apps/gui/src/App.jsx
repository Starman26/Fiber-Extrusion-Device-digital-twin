import PlayBack from './components/PlayBack.jsx'
import Spectator from './components/Spectator.jsx'
import { watchCode } from './share.js'

// The title bar stands in for the window frame Electron hides (titleBarStyle
// 'hidden'); a web browser draws its own, so the bar is left out there.
const inElectron = navigator.userAgent.includes('Electron')
// ?s=CODE: this window is a viewer of a shared session, not the app
const watching = watchCode()

export default function App() {
  return (
    <div className="app">
      {inElectron && (
        <header className="topbar">
          <span className="topbar-title">Digital Twin Modeler</span>
        </header>
      )}
      <div className="workspace">
        {watching ? <Spectator code={watching} /> : <PlayBack />}
      </div>
    </div>
  )
}
