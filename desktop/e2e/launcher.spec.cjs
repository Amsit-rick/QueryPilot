const {test,expect} = require('../../frontend/node_modules/@playwright/test')

async function nativeMock(page,{fail=false}={}) {
  await page.addInitScript(({fail})=>{
    window.nativeCalls=[]
    window.__TAURI__={core:{invoke:async(command,args)=>{
      window.nativeCalls.push({command,args})
      if(command==='load_connection_settings')return {mode:'attach',server_url:'http://127.0.0.1:8000',env_file:''}
      if(command==='choose_config_file')return 'D:\\QueryPilot\\.env'
      if(command==='connect_workspace'&&fail)throw 'E_DESKTOP_CONNECT: 无法连接服务'
    }}}
  },{fail})
}

test('启动页明确预览状态，不假装连接成功',async({page})=>{
  await page.goto('/')
  await expect(page.getByRole('heading',{name:'连接你的数据工作台'})).toBeVisible()
  await expect(page.getByRole('status')).toContainText('界面预览模式')
  await page.screenshot({path:require('node:path').resolve(__dirname,'../../artifacts/desktop/launcher-preview.png'),fullPage:true})
  await page.getByRole('button',{name:'连接工作台'}).click()
  await expect(page.getByRole('status')).toContainText('请从 QueryPilot 桌面客户端')
})

test('连接已有服务只传非敏感设置',async({page})=>{
  await nativeMock(page)
  await page.goto('/')
  await expect(page.getByRole('status')).toContainText('请选择运行方式')
  await page.getByLabel('服务根地址').fill('https://query.example.com/')
  await page.getByRole('button',{name:'连接工作台'}).click()
  await expect(page.getByRole('status')).toContainText('工作台已打开')
  const calls=await page.evaluate(()=>window.nativeCalls)
  expect(calls.find(x=>x.command==='connect_workspace').args).toEqual({settings:{mode:'attach',server_url:'https://query.example.com',env_file:''}})
  expect(await page.evaluate(()=>localStorage.length)).toBe(0)
})

test('不安全地址被前置拒绝且不调用原生连接',async({page})=>{
  await nativeMock(page)
  await page.goto('/')
  await expect(page.getByRole('status')).toContainText('请选择运行方式')
  await page.getByLabel('服务根地址').fill('http://example.com')
  await page.getByRole('button',{name:'连接工作台'}).click()
  await expect(page.getByRole('status')).toContainText('远程连接必须使用 HTTPS')
  expect(await page.evaluate(()=>window.nativeCalls.some(x=>x.command==='connect_workspace'))).toBe(false)
})

test('选择本机配置、错误提示和停止命令均可操作',async({page})=>{
  await nativeMock(page,{fail:true})
  await page.goto('/')
  await expect(page.getByRole('status')).toContainText('请选择运行方式')
  await page.getByRole('radio',{name:/启动本机服务/}).check()
  await expect(page.getByLabel('服务根地址')).toBeHidden()
  await page.getByRole('button',{name:'选择文件'}).click()
  await expect(page.getByLabel('后端配置文件')).toHaveValue('D:\\QueryPilot\\.env')
  await page.getByRole('button',{name:'启动并打开工作台'}).click()
  await expect(page.getByRole('status')).toContainText('E_DESKTOP_CONNECT')
  await expect(page.getByRole('button',{name:'启动并打开工作台'})).toBeEnabled()
  await page.getByRole('button',{name:'停止本机服务'}).click()
  await expect(page.getByRole('status')).toContainText('已停止')
})
