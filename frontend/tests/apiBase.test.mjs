import test from 'node:test'
import assert from 'node:assert/strict'
import { resolveApiBase } from '../src/composables/apiBase.mjs'

test('hosted workspace pins requests to its own origin', () => {
  const document = { querySelector: () => ({getAttribute: () => ''}) }
  assert.equal(resolveApiBase({document, configured: 'https://other.example'}), '')
})

test('unhosted builds preserve explicit API and development proxy', () => {
  assert.equal(resolveApiBase({configured: 'https://api.example'}), 'https://api.example')
  assert.equal(resolveApiBase({development: true}), '')
  assert.equal(resolveApiBase(), 'http://127.0.0.1:8000')
})

test('unexpected marker values cannot redirect requests', () => {
  const document = { querySelector: () => ({getAttribute: () => 'https://untrusted.example'}) }
  assert.equal(resolveApiBase({document, development: true}), '')
})
