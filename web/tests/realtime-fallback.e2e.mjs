import assert from 'node:assert/strict'
import { chromium } from '@playwright/test'

const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage()
  let queries = 0
  let connection
  let sendSnapshots = true
  const symbol = '600519.SH'
  const data = { symbol, date: '2026-12-02', availableDates: ['2026-12-02'], points: [], source: 'fixture' }
  const quote = { symbol, price: 123, fetchedAt: Date.now(), source: 'fixture' }
  await page.route('**/v1/**', route => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/intraday')) queries++
    return route.fulfill({ json: { code: 0, msg: 'ok', data: path.endsWith('/ticket')
      ? { ticket: 'one-use-fixture', expiresAt: Date.now() + 30_000 }
      : path.endsWith('/intraday') ? data : quote } })
  })
  await page.routeWebSocket('**/v1/account/realtime/ws?*', socket => {
    connection = socket
    socket.onMessage(message => {
      assert.deepEqual(JSON.parse(String(message)).symbols, [symbol])
      if (sendSnapshots) socket.send(JSON.stringify({ type: 'snapshot', symbol, quote, intraday: data, updatedAt: Date.now() }))
    })
  })
  await page.goto('http://127.0.0.1:5789/login')
  await page.clock.install()
  await page.evaluate(async () => {
    const { default: React } = await import('/node_modules/.vite/deps/react.js')
    const { default: ReactDOM } = await import('/node_modules/.vite/deps/react-dom_client.js')
    const { useLiveMarket } = await import('/src/pages/home/hooks/useLiveMarket.ts')
    const host = document.createElement('output')
    host.id = 'hook-result'
    document.body.append(host)
    function Test() {
      const state = useLiveMarket('600519.SH', false)
      return React.createElement('span', null, String(state.quote?.price ?? 'loading'))
    }
    ReactDOM.createRoot(host).render(React.createElement(Test))
  })
  await page.waitForFunction(() => document.querySelector('#hook-result')?.textContent === '123')
  assert(connection)
  const initial = queries
  await page.clock.fastForward(16_000)
  assert.equal(queries, initial, 'healthy websocket suppresses HTTP polling')
  connection.send(JSON.stringify({ type: 'snapshot', symbol, quote: { ...quote, price: 456 }, intraday: data, updatedAt: Date.now() }))
  await page.waitForFunction(() => document.querySelector('#hook-result')?.textContent === '456')
  sendSnapshots = false
  await page.clock.fastForward(46_000)
  await page.waitForFunction(() => document.querySelector('#hook-result')?.textContent === '456')
  // No snapshots for 45 seconds must revive HTTP even if transport remains open.
  await page.clock.fastForward(15_000)
  await page.waitForResponse(response => response.url().includes('/intraday'))
  assert(queries > initial, 'stale websocket must restore HTTP updates')
  await page.waitForFunction(() => document.querySelector('#hook-result')?.textContent === '123')
  console.log('PASS: hook receives pushed quote, suppresses polling, restores HTTP after snapshot timeout')
} finally {
  await browser.close()
}
