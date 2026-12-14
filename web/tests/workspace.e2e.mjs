import assert from 'node:assert/strict'
import { chromium } from '@playwright/test'
import { mkdir } from 'node:fs/promises'

const browser = await chromium.launch({ channel: 'chrome', headless: true })
const context = await browser.newContext({ viewport: { width: 1720, height: 960 } })
await context.addInitScript(() => {
  localStorage.setItem('st_token', 'browser-test-session')
  localStorage.setItem('st_username', 'browser-test')
})
const symbols = ['603099.SH', '600403.SH', '000530.SZ']
const stocks = symbols.map((symbol, i) => ({ symbol, name: ['长白山', '大有能源', '冰山冷热'][i], exchange: symbol.split('.')[1], pinyinAbbr: '' }))
const dates = ['2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27', '2026-11-30']
const points = date => Array.from({length: 90}, (_, i) => ({ time: Date.parse(`${date}T09:30:00+08:00`) + i * 60000, price: 10 + Math.sin(i / 9) * .18, average: 10 + Math.sin(i / 18) * .06, volume: 1000, amount: 10000 + i * 10 }))
let sent = null
let empty = false
let rejectSend = false
let pagination = false
let historyRequests = 0
let verifiedListing = false
let showAnalysis = false
let emptyAsks = false
const analysis = '**结论：方向判断：neutral（中性）。**\n\n成交量为 46019400 [E1]，新闻 [E2]。缺失引用 [E99]。\n\n`[E3]`' + `

## 未来1—5个交易日趋势预测总结

- 1—2个交易日：中性，量价证据尚未确认突破。[E1]
- 3—5个交易日：中性，需等待同口径行情确认趋势。[E1]
- 成立条件：区间支撑保持有效，成交量未出现明显收缩。
- 失效条件：放量跌破支撑或持续突破区间上沿时重新评估。
- 相关证据：本轮日线收盘和成交量。[E1]

仅供研究参考，不构成投资建议。`
const requests = []
const marketSockets = []
await context.routeWebSocket('**/v1/account/realtime/ws?*', socket => {
  socket.onMessage(message => marketSockets.push({socket,symbols:JSON.parse(String(message)).symbols}))
})
await context.route('**/v1/**', async route => {
  const request = route.request(), url = new URL(request.url()), path = url.pathname
  requests.push(path)
  let data = {}
  if (path === '/v1/account/watchlist') data = { symbols: empty ? [] : symbols }
  else if (path.endsWith('/realtime/ticket')) data = { ticket:'one-use-fixture',expiresAt:Date.now()+30_000 }
  else if (path.endsWith('/search')) data = { items: stocks.filter(stock => stock.symbol.startsWith(url.searchParams.get('q'))) }
  else if (path.endsWith('/bars')) {
    if (pagination) {
      const before = url.searchParams.get('before')
      if (before) historyRequests++
      const end = before ? Date.parse(before) - 86400000 : Date.parse('2026-12-01')
      const count = before ? 120 : 260
      data = {adjusted:false,hasMore:!before,historyStart:'2025-01-01',listingDate:verifiedListing?'2025-01-01':null,bars:Array.from({length:count},(_,i)=>({date:new Date(end-(count-1-i)*86400000).toISOString().slice(0,10),open:10,high:11,low:9,close:10.5,volume:10000,amount:105000}))}
    } else data = { adjusted: false, hasMore:false, bars: dates.map(date => ({ date, open: 10, high: 11, low: 9, close: 10.5, volume: 10000, amount: 105000 })) }
  }
  else if (path.endsWith('/intraday')) { const date = url.searchParams.get('date') || dates.at(-1); data = { symbol: path.split('/').at(-2), date, availableDates: dates, points: points(date), source: 'browser-fixture' } }
  else if (path.endsWith('/quote')) data = { symbol: path.split('/').at(-2), price: 10.69, previousClose: 10, open: 10, high: 11, low: 9, volume: 20000, amount: 210000, change: .69, changePct: 6.9, fetchedAt: Date.now(), source: 'browser-fixture',turnoverRate:4.71,volumeRatio:1.33,pe:72.93,marketCap:8743000000,floatMarketCap:8000000000,average:10.5,bids:Array.from({length:5},(_,i)=>({level:i+1,price:10.69-i*.01,volume:12500+i*100})),asks:emptyAsks?[]:Array.from({length:5},(_,i)=>({level:i+1,price:10.70+i*.01,volume:5000+i*100})) }
  else if (path === '/v1/agent/conversations') data = request.method() === 'POST' ? { id: 1, title: '分析', createdAt: '', updatedAt: '' } : { items: showAnalysis ? [{ id: 1, title: '分析', createdAt: '', updatedAt: '' }] : [] }
  else if (path.endsWith('/messages')) {
    if (request.method() === 'POST') {
      sent = request.postDataJSON()
      if (rejectSend) { await route.fulfill({status: 503, json: {code: 50300, msg: '测试发送失败', data: null}}); return }
      data = { runId: 1 }
    } else data = { items: showAnalysis ? [{id:7,role:'assistant',content:analysis,runId:1}] : [], activeRunId: null }
  } else if (path.endsWith('/events')) { await route.fulfill({ status: 200, contentType: 'text/event-stream', body: 'id: 1\nevent: done\ndata: {}\n\n' }); return }
  else if (path.endsWith('/runs/1')) data = { runId: 1, status: 'succeeded', confidence:'medium', result: { evidence: [{id:'E1',kind:'price',text:'收盘 5.31 元，成交量 46019400 股',source:'日线行情',published:'2026-12-01',numbers:{}},{id:'E2',kind:'news',text:'新闻原文摘要',source:'证券时报',url:'https://example.com/news',published:'2026-12-01',numbers:{}}],notes:['资金流数据未取得'] } }
  await route.fulfill({ status: 200, json: {code: 0, msg: 'ok', data} })
})
const page = await context.newPage()
const errors = []
page.on('pageerror', err => errors.push(err.message))
try {
  await page.goto('http://127.0.0.1:5789/home')
  await page.getByRole('heading', {name: /长白山/}).waitFor()
  assert(!requests.some(path => path.includes('600519')))
  await page.getByRole('button', {name: '分时', exact: true}).click()
  await page.getByRole('img', {name: '实时分时价格与成交量'}).waitFor()
  const book=page.getByRole('complementary',{name:'五档行情'})
  await book.getByText('买一',{exact:true}).waitFor()
  assert.deepEqual(await book.locator('.order-book-level').allTextContents(),['卖五','卖四','卖三','卖二','卖一','买一','买二','买三','买四','买五'])
  assert.equal(await book.locator('.order-book-row').nth(5).innerText(),'买一\n10.69\n125')
  const plotBox=await page.locator('.intraday-plot').boundingBox(), bookBox=await book.boundingBox()
  assert(plotBox.x+plotBox.width<=bookBox.x+1,'order book sits to the right without overlapping plot')
  assert.equal(await page.locator('.intraday-layout').evaluate(el=>el.scrollWidth<=el.clientWidth),true)
  await page.screenshot({path:'test-results/intraday-order-book.png',fullPage:true})
  emptyAsks=true
  await page.getByRole('button',{name:'同步行情',exact:true}).click()
  await page.waitForFunction(()=>[...document.querySelectorAll('.order-book-row')].slice(0,5).every(el=>el.textContent.includes('—')))
  assert.equal(await book.locator('.order-book-row').nth(5).innerText(),'买一\n10.69\n125')
  await page.getByRole('button', {name: '五日', exact: true}).click()
  await page.getByRole('img', {name: '五日分时价格与成交量'}).waitFor()
  await book.waitFor()
  await page.getByText('5 个交易日', { exact: false }).waitFor()
  const editor = page.getByRole('textbox', {name: '输入消息'})
  const alwaysVisibleAi = page.getByRole('button',{name:'AI分析 长白山',exact:true})
  assert.equal(await alwaysVisibleAi.evaluate(el=>getComputedStyle(el).opacity),'1','watchlist analysis icon stays visible')
  const emptyEditorHeight = await editor.evaluate(el=>el.getBoundingClientRect().height)
  await editor.fill('输入一个问题')
  assert.equal(await editor.evaluate(el=>el.getBoundingClientRect().height),emptyEditorHeight,'first text must not increase editor height')
  await editor.press('End')
  await editor.press('Shift+Enter')
  assert((await editor.evaluate(el=>el.getBoundingClientRect().height))>emptyEditorHeight,'newline increases editor height')
  await editor.fill('连续长文本'.repeat(200))
  assert.equal(await editor.evaluate(el=>el.getBoundingClientRect().height),170,'editor height capped at 170px')
  assert((await editor.evaluate(el=>el.scrollHeight))>170,'overflow scrolls after maximum height')
  await editor.fill('')
  assert.equal(await editor.evaluate(el=>el.getBoundingClientRect().height),emptyEditorHeight,'clearing returns editor to one line')
  await page.locator('.stock-pick').filter({hasText: '冰山冷热'}).dragTo(editor)
  await page.getByRole('button', {name: '移除引用 冰山冷热'}).waitFor()
  await editor.press('End')
  await editor.pressSequentially('帮我分析这个股票')
  await mkdir('test-results', { recursive: true })
  await page.screenshot({path: 'test-results/workspace-slate-five-days.png', fullPage: true})
  await page.getByRole('button', {name: '发送消息', exact: true}).click()
  await page.waitForFunction(() => !document.querySelector('.stock-token'))
  assert.deepEqual(sent.symbols, ['000530.SZ'])
  assert.match(sent.question, /冰山冷热 \(000530\.SZ\).*帮我分析这个股票/)
  await page.getByRole('button', {name: '引用当前股票', exact: true}).click()
  await page.getByRole('button', {name: '移除引用 长白山'}).click()
  assert.equal(await page.locator('.stock-token').count(), 0)
  await editor.fill('失败时保留草稿')
  rejectSend = true
  await page.getByRole('button', {name: '发送消息', exact: true}).click()
  await page.getByText('测试发送失败', {exact:true}).waitFor()
  assert.match(await editor.innerText(), /失败时保留草稿/)
  empty = true
  await page.reload()
  await page.getByRole('heading', {name: '请选择股票'}).waitFor()
  assert.equal(await page.locator('.stock-pick').count(), 0)
  empty = false
  showAnalysis = true
  await page.reload()
  await page.getByText('方向判断：中性。', {exact:false}).waitFor()
  assert(!await page.locator('.model-message').innerText().then(text => text.includes('neutral')))
  await page.getByText('4,601.94 万股', {exact:false}).waitFor()
  const forecastHeading = page.getByRole('heading', {name:'未来1—5个交易日趋势预测总结',exact:true})
  await forecastHeading.waitFor()
  assert.equal(await page.locator('.model-message h2').last().innerText(),'未来1—5个交易日趋势预测总结')
  const gaps=page.locator('.model-message details').filter({hasText:'数据缺口（1）'})
  await gaps.waitFor()
  assert.equal(await gaps.getAttribute('open'),null,'data gaps start collapsed')
  assert.equal(await gaps.evaluate(el=>!!(el.compareDocumentPosition(el.parentElement.querySelector('h2'))&Node.DOCUMENT_POSITION_FOLLOWING)),true,'data gaps precede the final forecast')
  await gaps.locator('summary').click()
  await gaps.getByText('资金流数据未取得',{exact:true}).waitFor()
  await gaps.locator('summary').click()
  await page.getByText('证据覆盖：中',{exact:true}).waitFor()
  await forecastHeading.scrollIntoViewIfNeeded()
  await page.screenshot({path:'test-results/forecast-summary.png',fullPage:true})
  const overflow = await editor.evaluate(el => ({client:el.clientWidth,scroll:el.scrollWidth}))
  assert.equal(overflow.client,overflow.scroll,'empty Slate placeholder must fit editor')
  await editor.fill('LongUnbrokenMessage'.repeat(90))
  const longLayout = await editor.evaluate(el => ({client:el.clientWidth,scroll:el.scrollWidth,scrollHeight:el.scrollHeight,clientHeight:el.clientHeight, scrollbar:getComputedStyle(el).scrollbarWidth}))
  assert.equal(longLayout.client,longLayout.scroll,'unbroken input wraps within composer')
  assert(longLayout.scrollHeight>longLayout.clientHeight,'long editor remains vertically scrollable')
  assert.equal(longLayout.scrollbar,'none')
  await editor.evaluate(el => {el.scrollTop=30})
  assert((await editor.evaluate(el=>el.scrollTop))>0)
  await editor.fill('')
  const referenceLayout = await page.getByRole('button',{name:'查看来源 1',exact:true}).first().evaluate(el=>{
    const p=el.closest('p').getBoundingClientRect(), b=el.getBoundingClientRect(), css=getComputedStyle(el)
    return {top:b.top,bottom:b.bottom,pTop:p.top,pBottom:p.bottom,color:css.color,alignment:getComputedStyle(el.parentElement).verticalAlign}
  })
  assert(referenceLayout.top>=referenceLayout.pTop && referenceLayout.bottom<=referenceLayout.pBottom,'citation stays inside paragraph line box')
  assert.equal(referenceLayout.alignment,'baseline')
  assert.equal(referenceLayout.color,'rgb(174, 208, 236)')
  assert.equal(await page.locator('.chat-thread').evaluate(el=>getComputedStyle(el).scrollbarWidth),'none')
  await page.getByRole('button', {name:'查看来源 1',exact:true}).last().click()
  await page.getByText('日线行情', {exact:true}).waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('button', {name:'查看来源 2',exact:true}).click()
  await page.getByRole('link', {name:'打开原文'}).waitFor()
  assert.equal(await page.getByRole('link', {name:'打开原文'}).getAttribute('href'),'https://example.com/news')
  await page.keyboard.press('Escape')
  await page.getByRole('button', {name:'查看来源 99',exact:true}).click()
  await page.getByText('该编号的来源记录不可用，无法核实此处引用。').waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('button', {name:'分时',exact:true}).click()
  await page.getByRole('img', {name:'实时分时价格与成交量'}).waitFor()
  assert.equal(await page.locator('svg[data-indicator] [data-price-direction=up]').getAttribute('stroke'),'#d45248')
  assert.equal(await page.locator('svg[data-indicator] [data-price-direction=down]').getAttribute('stroke'),'#5caa70')
  await page.locator('svg[data-indicator]').getByText('0.00%',{exact:true}).waitFor()
  for (const name of ['KDJ','RSI','WR','CCI','MACD']) {
    await page.getByRole('button',{name,exact:true}).click()
    assert.equal(await page.locator('svg[data-indicator]').getAttribute('data-indicator'),name)
  }
  for (const name of ['BOLL','EMA','MA']) await page.getByRole('button',{name,exact:true}).click()
  await page.screenshot({path:'test-results/analysis-citations-intraday.png',fullPage:true})
  pagination = true
  await page.reload()
  await page.locator('.stock-chart-canvas canvas').first().waitFor()
  await page.getByText('4.71%',{exact:true}).waitFor()
  await page.getByText('72.93',{exact:true}).waitFor()
  await page.getByText('87.43亿',{exact:true}).waitFor()
  const canvas = page.locator('.stock-chart-canvas')
  const box = await canvas.boundingBox()
  for (let i=0;i<4 && historyRequests===0;i++) {
    await page.mouse.move(box.x+100,box.y+100)
    await page.mouse.down()
    await page.mouse.move(box.x+box.width-100,box.y+100,{steps:20})
    await page.mouse.up()
    await page.waitForTimeout(250)
  }
  assert(historyRequests>0,'scrolling to earliest candle must fetch a before cursor')
  for (let i=0;i<6;i++) {
    await page.mouse.move(box.x+100,box.y+100)
    await page.mouse.down()
    await page.mouse.move(box.x+box.width-100,box.y+100,{steps:20})
    await page.mouse.up()
    await page.waitForTimeout(100)
  }
  await page.getByText('已到历史起点 · 数据源最早记录 2025-01-01',{exact:true}).waitFor()
  assert.equal(historyRequests,1,'exhausted history must not issue further page requests')
  await page.mouse.move(box.x+box.width-25,box.y+box.height-40)
  await page.waitForTimeout(200)
  const boundaryCanvas = await canvas.screenshot()
  for (let i=0;i<3;i++) {
    await page.mouse.move(box.x+100,box.y+100)
    await page.mouse.down()
    await page.mouse.move(box.x+box.width-100,box.y+100,{steps:20})
    await page.mouse.up()
  }
  await page.mouse.move(box.x+box.width-25,box.y+box.height-40)
  await page.waitForTimeout(200)
  assert.deepEqual(await canvas.screenshot(),boundaryCanvas,'additional past-boundary drags cannot move candles')
  await page.mouse.move(box.x+box.width-100,box.y+100)
  await page.mouse.down()
  await page.mouse.move(box.x+100,box.y+100,{steps:20})
  await page.mouse.up()
  await page.mouse.move(box.x+box.width-25,box.y+box.height-40)
  await page.waitForTimeout(200)
  assert.notDeepEqual(await canvas.screenshot(),boundaryCanvas,'browsing back toward recent candles remains enabled')
  await page.screenshot({path:'test-results/history-boundary.png',fullPage:true})
  verifiedListing = true
  await page.reload()
  await page.locator('.stock-chart-canvas canvas').first().waitFor()
  for (let i=0;i<8;i++) {
    await page.mouse.move(box.x+100,box.y+100)
    await page.mouse.down()
    await page.mouse.move(box.x+box.width-100,box.y+100,{steps:20})
    await page.mouse.up()
    await page.waitForTimeout(100)
  }
  await page.getByText('已到上市首日 · 2025-01-01',{exact:true}).waitFor()
  const watched = page.getByRole('complementary',{name:'股票列表'})
  const listSocket=marketSockets.findLast(connection=>connection.symbols.length===symbols.length)
  assert(listSocket,'watchlist has a subscription for all its symbols')
  const liveQuote={symbol:symbols[0],price:5.02,previousClose:5.03,change:-.01,changePct:-.20,fetchedAt:Date.now()+100,source:'browser-fixture',bids:[],asks:[]}
  for(const connection of marketSockets.filter(connection=>connection.symbols.includes(symbols[0]))) {
    try { connection.socket.send(JSON.stringify({type:'snapshot',symbol:symbols[0],quote:liveQuote,updatedAt:Date.now()})) } catch { /* Previously unmounted chart socket. */ }
  }
  const firstRow=watched.locator('.stock-row').filter({hasText:'长白山'})
  await firstRow.getByText('-0.20%',{exact:true}).waitFor()
  assert.equal(await firstRow.locator('.stock-price').innerText(),'5.02')
  assert(await firstRow.locator('.stock-change').evaluate(el=>el.classList.contains('down')))
  listSocket.socket.send(JSON.stringify({type:'snapshot',symbol:symbols[1],quote:{...liveQuote,symbol:symbols[1],price:11,changePct:10,fetchedAt:Date.now()+200},updatedAt:Date.now()}))
  const secondRow=watched.locator('.stock-row').filter({hasText:'大有能源'})
  await secondRow.getByText('+10.00%',{exact:true}).waitFor()
  assert.equal(await secondRow.locator('.stock-price').innerText(),'11.00','unselected stock also receives realtime quotes')
  await page.getByRole('button',{name:'日K',exact:true}).click()
  assert.equal(await firstRow.locator('.stock-price').innerText(),'5.02','historical bars cannot overwrite realtime prices')
  await page.screenshot({path:'test-results/watchlist-realtime.png',fullPage:true})
  await editor.fill('保留我的问题')
  await page.getByRole('button',{name:'隐藏AI会话',exact:true}).click()
  await page.getByRole('button',{name:'AI分析 冰山冷热',exact:true}).click()
  await page.getByRole('button',{name:'移除引用 冰山冷热',exact:true}).waitFor()
  await page.getByText('会话：新会话',{exact:true}).waitFor()
  assert.doesNotMatch(await editor.innerText(),/保留我的问题/,'AI analysis starts a clean conversation')
  await page.getByRole('button',{name:'AI分析 冰山冷热',exact:true}).click()
  assert.equal(await page.locator('.stock-token').count(),1,'repeated AI clicks do not duplicate references')
  await editor.press('End')
  await editor.pressSequentially('分析后续走势')
  const stockAnalysisRequest=page.waitForRequest(request=>request.method()==='POST'&&request.url().endsWith('/messages'))
  await page.getByRole('button',{name:'发送消息',exact:true}).click()
  assert.deepEqual((await stockAnalysisRequest).postDataJSON().symbols,['000530.SZ'],'new conversation includes selected stock')
  await page.getByText('已完成',{exact:true}).waitFor()
  await page.screenshot({path:'test-results/watchlist-ai-reference.png',fullPage:true})
  await page.locator('.stock-pick').filter({hasText:'大有能源'}).click()
  rejectSend=false
  await editor.fill('继续分析')
  const followupRequest=page.waitForRequest(request=>request.method()==='POST'&&request.url().endsWith('/messages'))
  await page.getByRole('button',{name:'发送消息',exact:true}).click()
  assert.deepEqual((await followupRequest).postDataJSON().symbols,[],'conversation follow-up must not silently switch to the selected chart stock')
  await page.screenshot({path:'test-results/history-pagination-metrics.png',fullPage:true})
  assert.deepEqual(errors, [])
  console.log('PASS: workspace, stock editor, persisted source citations, missing source fallback, Chinese directions, quantities, all intraday indicators, red/green percentage axis; no browser errors')
} finally { await browser.close() }
