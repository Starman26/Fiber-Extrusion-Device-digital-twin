// What someone who only watches a run must not see: which failure is on. Used for the viewers of a shared session
// (share.js strips the rows before they leave) and for the Tester view of this computer (PlaybackTwin strips what it draws).
// Hidden: the fault columns, the twin without the failure (*_healthy) and the labels of the run (they name the fault).
export const HIDDEN = /^(fault|fault_twin|fault_id)$|_healthy$/

/** The data of a run (liveStore.toData) without what names the failure. */
export function scrubData(data) {
  if (!data) return data
  const series = {}
  for (const [key, values] of Object.entries(data.series || {})) if (!HIDDEN.test(key)) series[key] = values
  return { ...data, series, labels: [], events: [], fail_t: null }
}
