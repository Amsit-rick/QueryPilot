const {test,expect}=require('../../frontend/node_modules/@playwright/test')
const origin='http://127.0.0.1:17844'

test('数据库中断禁用新查询并在恢复后自动恢复，保留草稿',async({page})=>{
  let ready=false
  let queries=0
  await page.route('**/health',route=>route.fulfill({json:{status:'ok'}}))
  await page.route('**/ready',route=>route.fulfill(ready
    ? {json:{status:'ready',database:{connected:true},redis:{required:false}}}
    : {status:503,json:{detail:{status:'not_ready',database:{connected:false},private:'never-display'}}}))
  await page.route('**/api/v1/**',route=>{
    const p=new URL(route.request().url()).pathname
    if(p.endsWith('/auth/refresh'))return route.fulfill({json:{access_token:'readiness-fixture-only'}})
    if(p.endsWith('/auth/me'))return route.fulfill({json:{username:'admin',roles:['admin'],tenant_id:'fixture',is_active:true}})
    if(p.endsWith('/data-sources'))return route.fulfill({json:[{id:'sqlite-demo',name:'就绪测试库',backend:'sqlite',readonly:true}]})
    if(p.endsWith('/tasks'))return route.fulfill({json:[]})
    if(p.endsWith('/query/stream')||p.endsWith('/query'))queries++
    return route.fulfill({status:404,json:{detail:'fixture not implemented'}})
  })
  await page.goto(origin+'/workspace')
  const textarea=page.locator('textarea')
  const submit=page.getByRole('button',{name:'执行查询',exact:true})
  await expect(page.getByText('服务未就绪',{exact:true})).toBeVisible()
  await expect(textarea).toBeDisabled()
  await expect(submit).toBeDisabled()
  ready=true
  await expect(page.getByText('就绪',{exact:true})).toBeVisible({timeout:9000})
  await expect(textarea).toBeEnabled()
  await textarea.fill('查询销售总额')
  ready=false
  await expect(submit).toBeDisabled({timeout:9000})
  await expect(textarea).toHaveValue('查询销售总额')
  expect(queries).toBe(0)
  expect(await page.locator('body').innerText()).not.toContain('never-display')
  ready=true
  await expect(submit).toBeEnabled({timeout:9000})
  await expect(textarea).toHaveValue('查询销售总额')
})
