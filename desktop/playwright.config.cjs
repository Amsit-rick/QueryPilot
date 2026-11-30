const path = require('node:path')
const {defineConfig} = require('../frontend/node_modules/@playwright/test')
module.exports = defineConfig({
  testDir:'./e2e', timeout:30000, workers:1,
  outputDir:'./test-results',
  use:{baseURL:'http://127.0.0.1:17843',headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
  webServer:[
    {command:'node scripts/serve-launcher.mjs',cwd:__dirname,url:'http://127.0.0.1:17843',reuseExistingServer:false},
    {command:'"../.venv/Scripts/python.exe" tests/serve_workspace.py',cwd:__dirname,url:'http://127.0.0.1:17844/api/v1/desktop/manifest',reuseExistingServer:false},
  ],
})
