import test from 'node:test'
import assert from 'node:assert/strict'
import {validateConnection} from '../launcher/connection.mjs'

test('loopback HTTP and remote HTTPS are accepted without secrets', () => {
  assert.deepEqual(validateConnection({mode:'attach',server_url:'http://127.0.0.1:8000/'}), {mode:'attach',server_url:'http://127.0.0.1:8000',env_file:''})
  assert.equal(validateConnection({mode:'attach',server_url:'https://query.example.com/'}).server_url,'https://query.example.com')
})
test('unsafe schemes, insecure remote addresses and credential URLs are rejected', () => {
  for (const server_url of ['file:///etc/passwd','javascript:alert(1)','http://example.com','https://user:password@example.com','https://example.com/workspace','https://example.com/?token=secret','https://example.com/#token']) {
    assert.throws(()=>validateConnection({mode:'attach',server_url}))
  }
})
test('local mode persists only an explicit path and discards the server address', () => {
  assert.deepEqual(validateConnection({mode:'local',env_file:'D:\\QueryPilot\\.env',server_url:'https://ignored.example'}),{mode:'local',server_url:'',env_file:'D:\\QueryPilot\\.env'})
  assert.throws(()=>validateConnection({mode:'local',env_file:''}))
  assert.throws(()=>validateConnection({mode:'local',env_file:'relative.env'}))
  assert.throws(()=>validateConnection({mode:'local',env_file:'file\ncommand'}))
  assert.throws(()=>validateConnection({mode:'unknown'}))
})
