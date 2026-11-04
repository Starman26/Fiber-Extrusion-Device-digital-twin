import PlayBack from './components/PlayBack.jsx'

export default function App() {
  return (
    <div className="app">
      <header className="topbar">
        <span className="topbar-title">Digital Twin Modeler</span>
      </header>
      <div className="workspace">
        <PlayBack />
      </div>
    </div>
  )
}
