import assert from 'node:assert/strict'
import { chromium } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdir } from 'node:fs/promises'

// Generate the actual Python tool payload, never a hand-written alternative schema.
const artifact = JSON.parse(execFileSync('uv', ['run', 'python', '-c',
  "import json; from tests.test_chart_analysis import bars,request; from agent.tools.chart_analysis import build_artifact; print(json.dumps(build_artifact(bars(),request(indicators=['MA','BOLL','MACD','RSI','VOL'],drawings=['fibonacci','support_resistance','trend','range']),'chart-1-1'),ensure_ascii=True))"
], { cwd: '../services/trading_analytics', encoding: 'utf8' }))
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const context = await browser.newContext({viewport:{width:1720,height:1100}})
await context.addInitScript(() => {
  localStorage.setItem('st_token','chart-e2e'); localStorage.setItem('st_username','chart-e2e')
})
let submitted = false, finished = false, receipt = null, chartClient = false
let streamConnections=0, resumedCursor=null
const traces=[
  {id:'fetch',title:'获取分析证据',status:'completed',message:'行情及新闻已获取'},
  {id:'tool-1',title:'计算指标与绘图',status:'completed',message:'已计算斐波那契与均线',arguments:{indicators:artifact.indicators},result:artifact.observations},
  {id:'draw-1',title:'操控主图',status:'completed',message:'主图已应用指标及绘图'}
]
await context.route('**/v1/**', async route => {
  const req = route.request(), path = new URL(req.url()).pathname
  let data = {}
  if (path.endsWith('/watchlist')) data = {symbols:['600519.SH']}
  else if (path.endsWith('/search')) data = {items:[{symbol:'600519.SH',name:'贵州茅台',exchange:'SH',pinyinAbbr:'GZMT'}]}
  else if (path.endsWith('/bars')) data = {bars:artifact.bars,adjusted:true,hasMore:false}
  else if (path.endsWith('/quote')) data = {symbol:'600519.SH',price:199,previousClose:198,fetchedAt:Date.now()}
  else if (path.endsWith('/intraday')) data = {symbol:'600519.SH',date:null,points:[],availableDates:[]}
  else if (path.endsWith('/conversations')) data = req.method()==='POST' ? {id:1,title:'技术分析'} : {items:submitted?[{id:1,title:'技术分析'}]:[]}
  else if (path.endsWith('/messages')) {
    if (req.method()==='POST') { submitted=true; chartClient=req.postDataJSON().chartClient; data={runId:1} }
    else data={items:finished?[{id:2,role:'assistant',content:'趋势、动量与量价相互验证 [E1]。',runId:1}]:[],activeRunId:submitted&&!finished?1:null}
  } else if (path.endsWith('/events')) {
    streamConnections++
    if(streamConnections===1){
      await route.fulfill({status:200,contentType:'text/event-stream',body:traces.map((trace,i)=>`id: ${i+1}\nevent: trace\ndata: ${JSON.stringify(trace)}\n\n`).join('')+'id: 4\nevent: draft_reset\ndata: {"round":1}\n\nid: 5\nevent: token\ndata: {"text":"旧草稿必须替换"}\n\n'}); return
    }
    resumedCursor=req.headers()['last-event-id']
    await route.fulfill({status:200,contentType:'text/event-stream',body:`id: 5\nevent: token\ndata: {"text":"重复内容不得显示"}\n\nid: 6\nevent: draft_reset\ndata: {"round":2}\n\nid: 7\nevent: token\ndata: {"text":"新的流式分析"}\n\nid: 8\nevent: chart\ndata: ${JSON.stringify(artifact)}\n\nid: 9\nevent: done\ndata: {}\n\n`}); return
  } else if (path.endsWith('/result')) { receipt=req.postDataJSON(); data={chartId:artifact.id} }
  else if (path.endsWith('/runs/1')) data={runId:1,status:finished?'succeeded':'running',charts:[artifact],trace:traces,result:{evidence:[{id:'E1',kind:'technical',text:artifact.observations.join('；'),source:'技术工具',published:'2026-11-08',numbers:{}}],notes:[]}}
  await route.fulfill({status:200,json:{code:0,msg:'ok',data}})
})
const page = await context.newPage(), errors=[]
page.on('pageerror',e=>errors.push(e.message))
try {
  await page.goto('http://127.0.0.1:5789/home')
  await page.locator('.stock-chart-canvas canvas').first().waitFor()
  await page.getByRole('textbox',{name:'输入消息'}).fill('用斐波那契、均线和量价分析回撤')
  await page.getByRole('button',{name:'发送消息'}).click()
  await page.waitForFunction(()=>document.querySelectorAll('.analysis-chart canvas').length>0)
  for(let i=0;i<80&&!receipt;i++) await page.waitForTimeout(100)
  assert.equal(chartClient,true)
  assert.deepEqual(receipt,{status:'applied'})
  assert.equal(resumedCursor,'5')
  assert.equal(await page.getByText('旧草稿必须替换',{exact:true}).count(),0)
  assert.equal(await page.getByText('重复内容不得显示',{exact:true}).count(),0)
  await page.getByText('新的流式分析',{exact:true}).waitFor()
  assert.equal(await page.locator('.stock-chart-canvas').getAttribute('data-agent-chart'),artifact.id)
  assert.equal(await page.locator('.stock-chart-canvas').getAttribute('data-agent-indicators'),artifact.indicators.join(','))
  assert.equal(Number(await page.locator('.stock-chart').getAttribute('data-drawing-count')),artifact.drawings.length)
  await page.locator('.process-group > summary').first().click()
  await page.getByRole('list',{name:'工具调用详情'}).waitFor()
  await page.getByText('计算指标与绘图',{exact:true}).click()
  await page.getByText('调用参数',{exact:true}).waitFor()
  await mkdir('test-results',{recursive:true})
  await page.screenshot({path:'test-results/agent-auto-chart-tool-chain.png',fullPage:true})
  assert.equal(await page.locator('.analysis-chart').count(),1)
  const image = await page.locator('.analysis-chart canvas').first().evaluate(c=>c.toDataURL())
  assert(image.length>1000,'chart contains painted canvas')
  await page.getByRole('button',{name:'应用绘图到主图'}).click()
  await page.getByText('绘图已应用到主图，可撤销',{exact:true}).waitFor()
  const total=artifact.drawings.length
  assert.equal(Number(await page.locator('.stock-chart').getAttribute('data-drawing-count')),total)
  await page.getByRole('button',{name:'应用绘图到主图'}).click()
  assert.equal(Number(await page.locator('.stock-chart').getAttribute('data-drawing-count')),total)
  await page.getByRole('button',{name:'周K',exact:true}).click()
  await page.getByRole('button',{name:'应用绘图到主图'}).click()
  await page.getByText('请将主图切换至相同标的、日线和复权口径后重试',{exact:true}).waitFor()
  await page.getByRole('button',{name:'日K',exact:true}).click()
  finished=true
  await page.reload()
  await page.locator('.analysis-chart canvas').first().waitFor()
  await page.locator('.process-group > summary').first().click()
  await page.getByRole('list',{name:'工具调用详情'}).waitFor()
  await page.getByText('待检验论点：检验回撤与量价',{exact:true}).waitFor()
  await page.waitForTimeout(400)
  await mkdir('test-results',{recursive:true})
  await page.screenshot({path:'test-results/agent-technical-charts.png',fullPage:true})
  await page.getByRole('button',{name:'放大分析图'}).click()
  await page.getByRole('dialog').locator('canvas').first().waitFor()
  await page.waitForTimeout(300)
  const size=await page.getByRole('dialog').boundingBox()
  assert(size.width>900 && size.width<1720)
  await page.screenshot({path:'test-results/agent-technical-charts-expanded.png',fullPage:true})
  assert.deepEqual(errors,[])
  console.log('PASS: real Python series, multi-pane rendering, receipt, main-chart apply, idempotence, period guard and history restore')
} finally { await browser.close() }
