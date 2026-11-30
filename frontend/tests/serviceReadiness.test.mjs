import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { probeServiceReadiness, createServiceReadinessMonitor } from '../src/lib/serviceReadiness.mjs'
const reply = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => body })
const ready = { status: 'ready', database: { connected: true }, redis: { required: false } }
const tick = () => new Promise(resolve => setImmediate(resolve))

test('health 200 must not mask readiness 503', async () => {
  const urls = []
  const result = await probeServiceReadiness('http://localhost:8001/', {
    fetchImpl: async url => {
      urls.push(url)
      return url.endsWith('/health') ? reply(200, { status: 'ok' })
        : reply(503, { detail: { status: 'not_ready', database: { connected: false } } })
    },
  })
  assert.deepEqual(urls, ['http://localhost:8001/ready'])
  assert.equal(result.ready, false)
  assert.match(result.message, /数据库/)
})
test('ready accepts required dependencies and optional Redis', async () => {
  assert.equal((await probeServiceReadiness('', { fetchImpl: async () => reply(200, ready) })).ready, true)
})
test('required Redis fails closed', async () => {
  const result = await probeServiceReadiness('', {
    fetchImpl: async () => reply(503, { detail: { status: 'not_ready', redis: { required: true, connected: false } } }),
  })
  assert.equal(result.ready, false)
  assert.match(result.message, /Redis/)
})
test('malformed and inconsistent 200 responses fail closed', async () => {
  for (const body of [null, '<html>not API</html>', { status: 'ready' }, { status: 'ok', database: { connected: true } }, { status: 'ready', database: { connected: false } }]) {
    assert.equal((await probeServiceReadiness('', { fetchImpl: async () => reply(200, body) })).ready, false)
  }
})
test('raw server errors never reach the UI', async () => {
  const result = await probeServiceReadiness('', { fetchImpl: async () => reply(503, { detail: { error: 'private-secret' } }) })
  assert.equal(JSON.stringify(result).includes('private-secret'), false)
})
test('timeout aborts the request', async () => {
  const result = await probeServiceReadiness('', {
    timeoutMs: 5,
    fetchImpl: (_url, { signal }) => new Promise((_resolve, reject) =>
      signal.addEventListener('abort', () => reject(new Error('abort')), { once: true })),
  })
  assert.equal(result.state, 'offline')
})
test('outage, recovery and later outage update without overlapping requests', async () => {
  const seen = []; const queue = []
  let calls = 0; let active = 0; let maxActive = 0
  const monitor = createServiceReadinessMonitor({
    base: '', onChange: status => seen.push(status.ready),
    fetchImpl: async () => {
      active++; maxActive = Math.max(maxActive, active)
      const healthy = ++calls === 2
      await tick(); active--
      return healthy ? reply(200, ready) : reply(503, { detail: { status: 'not_ready' } })
    },
    schedule: callback => { queue.push(callback); return callback },
    unschedule: () => {},
  })
  try {
    monitor.start(); monitor.start()
    await tick(); await tick()
    await queue.shift()()
    await queue.shift()()
    assert.deepEqual(seen, [false, true, false])
    assert.equal(calls, 3)
    assert.equal(maxActive, 1)
  } finally { monitor.stop() }
})
test('unmount aborts in-flight work without stale updates or new timers', async () => {
  let aborted = false; let updates = 0; let timers = 0
  const monitor = createServiceReadinessMonitor({
    base: '', onChange: () => updates++,
    fetchImpl: (_url, { signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => { aborted = true; reject(new Error('stopped')) }, { once: true })
    }),
    schedule: () => { timers++; return 1 },
  })
  monitor.start(); monitor.stop()
  await tick()
  assert.equal(aborted, true); assert.equal(updates, 0); assert.equal(timers, 0)
})
test('App owns readiness lifecycle and workspace guards submission', () => {
  const app = readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8')
  const workspace = readFileSync(new URL('../src/components/WorkspacePage.vue', import.meta.url), 'utf8')
  const composer = readFileSync(new URL('../src/components/QueryComposer.vue', import.meta.url), 'utf8')
  assert.match(app, /createServiceReadinessMonitor/)
  assert.match(app, /onUnmounted\(/)
  assert.match(workspace, /:can-continue="canContinue && apiOnline"/)
  assert.match(workspace, /@submit="apiOnline && emit\('submit'\)"/)
  assert.match(composer, /@keydown.ctrl.enter.prevent="props.canContinue && !props.loading && emit\('submit'\)"/)
})
