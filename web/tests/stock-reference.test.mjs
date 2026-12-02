import test from 'node:test'
import assert from 'node:assert/strict'
import { parseStockReference, serializeMessage } from '../src/pages/home/lib/stock-reference.ts'

test('stock drag schema rejects unsupported symbols and arbitrary payloads', () => {
  assert.deepEqual(parseStockReference(JSON.stringify({version:1,symbol:'000530.SZ',name:' 冰山冷热 '})), {version:1,symbol:'000530.SZ',name:'冰山冷热'})
  for (const value of ['null','{}','{"version":1,"symbol":"bad","name":"股票"}','<img src=x>',JSON.stringify({version:1,symbol:'000530.SZ',name:'a'.repeat(81)})]) assert.equal(parseStockReference(value),null)
})

test('stock tokens serialize inline text and deduplicate analysis symbols', () => {
  const stock = {type:'stock',symbol:'000530.SZ',name:'冰山冷热',children:[{text:''}]}
  assert.deepEqual(serializeMessage([{type:'paragraph',children:[{text:'分析 '},stock,{text:' 与 '},stock]},{type:'paragraph',children:[{text:'未来趋势'}]}]), {
    text:'分析 冰山冷热 (000530.SZ) 与 冰山冷热 (000530.SZ)\n未来趋势',symbols:['000530.SZ']
  })
})
