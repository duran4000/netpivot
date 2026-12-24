import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildCsv, csvEscape } from '../src/utils/csv.js'

test('csvEscape escapes quotes and wraps values', () => {
  assert.equal(csvEscape('a"b'), '"a""b"')
  assert.equal(csvEscape(null), '""')
})

test('buildCsv adds BOM and joins rows', () => {
  const csv = buildCsv(['name', 'value'], [['SW-1', 10], ['SW"2', 20]])
  assert.equal(csv, '\ufeff"name","value"\n"SW-1","10"\n"SW""2","20"')
})
