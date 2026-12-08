import { Component } from 'react'

/** Shows the error of a failed render, with a reload button, instead of a blank window. */
export default class CrashScreen extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    const detail = String(error.stack || error)
    return (
      <div className="crash">
        <h1>The app hit an error</h1>
        <p>Recorded runs stay in outputs/. Copy the text below to report it.</p>
        <pre>{detail}</pre>
        <div className="crash-actions">
          <button type="button" className="playback-pill" onClick={() => navigator.clipboard.writeText(detail)}>Copy error</button>
          <button type="button" className="playback-pill" onClick={() => window.location.reload()}>Reload</button>
        </div>
      </div>
    )
  }
}
