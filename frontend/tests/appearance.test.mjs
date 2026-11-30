import test from 'node:test'
import assert from 'node:assert/strict'
import { APPEARANCE_KEY, createAppearanceController } from '../src/lib/appearance.mjs'
function fixture(saved = null) {
  const values = new Map(saved ? [[APPEARANCE_KEY, saved]] : [])
  const listeners = new Set()
  const media = { matches: false, addEventListener: (_name, fn) => listeners.add(fn), removeEventListener: (_name, fn) => listeners.delete(fn) }
  const document = { documentElement: { dataset: {}, style: {} } }
  const seen = []
  const storage = { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) }
  const controller = createAppearanceController({ storage, media, document, onChange: state => seen.push(state) })
  return { values, listeners, media, document, seen, storage, controller }
}
test('system follows OS changes and removes its listener on stop', () => {
  const f=fixture(); f.controller.start(); f.controller.start()
  assert.equal(f.listeners.size,1); assert.equal(f.document.documentElement.dataset.theme,'light')
  f.media.matches=true; for(const fn of f.listeners)fn()
  assert.equal(f.document.documentElement.dataset.theme,'dark')
  f.controller.stop(); assert.equal(f.listeners.size,0)
})
test('explicit appearance overrides system and cycles predictably', () => {
  const f=fixture('light'); f.controller.start(); f.controller.cycle()
  assert.equal(f.values.get(APPEARANCE_KEY),'dark'); assert.equal(f.seen.at(-1).label,'深色')
  f.controller.cycle(); assert.equal(f.values.get(APPEARANCE_KEY),'system')
  assert.equal(f.document.documentElement.dataset.theme,'light')
})
test('persisted appearance is restored by a fresh controller', () => {
  const f=fixture(); f.controller.start(); f.controller.set('dark'); f.controller.stop()
  const c=createAppearanceController({storage:f.storage,media:f.media,document:f.document}); c.start()
  assert.equal(f.document.documentElement.dataset.theme,'dark'); c.stop()
})
test('invalid saved values are not applied to the DOM', () => {
  const f=fixture('untrusted-value'); f.controller.start()
  assert.equal(f.seen.at(-1).preference,'system'); assert.equal(f.document.documentElement.dataset.theme,'light')
})
test('unavailable storage does not break rendering or cycling', () => {
  const document={documentElement:{dataset:{},style:{}}}
  const controller=createAppearanceController({document,storage:{getItem(){throw new Error('denied')},setItem(){throw new Error('denied')}},media:{matches:false}})
  assert.doesNotThrow(()=>{controller.start();controller.cycle();controller.cycle()})
  assert.equal(document.documentElement.dataset.theme,'dark'); controller.stop()
})
