export const APPEARANCE_KEY = 'query-pilot-appearance'
const modes = ['system', 'light', 'dark']
const labels = { system: '跟随系统', light: '浅色', dark: '深色' }

export function createAppearanceController(options = {}) {
  let storage = options.storage
  try { if (storage === undefined) storage = globalThis.localStorage } catch { storage = null }
  const document = options.document ?? globalThis.document
  let media = options.media
  try { if (media === undefined) media = globalThis.matchMedia?.('(prefers-color-scheme: dark)') } catch { media = null }
  let preference = 'system'
  let active = false
  try {
    const saved = storage?.getItem(APPEARANCE_KEY)
    if (modes.includes(saved)) preference = saved
  } catch { /* Local preferences are optional. */ }
  function apply() {
    const resolved = preference === 'system' ? (media?.matches ? 'dark' : 'light') : preference
    if (document?.documentElement) {
      document.documentElement.dataset.theme = resolved
      document.documentElement.style.colorScheme = resolved
    }
    options.onChange?.({ preference, resolved, label: labels[preference] })
  }
  function onSystemChange() { if (active && preference === 'system') apply() }
  function set(mode) {
    preference = modes.includes(mode) ? mode : 'system'
    try { storage?.setItem(APPEARANCE_KEY, preference) } catch { /* No authentication data is stored. */ }
    if (active) apply()
  }
  return {
    start() {
      if (active) return
      active = true
      if (media?.addEventListener) media.addEventListener('change', onSystemChange)
      else media?.addListener?.(onSystemChange)
      apply()
    },
    cycle() { set(modes[(modes.indexOf(preference) + 1) % modes.length]) },
    set,
    stop() {
      active = false
      if (media?.removeEventListener) media.removeEventListener('change', onSystemChange)
      else media?.removeListener?.(onSystemChange)
    },
  }
}
