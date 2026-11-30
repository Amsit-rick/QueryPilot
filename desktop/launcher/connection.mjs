export function validateConnection(input) {
  if (!['attach', 'local'].includes(input.mode)) throw new Error('请选择有效的运行方式')
  if (input.mode === 'local') {
    const envFile = String(input.env_file || '').trim()
    if (!envFile || envFile.length > 4096 || !/^(?:[a-z]:[\\/]|\\\\|\/)/i.test(envFile) || /[\u0000\r\n]/.test(envFile)) throw new Error('请选择已有的后端配置文件，并使用完整路径')
    return {mode: 'local', server_url: '', env_file: envFile}
  }
  let url
  if (String(input.server_url || '').length > 2048) throw new Error('服务地址过长')
  try { url = new URL(String(input.server_url || '').trim()) } catch { throw new Error('请输入完整的服务地址') }
  const loopback = url.hostname === 'localhost' || url.hostname === '127.0.0.1' || url.hostname === '[::1]'
  if (url.username || url.password || url.search || url.hash || !['', '/'].includes(url.pathname)) throw new Error('请填写不含账号、参数或页面路径的服务根地址')
  if (url.protocol !== 'https:' && !(loopback && url.protocol === 'http:')) throw new Error('远程连接必须使用 HTTPS；本机回环地址可以使用 HTTP')
  return {mode: 'attach', server_url: url.origin, env_file: ''}
}
