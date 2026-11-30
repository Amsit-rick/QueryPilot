const {test,expect}=require('../../frontend/node_modules/@playwright/test')

test.beforeEach(async ({ page }) => {
  await page.route('**/ready', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ status: 'ready', database: { connected: true }, redis: { required: false } }),
  }))
})
const origin='http://127.0.0.1:17844'

test('生产工作台同源登录、多轮流、图表、CSV 和深链刷新',async({page})=>{
  let authenticated=false
  const queries=[]
  const urls=[]
  await page.route('**/api/v1/**',async route=>{
    const request=route.request();const url=new URL(request.url());urls.push(url.origin)
    const p=url.pathname
    if(p.endsWith('/auth/login')) {authenticated=true;return route.fulfill({json:{access_token:'desktop-ui-test-token'}})}
    if(p.endsWith('/auth/refresh'))return authenticated?route.fulfill({json:{access_token:'desktop-refreshed-token'}}):route.fulfill({status:401,json:{detail:'not logged in'}})
    if(p.endsWith('/auth/me'))return route.fulfill({json:{username:'admin',roles:['admin'],tenant_id:'test',is_active:true}})
    if(p.endsWith('/data-sources'))return route.fulfill({json:[{id:'sqlite-demo',name:'SQLite 演示库',backend:'sqlite',readonly:true}]})
    if(p.endsWith('/tasks'))return route.fulfill({json:[]})
    if(p.endsWith('/branches'))return route.fulfill({json:[]})
    if(p.endsWith('/query/stream')) {
      queries.push(request.postDataJSON())
      const result={answer:`桌面同源查询完成 ${queries.length}`,columns:['region','amount'],row_count:2,sql:'SELECT region, amount FROM sales WHERE amount > :minimum',params:{minimum:10},datasource_id:'sqlite-demo',trace_id:`desktop-fixture-${queries.length}`,task_id:'desktop-fixture-task'}
      const events=[
        {event:'snapshot',data:{state:{rows:[],terminal:false}}},
        {event:'result',data:result},
        {event:'rows',data:{rows:[['华东',100],['华南',80]]}},
        {event:'completed',data:{status:'completed'}},
      ].map((x,sequence)=>JSON.stringify({version:'2',stream_id:`desktop-stream-${queries.length}`,sequence,...x})).join('\n')+'\n'
      return route.fulfill({contentType:'application/x-ndjson',body:events})
    }
    if(p==='/api/v1/export') {
      const payload=request.postDataJSON()
      expect(payload.datasource).toBe('sqlite-demo')
      expect(payload.task_id).toBe('desktop-fixture-task')
      expect(payload.result_trace_id).toBe('desktop-fixture-2')
      expect(payload.params).toBeUndefined()
      expect(payload.sql).toBeUndefined()
      return route.fulfill({json:{job_id:'desktop-csv',status:'queued'}})
    }
    if(p==='/api/v1/export/desktop-csv')return route.fulfill({json:{status:'completed',row_count:2}})
    if(p==='/api/v1/export/desktop-csv/download')return route.fulfill({contentType:'text/csv',body:'region,amount\n华东,100\n华南,80\n'})
    if(p.endsWith('/auth/logout')){authenticated=false;return route.fulfill({json:{ok:true}})}
    return route.fulfill({status:404,json:{detail:'not mocked'}})
  })
  await page.goto(origin+'/workspace')
  await page.getByPlaceholder('用户名').fill('admin')
  await page.getByPlaceholder('密码').fill('fixture-password')
  await page.getByRole('button',{name:'登录',exact:true}).click()
  await expect(page.getByRole('heading',{name:'你的数据，直接问。'})).toBeVisible()
  await page.locator('textarea').fill('统计各区域销售额')
  await page.getByRole('button',{name:'执行查询',exact:true}).click()
  await expect(page.getByRole('heading',{name:'桌面同源查询完成 1'})).toBeVisible()
  await page.getByTestId('chart-kind-select').selectOption('column')
  await expect(page.getByTestId('chart-configurator').locator('svg')).toBeVisible()
  await page.locator('textarea').fill('继续只分析华东')
  await page.getByRole('button',{name:'发送追问',exact:true}).click()
  await expect(page.getByRole('heading',{name:'桌面同源查询完成 2'})).toBeVisible()
  expect(queries).toHaveLength(2)
  expect(queries[1].task_id).toBe('desktop-fixture-task')
  expect(queries[1].follow_up).toBe(true)
  // The sole export action must move to the newest successful turn, rather
  // than exporting that turn through a stale button on an older response.
  await expect(page.locator('.conversation-turn').first().getByRole('button',{name:'导出 CSV',exact:true})).toHaveCount(0)
  await expect(page.locator('.conversation-turn').last().getByRole('button',{name:'导出 CSV',exact:true})).toBeVisible()
  await page.locator('.conversation-turn').last().getByRole('button',{name:'导出 CSV',exact:true}).click()
  const download=page.waitForEvent('download')
  await page.getByRole('link',{name:'下载 CSV（2 行）'}).last().click()
  expect((await download).suggestedFilename()).toBe('query-desktop-csv.csv')
  await page.getByRole('button',{name:'个人资料',exact:true}).click()
  await expect(page).toHaveURL(origin+'/profile')
  await page.reload()
  await expect(page.getByRole('heading',{name:'个人资料',exact:true})).toBeVisible()
  expect(urls.length).toBeGreaterThan(5)
  expect(new Set(urls)).toEqual(new Set([origin]))
  expect(await page.evaluate(()=>localStorage.getItem('query-pilot-token'))).toBeNull()
})
