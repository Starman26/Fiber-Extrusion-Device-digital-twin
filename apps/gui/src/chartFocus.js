// Which chart of a twin/charts file the text cursor is in: { dashboard, section, chart } or null.
// dashboard is "playback" or "reaction" inside build_<name>_dashboard, else ''. chart is '' on the lines of a section.

// Same length as the source, with strings and comments blanked so their brackets and words do not count
const blank = (text) => text.replace(/"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?|#[^\n]*/g,
  (found) => found.replace(/[^\n]/g, ' '))

function closing(code, open) {
  let depth = 0
  for (let i = open; i < code.length; i += 1) {
    if (code[i] === '(') depth += 1
    else if (code[i] === ')' && (depth -= 1) === 0) return i
  }
  return code.length
}

const lineStart = (text, at) => text.lastIndexOf('\n', at - 1) + 1
const lineEnd = (text, at) => { const i = text.indexOf('\n', at); return i < 0 ? text.length : i }
const title = (text, open) => /^\s*(["'])(.*?)\1/.exec(text.slice(open + 1))?.[2]

// Calls of `name(` whose first argument is a string
function calls(text, code, name) {
  return [...code.matchAll(new RegExp(`\\b${name}\\(`, 'g'))].map((match) => {
    const open = match.index + match[0].length - 1
    return { title: title(text, open), start: match.index, end: closing(code, open) }
  }).filter((call) => call.title !== undefined)
}

export function chartAt(source, offset) {
  const text = source.replace(/\r/g, ' ')
  const code = blank(text)
  const tops = [...code.matchAll(/^(?=[^\s)\]}])/gm)].map((match) => match.index)
  const functions = [...code.matchAll(/^def (\w+)/gm)].map((match) => ({
    name: match[1], start: match.index, end: tops.find((at) => at > match.index) ?? text.length,
  }))
  const functionAt = (at) => functions.find((f) => at >= f.start && at < f.end)
  const charts = calls(text, code, 'Chart')
  const sections = calls(text, code, 'add_section')
  const fn = functionAt(offset)
  const dashboard = /^build_(\w+?)_dashboard$/.exec(fn?.name || '')?.[1] || ''

  const sectionBefore = (at) => {
    const scope = functionAt(at)
    return sections.filter((s) => scope && s.start >= scope.start && s.start <= at).pop()?.title || ''
  }
  // The section of a chart declared in its own function is the one where that function is added
  const found = (chart, at = chart.start) => {
    let section = sectionBefore(at)
    const home = functionAt(chart.start)
    if (!section && home) {
      const added = new RegExp(`add_chart\\(\\s*${home.name}\\(`).exec(code)
      if (added) section = sectionBefore(added.index)
    }
    return { dashboard, section, chart: chart.title }
  }

  const inside = charts.find((c) => offset >= lineStart(text, c.start) && offset <= lineEnd(text, c.end))
  if (inside) return found(inside)
  if (!fn) return null

  const line = code.slice(lineStart(text, offset), lineEnd(text, offset))
  const added = /add_chart\(\s*(\w+)\(/.exec(line)
  const factory = added && functions.find((f) => f.name === added[1])
  const made = factory && charts.find((c) => c.start >= factory.start && c.start < factory.end)
  if (made) return found(made, offset)

  const own = charts.filter((c) => c.start >= fn.start && c.start < fn.end)
  if (own.length === 1 && !sections.some((s) => s.start >= fn.start && s.start < fn.end)) return found(own[0])

  const section = sectionBefore(lineEnd(text, offset))
  return section ? { dashboard, section, chart: '' } : null
}
