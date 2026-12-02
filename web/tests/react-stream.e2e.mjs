import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { mkdir } from 'node:fs/promises'
import { chromium } from '@playwright/test'

// A real chunked HTTP SSE stream: each phase stays open until the UI assertions release it.
let response, sequence = 0, submitted = false, finished = false
const history = []
const server = createServer((req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*')
  res.setHeader('Access-Control-Allow-Headers', 'Authorization, Last-Event-ID, Accept')
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return }
  res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' })
  res.write(': connected\n\n')
  response = res
})
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
const url = `http://127.0.0.1:${server.address().port}/events`
function emit(event, data) {
  const item = { id: ++sequence, event, data }
  history.push(item)
  response.write(`id: ${item.id}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
}
function step(id, title, status, extra = {}) {
  emit('trace', { id, callId: id, title, status, message: title,
    kind: 'node', time: Date.now(), ...extra })
}
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 } })
await context.addInitScript(() => {
  localStorage.setItem('st_token', 'react-test')
  localStorage.setItem('st_username', 'react-test')
})
await context.route('**/v1/**', async route => {
  const req = route.request(), path = new URL(req.url()).pathname
  let data = {}
  if (path.endsWith('/events')) {
    await route.fulfill({ status: 307, headers: { location: url } }); return
  }
  if (path.endsWith('/watchlist')) data = { symbols: [] }
  else if (path.endsWith('/conversations')) data = req.method() === 'POST'
    ? { id: 1, title: '研究' } : { items: submitted ? [{ id: 1, title: '研究' }] : [] }
  else if (path.endsWith('/messages')) {
    if (req.method() === 'POST') { submitted = true; data = { runId: 1 } }
    else data = { items: finished ? [{ id: 1, role: 'assistant', content: '日线收盘118元 [E1]。', runId: 1 }] : [], activeRunId: submitted && !finished ? 1 : null }
  } else if (path.endsWith('/runs/1')) data = { runId: 1, status: finished ? 'succeeded' : 'running',
    charts: [], trace: history.filter(e => e.event === 'trace').map(e => ({ ...e.data, seq: e.id })),
    result: { answer: '日线收盘118元 [E1]。', evidence: [], notes: [] } }
  await route.fulfill({ status: 200, json: { code: 0, msg: 'ok', data } })
})
const page = await context.newPage(), errors = []
page.on('pageerror', error => errors.push(error.message))
try {
  await page.goto('http://127.0.0.1:5789/home')
  await page.getByRole('textbox', { name: '输入消息' }).fill('分析贵州茅台')
  await page.getByRole('button', { name: '发送消息' }).click()
  for (let n = 0; !response && n < 100; n++) await page.waitForTimeout(50)
  assert(response, 'SSE connected')
  step('prepare', '准备研究上下文', 'completed', { node: 'prepare', result: { historyMessages: 2 } })
  step('agent-1', '研究决策', 'completed', { node: 'agent', result: { tools: ['get_bars'],summary:'先查询日线，核对价格与成交量。' } })
  step('call-1', '查询日线', 'running', { kind: 'tool', node: 'tools', tool: 'get_bars', parentId: 'agent-1' })
  await page.getByText('先查询日线，核对价格与成交量。',{exact:true}).waitFor()
  await page.locator('.process-group > summary').first().click()
  await page.locator('[data-step-id="call-1"].running').waitFor()
  assert.equal(await page.getByText('日线收盘118元 [E1]。', { exact: true }).count(), 0)
  step('call-1', '查询日线', 'completed', { kind: 'tool', node: 'tools', tool: 'get_bars', parentId: 'agent-1',
    result: { evidence: [{ id: 'E1', text: '日线收盘118元', source: '日线行情' }] } })
  await page.locator('[data-step-id="call-1"] > summary').click()
  await page.getByRole('list',{name:'工具结果'}).getByText('日线收盘118元', { exact: true }).waitFor()
  step('agent-tech', '研究决策', 'completed', {node:'agent',result:{summary:'日线数据已取得，接下来用斐波那契检验回撤区间。'}})
  step('technical-1', '技术研究', 'running', {kind:'tool',tool:'analyze_technical',node:'tools',parentId:'agent-tech'})
  step('tech-load', '读取研究数据集', 'completed', { node: 'technical.load', parentId: 'technical-1', result: { count: 300 } })
  step('tech-calc', '计算指标与检验论点', 'completed', { node: 'technical.calculate', parentId: 'technical-1',
    result: { observations: ['量价检验结果已计算'], missing: [] } })
  step('tech-receipt', '等待图表回执', 'running', { node: 'technical.receipt', parentId: 'technical-1' })
  assert.equal(await page.locator('[data-node="technical.receipt"]').count(),0,'graph bookkeeping is not listed as top-level activity')
  step('tech-receipt', '等待图表回执', 'failed', { node: 'technical.receipt', parentId: 'technical-1',
    message: '浏览器回执超时，仅使用计算结果', result: { renderStatus: 'timeout' } })
  step('technical-1', '技术研究', 'completed', {kind:'tool',tool:'analyze_technical',node:'tools',parentId:'agent-tech',
    result:{observations:['量价检验结果已计算'],missing:['浏览器回执超时，仅使用计算结果']}})
  step('agent-2', '生成分析结论', 'running', { node: 'agent' })
  emit('draft_reset', { round: 1 })
  emit('token', { text: '日线收盘118元' })
  await page.locator('.model-message').getByText('日线收盘118元', { exact: true }).waitFor()
  await mkdir('test-results', { recursive: true })
  await page.screenshot({ path: 'test-results/react-stream-steps.png', fullPage: true })
  emit('token', { text: ' [E1]。' })
  step('agent-2', '生成分析结论', 'completed', { node: 'agent' })
  finished = true
  emit('done', {})
  response.end()
  await page.locator('.model-message').filter({ hasText: '日线收盘118元' }).waitFor()
  await page.reload()
  await page.getByText('先查询日线，核对价格与成交量。',{exact:true}).waitFor()
  await page.getByText('日线数据已取得，接下来用斐波那契检验回撤区间。',{exact:true}).waitFor()
  assert.equal(await page.locator('.process-group').count(),2)
  assert.equal(await page.locator('.process-group[open]').count(),0,'history groups start collapsed')
  await page.screenshot({path:'test-results/compact-execution-history.png',fullPage:true})
  await page.locator('.process-group > summary').first().click()
  assert.equal(await page.locator('[data-step-id="call-1"]').count(), 1)
  await page.locator('[data-step-id="call-1"] > summary').click()
  await page.locator('[data-step-id="call-1"]').getByText('日线收盘118元', { exact: true }).waitFor()
  await page.locator('.process-group > summary').nth(1).click()
  await page.locator('[data-step-id="technical-1"] > summary').click()
  await page.getByText('查看子步骤',{exact:true}).click()
  await page.getByText('浏览器回执超时，仅使用计算结果',{exact:true}).last().waitFor()
  await page.screenshot({path:'test-results/compact-execution-expanded.png',fullPage:true})
  assert.deepEqual(errors, [])
  console.log('PASS: incremental HTTP SSE shows node/tool lifecycle, per-step results before final answer, subgraph receipt failure, draft deltas and history replay')
} finally {
  response?.end()
  await browser.close()
  server.closeAllConnections()
  await new Promise(resolve => server.close(resolve))
}
