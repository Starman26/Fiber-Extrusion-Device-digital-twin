import { useEffect, useState } from 'react'

// Agent skeletons (/api/agents), shared by the Agents tab and the workflow editor
let cache = null
const listeners = new Set()
const publish = (data) => { cache = data; for (const fn of listeners) fn(data) }
export const refreshAgents = () => fetch('/api/agents').then((res) => res.json()).then(publish).catch((error) => publish({ ok: false, agents: [], error: error.message }))

export function useAgentSkeletons() {
  const [data, setData] = useState(cache)
  useEffect(() => {
    listeners.add(setData)
    if (!cache) refreshAgents()
    return () => listeners.delete(setData)
  }, [])
  return data
}

