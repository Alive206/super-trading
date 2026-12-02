import test from 'node:test'
import assert from 'node:assert/strict'
import { analysisText, remarkAnalysis, safeSourceURL, unwrapAnalysisMarkdown } from '../src/pages/home/lib/analysis-markdown.ts'
import { minuteSlots, percentChange, priceBounds, minuteBars } from '../src/pages/home/lib/intraday.ts'

test('Chinese directions and share quantities are formatted without changing other numbers', () => {
  assert.equal(analysisText('方向判断：neutral（中性）。成交量为 46019400 股，收盘 5.31。'), '方向判断：中性。成交量为 4,601.94 万股，收盘 5.31。')
  assert.equal(analysisText('方向：up。成交量为 46019400手'), '方向：看涨。成交量为 46019400手')
  assert.equal(analysisText('setup https://example.com/up'), 'setup https://example.com/up')
  assert.equal(unwrapAnalysisMarkdown('```markdown\n**结论**：中性 [E1]\n```'), '**结论**：中性 [E1]')
  assert.equal(unwrapAnalysisMarkdown('```js\nconsole.log("up")\n```'), '```js\nconsole.log("up")\n```')
})
test('Markdown plugin replaces citation text but preserves code and link destinations', () => {
  const tree = { type:'root', children:[{type:'paragraph',children:[{type:'text',value:'中性 [E1][E2]'}, {type:'inlineCode',value:'[E3]'}, {type:'link',url:'https://example.com/E1',children:[{type:'text',value:'[E4]'}]}]}] }
  remarkAnalysis()(tree)
  const children = tree.children[0].children
  assert.deepEqual(children.filter(n=>n.type==='link').map(n=>n.url), ['#evidence-E1','#evidence-E2','https://example.com/E1'])
  assert.equal(children.find(n=>n.type==='inlineCode').value,'[E3]')
  assert.equal(safeSourceURL('javascript:alert(1)'),null)
  assert.equal(safeSourceURL('https://user:pass@example.com/'),null)
  assert.equal(safeSourceURL('https://example.com/news'),'https://example.com/news')
})
test('percentage axis centers on actual previous close, never the first sampled price', () => {
  assert.equal(percentChange(11,10).toFixed(2),'10.00')
  assert.equal(percentChange(9,10).toFixed(2),'-10.00')
  assert.equal(percentChange(11,null),null)
  const [low,high] = priceBounds([10.5,11],10)
  assert.equal((low+high)/2,10)
  assert.ok(low<10 && high>11)
  assert.ok(priceBounds([10,10],null).every(Number.isFinite))
})
test('intraday time slots preserve missing minutes and remove the midday break', () => {
  const times=['09:30','09:32','11:30','13:00','15:00']
  const points=times.map(t=>({time:Date.parse(`2026-12-01T${t}:00+08:00`),price:10,volume:100,amount:1000,average:10}))
  assert.deepEqual(minuteSlots(points),[0,2,120,121,241])
  assert.deepEqual(minuteBars(points)[0],{date:'2026-12-01',open:10,high:10,low:10,close:10,volume:100,amount:1000})
})
