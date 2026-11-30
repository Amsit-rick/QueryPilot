export async function probeServiceReadiness(base, {
  fetchImpl = globalThis.fetch, signal, timeoutMs = 4000,
} = {}) {
  const controller = new AbortController()
  const abort = () => controller.abort()
  if (signal?.aborted) controller.abort()
  else signal?.addEventListener('abort', abort, { once: true })
  const timer = setTimeout(abort, timeoutMs)
  try {
    const response = await fetchImpl(String(base).replace(/\/+$/, '') + '/ready', {
      signal: controller.signal, cache: 'no-store', redirect: 'error',
    })
    const body = await response.json().catch(() => null)
    const checks = body?.detail && typeof body.detail === 'object' ? body.detail : body
    if (response.ok && checks?.status === 'ready'
      && checks?.database?.connected === true
      && !(checks?.redis?.required && checks.redis.connected !== true)) {
      return { ready: true, state: 'ready', message: '就绪' }
    }
    const message = response.status === 503 && checks?.database?.connected === false
      ? '数据库未连接，请检查数据库服务'
      : response.status === 503 && checks?.redis?.required && checks.redis.connected !== true
        ? 'Redis 未连接，请检查 Redis 服务' : '服务尚未就绪'
    return { ready: false, state: 'unavailable', message }
  } catch {
    return { ready: false, state: 'offline', message: '后端无法连接或检查超时' }
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

export function createServiceReadinessMonitor({
  base, onChange, fetchImpl = globalThis.fetch,
  intervalMs = 5000, timeoutMs = 4000,
  schedule = setTimeout, unschedule = clearTimeout,
}) {
  let running = false
  let inFlight = false
  let timer = null
  let controller = null
  let generation = 0
  async function check() {
    if (!running || inFlight) return
    inFlight = true
    const current = generation
    const request = new AbortController()
    controller = request
    try {
      const status = await probeServiceReadiness(base, {
        fetchImpl, signal: request.signal, timeoutMs,
      })
      if (running && current === generation) onChange(status)
    } finally {
      if (controller === request) controller = null
      inFlight = false
      if (running) timer = schedule(check, intervalMs)
    }
  }
  return {
    start() {
      if (running) return
      running = true
      generation += 1
      void check()
    },
    stop() {
      running = false
      generation += 1
      if (timer !== null) unschedule(timer)
      timer = null
      controller?.abort()
      controller = null
    },
  }
}
