// The trusted same-origin server document supplies this marker. Keep cookie
// refresh and CSRF on the same origin as the packaged workspace.
export function resolveApiBase({ document: doc, configured = '', development = false } = {}) {
  const hosted = doc?.querySelector('meta[name="query-pilot-api-base"]')
  if (hosted && hosted.getAttribute('content') === '') return ''
  return configured || (development ? '' : 'http://127.0.0.1:8000')
}
