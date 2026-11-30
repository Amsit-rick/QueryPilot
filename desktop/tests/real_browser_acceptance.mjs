// Real browser + owned desktop backend. No API mocks, trace recordings,
// storage-state files, credential arguments or authentication screenshots.
import { createRequire } from 'node:module'
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const root = fileURLToPath(new URL('../../', import.meta.url))
const require = createRequire(path.join(root, 'frontend/package.json'))
const { chromium } = require('@playwright/test')
const args = process.argv.slice(2)
const argument = flag => args[args.indexOf(flag) + 1]
const ready = JSON.parse(readFileSync(argument('--ready-file'), 'utf8'))
const output = path.resolve(argument('--output'))
const base = new URL(ready.url)
if (base.protocol !== 'http:' || base.hostname !== '127.0.0.1' || base.username || base.password || base.search || base.hash || !['', '/'].includes(base.pathname)) throw new Error('E_ACCEPTANCE_ORIGIN')
const env = {}
for (const line of readFileSync(path.join(root, '.env'), 'utf8').split(/\r?\n/)) {
  const match = line.match(/^\s*([A-Za-z0-9_]+)\s*=\s*(.*)$/)
  if (match) env[match[1]] = match[2].trim().replace(/^(['"])(.*)\1$/, '$2')
}
mkdirSync(path.dirname(output), { recursive: true })
const report = { scope: 'real Chromium, real existing admin, actual desktop backend and model, local MySQL demo; no native WebView2 login automation', checks: [], refresh_http: [], turns: [] }
const check = (name, passed, evidence = {}) => {
  report.checks.push({ name, passed: Boolean(passed), ...evidence })
  if (!passed) throw new Error('E_BROWSER_ACCEPTANCE')
}
let browser, phase = 'launch'
try {
  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1440, height: 1000 } })
  const page = await context.newPage()
  page.on('response', response => {
    if (new URL(response.url()).pathname === '/api/v1/auth/refresh') report.refresh_http.push(response.status())
  })
  phase = 'real_login'
  await page.goto(new URL('/workspace', base).href)
  await page.getByPlaceholder('用户名', { exact: true }).fill(env.LOCAL_ADMIN_USERNAME || 'admin')
  await page.getByPlaceholder('密码', { exact: true }).fill(env.LOCAL_ADMIN_PASSWORD || '')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.getByRole('heading', { name: '你的数据，直接问。', exact: true }).waitFor({ timeout: 20000 })
  check('real_admin_login_ui', await page.getByRole('button', { name: /用户管理/ }).isVisible())
  const cookies = await context.cookies()
  check('refresh_cookie_secure_httponly', cookies.some(cookie => cookie.name === 'query_pilot_refresh' && cookie.httpOnly && cookie.secure && cookie.path === '/api/v1/auth'))
  check('no_auth_token_persisted_in_web_storage', await page.evaluate(() => [...Object.keys(localStorage), ...Object.keys(sessionStorage)].filter(key => /token|password|secret/i.test(key)).length === 0))
  phase = 'csrf'
  const denied = await page.evaluate(async () => (await fetch('/api/v1/tasks', { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: 'cookie-only CSRF negative case' }) })).status)
  check('cookie_only_mutation_without_csrf_denied', denied === 403)
  await page.getByRole('combobox', { name: '选择数据源', exact: true }).selectOption('mysql-main')

  async function ask(question, followUp) {
    const responsePromise = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/query/stream' && response.request().method() === 'POST', { timeout: 60000 })
    await page.locator('textarea').fill(question)
    await page.getByRole('button', { name: followUp ? '发送追问' : '执行查询', exact: true }).click()
    const response = await responsePromise
    // Chromium may evict a consumed streaming response from CDP. Verify the
    // rendered receipt, then read the same owned task through its real API.
    await page.locator('.usage-summary').nth(followUp ? 1 : 0).waitFor({ timeout: 60000 })
    const taskId = new URL(page.url()).searchParams.get('task')
    const authorization = (await response.request().allHeaders()).authorization
    const conversation = await context.request.get(new URL(`/api/v1/tasks/${taskId}/conversation`, base).href, { headers: { Authorization: authorization } })
    const result = (await conversation.json()).turns?.at(-1)?.result
    check(followUp ? 'follow_up_stream_result' : 'initial_stream_result', response.status() === 200 && Boolean(result) && !result.error)
    report.turns.push({ task_id: result.task_id, columns: result.columns, row_count: result.row_count, usage: result.usage, has_export_params: Object.keys(result.params || {}).length > 0, datasource_id: result.datasource_id })
    await page.getByRole('button', { name: '发送追问', exact: true }).waitFor()
    return result
  }
  phase = 'first_model_query'
  const first = await ask('请统计销售额不低于4000的销售记录，按区域分组，给出笔数与销售额合计，并按合计从高到低排序。', false)
  check('real_provider_usage_visible', first.usage?.usage_source === 'provider' && first.usage?.total_tokens > 0)
  phase = 'second_model_query'
  const second = await ask('只保留华东区域，其余统计口径不变。', true)
  check('same_task_multi_turn', first.task_id === second.task_id && second.row_count === 1 && second.columns.length === 3)
  phase = 'chart'
  await page.getByTestId('chart-kind-select').last().selectOption('column')
  await page.getByTestId('chart-configurator').last().locator('svg').waitFor()
  check('column_chart_svg_rendered', await page.getByTestId('chart-configurator').last().locator('svg').isVisible())
  await page.screenshot({ path: path.join(path.dirname(output), 'real-workspace.png'), fullPage: false })

  phase = 'parameterized_csv_export'
  check('export_action_only_on_latest_successful_turn',
    await page.locator('.conversation-turn').first().getByRole('button', { name: '导出 CSV', exact: true }).count() === 0 &&
    await page.locator('.conversation-turn').last().getByRole('button', { name: '导出 CSV', exact: true }).isVisible())
  const exportRequestPromise = page.waitForRequest(request => new URL(request.url()).pathname === '/api/v1/export' && request.method() === 'POST')
  await page.locator('.conversation-turn').last().getByRole('button', { name: '导出 CSV', exact: true }).click()
  const exportRequest = (await exportRequestPromise).postDataJSON()
  check('csv_uses_owned_result_reference', exportRequest.datasource === 'mysql-main' && exportRequest.task_id === second.task_id && Boolean(exportRequest.result_trace_id) && !exportRequest.params && !exportRequest.sql, { datasource: exportRequest.datasource })
  const link = page.getByRole('link', { name: /下载 CSV/ }).last()
  await link.waitFor({ timeout: 20000 })
  const downloadPromise = page.waitForEvent('download')
  await link.click()
  const download = await downloadPromise
  const csvPath = path.join(path.dirname(output), 'real-ui-export.csv')
  await download.saveAs(csvPath)
  const csv = readFileSync(csvPath, 'utf8')
  check('csv_download_contains_authorized_result', csv.includes('华东') && csv.trim().split(/\r?\n/).length === 2)

  phase = 'cookie_refresh_and_history_restore'
  await page.reload()
  await page.getByRole('button', { name: /用户管理/ }).waitFor({ timeout: 20000 })
  await page.locator('.usage-summary').nth(1).waitFor({ timeout: 20000 })
  check('cookie_refresh_after_reload', report.refresh_http.includes(200))
  check('both_turns_restored_after_reload', await page.locator('.usage-summary').count() === 2)
  phase = 'restored_parameterized_csv_export'
  await page.getByRole('button', { name: '导出 CSV', exact: true }).last().click()
  await page.getByRole('link', { name: /下载 CSV/ }).last().waitFor({ timeout: 20000 })
  check('csv_export_after_history_restore', true)

  phase = 'logout'
  await page.getByRole('button', { name: '退出账号', exact: true }).click()
  await page.getByPlaceholder('用户名', { exact: true }).waitFor()
  await page.reload()
  await page.getByPlaceholder('用户名', { exact: true }).waitFor()
  check('logout_removes_refresh_cookie', !(await context.cookies()).some(cookie => cookie.name === 'query_pilot_refresh'))
  check('logout_stays_logged_out_after_reload', await page.getByRole('button', { name: '登录', exact: true }).isVisible())
  report.status = 'passed'
} catch (error) {
  report.status = 'failed'
  report.failed_phase = phase
  report.error_type = error.constructor?.name || 'Error'
  let operation = String(error.message || '').split('\n')[0]
  for (const [name, value] of Object.entries(env)) {
    if (/password|secret|key|token/i.test(name) && value.length > 5) operation = operation.split(value).join('[redacted]')
  }
  report.error_operation = operation.replace(/Bearer\s+\S+/gi, 'Bearer [redacted]').slice(0, 300)
} finally {
  await browser?.close()
  report.passed = report.checks.filter(check => check.passed).length
  report.failed = report.checks.filter(check => !check.passed).length + (report.status === 'failed' && !report.checks.some(check => !check.passed) ? 1 : 0)
  writeFileSync(output, JSON.stringify(report, null, 2))
  console.log(JSON.stringify({ status: report.status, passed: report.passed, failed: report.failed, failed_phase: report.failed_phase }))
  process.exitCode = report.status === 'passed' ? 0 : 1
}
