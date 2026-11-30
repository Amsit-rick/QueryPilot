const fs = require('node:fs')
const path = require('node:path')
const { defineConfig } = require('@playwright/test')
// These contracts mock authentication; no real password is needed.
process.env.TEST_PASSWORD = 'ui-fixture-password'
const root = path.resolve(__dirname, '..')
const localPython = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = fs.existsSync(localPython) ? localPython.replaceAll('\\\\', '/') : 'python'
module.exports = defineConfig({
  testDir: './e2e',
  testIgnore: '**/live-backend-governance.spec.js',
  timeout: 30000,
  workers: 2,
  outputDir: '../artifacts/frontend-contract-results',
  use: { baseURL: 'http://127.0.0.1:17844', headless: true, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  webServer: {
    command: '"' + python + '" tests/serve_workspace.py',
    cwd: path.join(root, 'desktop'),
    url: 'http://127.0.0.1:17844/ready',
    reuseExistingServer: false,
    timeout: 60000,
  },
})
