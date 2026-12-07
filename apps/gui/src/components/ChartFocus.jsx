import { useEffect } from 'react'

const quoted = (value) => `"${value.replace(/["\\]/g, '\\$&')}"`

// Marks the chart (or section) of `board` that the cursor of the charts code is in. A style rule instead of a prop, so
// the mark survives the charts being redrawn. A chart that is not on screen (heat map in its place, no data, folded
// section) marks its section.
export default function ChartFocus({ board, focus }) {
  const mine = focus && (board === 'reaction' ? focus.dashboard === 'reaction' : focus.dashboard !== 'reaction')
  const root = `[data-board=${quoted(board)}]`
  const section = mine && focus.section ? `${root} [data-section=${quoted(focus.section)}]` : ''
  const chart = mine && focus.chart ? `${root} [data-chart=${quoted(focus.chart)}]` : ''
  const fallback = section && chart ? `${section}:not(:has([data-chart=${quoted(focus.chart)}]))` : section
  const selector = [chart, fallback].filter(Boolean).join(', ')

  useEffect(() => {
    if (selector) document.querySelector(selector)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [selector])

  if (!selector) return null
  return <style>{`${selector} { outline: 1px solid #6b6b70; outline-offset: 3px; border-radius: 2px; background: #f1f1f3; box-shadow: 0 0 0 3px #f1f1f3; }`}</style>
}
