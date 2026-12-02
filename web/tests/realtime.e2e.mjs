import assert from 'node:assert/strict'
import { chromium } from '@playwright/test'

// An operator supplies a short-lived test session in memory; never embed credentials in fixtures.
const token = process.env.ST_TEST_BROWSER_TOKEN
assert(token, 'ST_TEST_BROWSER_TOKEN is required')
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const context = await browser.newContext()
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => {
    if (message.type() === 'error') console.log('browser:', message.text().replace(/ticket=[A-Za-z0-9]+/g, 'ticket=[redacted]'))
  })
  await page.goto('http://127.0.0.1:5789/login')
  await page.evaluate(value => localStorage.setItem('st_token', value), token)
  const result = await page.evaluate(async () => {
    const { subscribeMarket } = await import('/src/pages/home/lib/realtime.ts')
    return await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => { stop(); reject(new Error('No snapshot via Traefik within 40 seconds')) }, 40_000)
      const stop = subscribeMarket('600519.SH', snapshot => {
        clearTimeout(timeout)
        stop()
        resolve({ symbol: snapshot.symbol, hasQuote: Boolean(snapshot.quote), hasIntraday: Boolean(snapshot.intraday) })
      }, () => {})
    })
  })
  assert.equal(result.symbol, '600519.SH')
  assert(result.hasQuote || result.hasIntraday)
  assert.deepEqual(errors, [])
  console.log('PASS: native browser WS through Vite and Traefik, authenticated ticket, real ingest snapshot, unsubscribe')
} finally {
  await browser.close()
}
