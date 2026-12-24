import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'

const store = new Map()
globalThis.localStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: (key) => store.delete(key),
}

const { readSearchHistory, rememberSearch, clearSearchHistory } = await import('../src/searchHistory.js')

beforeEach(() => store.clear())

test('records recent values with newest first and case-insensitive dedupe', () => {
  rememberSearch('demo', '10.0.0.1')
  rememberSearch('demo', 'Core-SW')
  rememberSearch('demo', '10.0.0.1')
  assert.deepEqual(readSearchHistory('demo'), ['10.0.0.1', 'Core-SW'])
})

test('trims values, ignores empty input, and limits item count', () => {
  rememberSearch('demo', '   ')
  assert.deepEqual(readSearchHistory('demo'), [])
  for (let i = 1; i <= 10; i += 1) rememberSearch('demo', `item-${i}`, 4)
  assert.deepEqual(readSearchHistory('demo'), ['item-10', 'item-9', 'item-8', 'item-7'])
})

test('history keys are isolated and can be cleared', () => {
  rememberSearch('a', 'alpha')
  rememberSearch('b', 'beta')
  clearSearchHistory('a')
  assert.deepEqual(readSearchHistory('a'), [])
  assert.deepEqual(readSearchHistory('b'), ['beta'])
})

test('corrupted storage data falls back to empty list', () => {
  store.set('netpivot.search.history.bad', '{not-json')
  assert.deepEqual(readSearchHistory('bad'), [])
})
