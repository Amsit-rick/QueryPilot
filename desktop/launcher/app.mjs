import { validateConnection } from './connection.mjs'

const form = document.querySelector('#connection-form')
const status = document.querySelector('#status')
const connect = document.querySelector('#connect')
const invoke = globalThis.__TAURI__?.core?.invoke
const mode = () => form.elements.mode.value

function message(text, kind = '') {
  status.textContent = String(text)
  status.dataset.kind = kind
}

function renderMode() {
  const local = mode() === 'local'
  document.querySelector('#server-fields').hidden = local
  document.querySelector('#local-fields').hidden = !local
  document.querySelector('#server-url').required = !local
  document.querySelector('#env-file').required = local
  connect.textContent = local ? '启动并打开工作台' : '连接工作台'
}

function busy(value) {
  for (const element of form.querySelectorAll('button, input')) element.disabled = value
  form.setAttribute('aria-busy', String(value))
}

for (const radio of form.querySelectorAll('[name=mode]')) radio.addEventListener('change', renderMode)
form.addEventListener('submit', async event => {
  event.preventDefault()
  try {
    if (!invoke) throw new Error('当前为界面预览，请从 QueryPilot 桌面客户端执行连接')
    const settings = validateConnection({mode: mode(), server_url: form.querySelector('#server-url').value, env_file: form.querySelector('#env-file').value})
    busy(true)
    message(settings.mode === 'local' ? '正在启动本机后端并等待就绪…' : '正在核验服务并打开工作台…')
    await invoke('connect_workspace', {settings})
    message('工作台已打开，可以使用原有账号登录。', 'success')
  } catch (error) {
    message(error instanceof Error ? error.message : String(error), 'error')
  } finally {
    busy(false)
  }
})

document.querySelector('#choose-config').addEventListener('click', async () => {
  try {
    if (!invoke) throw new Error('请在桌面客户端中选择文件')
    const path = await invoke('choose_config_file')
    if (path) document.querySelector('#env-file').value = path
  } catch (error) { message(String(error), 'error') }
})

document.querySelector('#stop-local').addEventListener('click', async () => {
  try {
    if (!invoke) throw new Error('当前为界面预览')
    busy(true)
    await invoke('stop_local_backend')
    message('已停止由此客户端启动的本机服务。', 'success')
  } catch (error) { message(String(error), 'error') } finally { busy(false) }
})

async function initialize() {
  if (!invoke) { message('界面预览模式：实际连接和进程管理仅在桌面客户端内可用。'); renderMode(); return }
  busy(true)
  try {
    const settings = await invoke('load_connection_settings')
    form.elements.mode.value = settings.mode
    document.querySelector('#server-url').value = settings.server_url || 'http://127.0.0.1:8000'
    document.querySelector('#env-file').value = settings.env_file || ''
    message('请选择运行方式，然后打开工作台。')
  } catch { message('无法读取已有设置，请重新填写连接信息。', 'error') }
  finally { renderMode(); busy(false) }
}
initialize()
