import test from 'node:test'
import assert from 'node:assert/strict'
import { average, aggregateBars, overlayValues, macd, oscillator } from '../src/pages/home/lib/indicators.ts'

const bar = (date, open, high, low, close, volume, amount) => ({ date, open, high, low, close, volume, amount })

test('weekly aggregation crosses months without splitting the trading week and conserves OHLCV', () => {
  const bars = [bar('2026-11-30', 10, 13, 9, 12, 100, 1100), bar('2026-12-01', 12, 15, 11, 14, 200, 2600), bar('2026-12-07', 14, 16, 13, 15, 300, 4350)]
  assert.deepEqual(aggregateBars(bars, 'week'), [bar('2026-11-30', 10, 15, 9, 14, 300, 3700), bars[2]])
  assert.equal(bars[0].high, 13, 'aggregation must not mutate source bars')
  assert.equal(aggregateBars(bars, 'quarter').length, 1)
  assert.equal(aggregateBars(bars, 'month').length, 2)
})

test('moving averages omit incomplete windows and BOLL uses a 20-period standard deviation', () => {
  assert.deepEqual(average([1, 2, 3, 4], 3), [null, null, 2, 3])
  const values = Array.from({ length: 20 }, (_, i) => i + 1)
  const [mid, upper, lower] = overlayValues(values, 'BOLL')
  assert.equal(mid.values.at(-1), 10.5)
  assert.equal(upper.values.at(-1), 10.5 + 2 * Math.sqrt(33.25))
  assert.equal(lower.values.at(-1), 10.5 - 2 * Math.sqrt(33.25))
  assert.deepEqual(overlayValues(values, 'none'), [])
})

test('constant prices yield zero MACD and finite oscillators without divisions by zero', () => {
  const bars = Array.from({ length: 80 }, (_, i) => bar(`2026-${String(1 + Math.floor(i / 28)).padStart(2, '0')}-${String(1 + i % 28).padStart(2, '0')}`, 10, 10, 10, 10, 100, 1000))
  assert.ok(macd(bars).histogram.every((value) => value === 0))
  for (const type of ['KDJ', 'RSI', 'WR', 'CCI']) {
    assert.ok(oscillator(bars, type).every((series) => series.values.every((value) => value === null || Number.isFinite(value))))
  }
})
