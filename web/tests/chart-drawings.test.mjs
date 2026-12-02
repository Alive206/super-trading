import test from 'node:test'
import assert from 'node:assert/strict'
import { fibonacciLevels, rangeMeasurement } from '../src/components/chart/lib/drawing-math.ts'
import { drawingStorageKey, readDrawings, writeDrawings, DrawingHistory } from '../src/components/chart/lib/drawing-storage.ts'
import { DrawingController } from '../src/components/chart/lib/drawing-controller.ts'
import { chartData, chartPeriod } from '../src/components/chart/lib/market-adapter.ts'

const record = () => ({ id: 'line-1', name: 'segment', points: [{ timestamp: 1736438400000, value: 10 }, { timestamp: 1736697600000, value: 20 }], style: { color: '#d7a64a', width: 1, dashed: false }, lock: false, visible: true })
const memory = () => { const map = new Map(); return { getItem: key => map.get(key) ?? null, setItem: (key, value) => map.set(key, value) } }

test('Fibonacci levels reverse with the anchor direction and include the 1.618 extension', () => {
  const forward = fibonacciLevels(100, 200), reverse = fibonacciLevels(200, 100)
  assert.equal(forward[0].value, 200)
  assert.equal(forward.find(l => l.ratio === .618).value, 138.2)
  assert.equal(reverse.find(l => l.ratio === .618).value, 161.8)
  assert.ok(Math.abs(forward.at(-1).value - 38.2) < 1e-9)
  assert.ok(fibonacciLevels(10, 10).every(l => l.value === 10))
})

test('measurement separates trading bars from natural days and handles zero base price', () => {
  const measure = rangeMeasurement({ timestamp: Date.UTC(2026, 10, 27), dataIndex: 10, value: 100 }, { timestamp: Date.UTC(2026, 10, 30), dataIndex: 11, value: 90 })
  assert.deepEqual(measure, { delta: -10, percent: -10, bars: 2, days: 3 })
  assert.equal(rangeMeasurement({ value: 0 }, { value: 5 }).percent, null)
  assert.equal(rangeMeasurement({}, {}).bars, null)
  const timestamps = [Date.UTC(2026, 10, 27), Date.UTC(2026, 10, 30)]
  assert.equal(rangeMeasurement({ timestamp: timestamps[0], value: 100 }, { timestamp: timestamps[1], value: 90 }, timestamps).bars, 2, 'restored date-only anchors resolve against current trading bars')
})

test('storage round-trips anchors/styles with user, symbol, adjustment and timeframe isolation', () => {
  const storage = memory(), key = drawingStorageKey('user:甲', '600519.SH', 'qfq', 'day')
  assert.equal(writeDrawings(storage, key, [record()]), '')
  assert.deepEqual(readDrawings(storage, key).records, [record()])
  for (const alternative of [drawingStorageKey('demo', '600519.SH', 'qfq', 'day'), drawingStorageKey('user:甲', '000001.SH', 'qfq', 'day'), drawingStorageKey('user:甲', '600519.SH', 'raw', 'day'), drawingStorageKey('user:甲', '600519.SH', 'qfq', 'week')]) {
    assert.deepEqual(readDrawings(storage, alternative).records, [])
  }
})

test('corrupt, duplicate and unsupported drawing data is rejected without mutating storage', () => {
  for (const bad of ['{', JSON.stringify({ schemaVersion: 2, records: [] }), JSON.stringify({ schemaVersion: 1, records: [record(), record()] }), JSON.stringify({ schemaVersion: 1, records: [{ ...record(), name: '__proto__' }] }), JSON.stringify({ schemaVersion: 1, records: [{ ...record(), points: [{ timestamp: 1, value: 10 }] }] })]) {
    const storage = memory(); storage.setItem('key', bad)
    assert.ok(readDrawings(storage, 'key').error)
    assert.deepEqual(readDrawings(storage, 'key').records, [])
    assert.equal(storage.getItem('key'), bad)
  }
  assert.ok(writeDrawings({ setItem() { throw new Error('quota') } }, 'key', [record()]))
})

test('history preserves snapshots, treats one drag as one edit and invalidates redo after a new edit', () => {
  const r = record(), history = new DrawingHistory([r])
  const moved = { ...r, points: [{ ...r.points[0], value: 12 }, r.points[1]] }
  history.commit([moved]); moved.points[0].value = 999
  assert.equal(history.records[0].points[0].value, 12)
  assert.equal(history.past.length, 1)
  history.undo(); assert.deepEqual(history.records, [r])
  history.redo(); assert.equal(history.records[0].points[0].value, 12)
  history.undo(); history.commit([])
  assert.equal(history.redo(), false)
  history.undo(); assert.deepEqual(history.records, [r])
})

function fakeChart() {
  const overlays = new Map()
  return {
    overlays,
    createOverlay(o) { overlays.set(o.id, { currentStep: -1, lock: false, ...o }); return o.id },
    removeOverlay(filter) { for (const [id, o] of overlays) if (!filter || filter.id === id) { o.onRemoved?.({ overlay: o }); overlays.delete(id) } },
    overrideOverlay(patch) { for (const [id, o] of overlays) if (!patch.id || patch.id === id) overlays.set(id, { ...o, ...patch }) },
    getDataList() { return [] },
    getPeriod() { return { type: 'day', span: 1 } },
  }
}

test('controller saves completed edits, cancels unfinished drawings and restores lock/visibility on undo', () => {
  const storage = memory(), key = 'controller-test', chart = fakeChart(), c = new DrawingController(storage, key)
  c.attach(chart); c.begin('segment')
  let o = [...chart.overlays.values()][0]
  o.points = record().points; o.onDrawEnd({ overlay: o })
  const id = o.id
  assert.equal(readDrawings(storage, key).records.length, 1)
  c.updateRecord(id, { lock: true }); assert.equal(chart.overlays.get(id).lock, true)
  c.updateRecord(id, { visible: false }); assert.equal(chart.overlays.get(id).visible, false)
  c.undo(); assert.equal(chart.overlays.get(id).visible, true)
  c.undo(); assert.equal(chart.overlays.get(id).lock, false)
  c.redo(); assert.equal(chart.overlays.get(id).lock, true)
  c.begin('stFibonacci'); assert.equal(chart.overlays.size, 2)
  c.cancel(); assert.equal(chart.overlays.size, 1)
  assert.equal(c.getSnapshot().records.length, 1)
  c.clear(); assert.equal(chart.overlays.size, 0)
  c.undo(); assert.equal(chart.overlays.size, 1)
  const restored = new DrawingController(storage, key)
  assert.equal(restored.getSnapshot().records[0].lock, true)
})

test('global hiding does not change per-object visibility or create history entries', () => {
  const storage = memory(); writeDrawings(storage, 'key', [record()])
  const c = new DrawingController(storage, 'key'), chart = fakeChart(); c.attach(chart)
  c.toggleHidden(); assert.equal(chart.overlays.get('line-1').visible, false)
  assert.equal(c.getSnapshot().records[0].visible, true)
  assert.equal(c.getSnapshot().undoCount, 0)
  c.toggleHidden(); assert.equal(chart.overlays.get('line-1').visible, true)
})

test('an unfinished brush stroke cannot corrupt existing saved drawings', () => {
  const storage = memory(); writeDrawings(storage, 'key', [record()])
  const c = new DrawingController(storage, 'key'), chart = fakeChart(); c.attach(chart)
  c.begin('brush')
  const stroke = [...chart.overlays.values()].find(o => o.name === 'brush')
  stroke.points = [{ timestamp: 1736438400000, value: 10 }]
  stroke.onDrawEnd({ overlay: stroke })
  assert.equal(chart.overlays.size, 1)
  assert.equal(c.getSnapshot().activeTool, 'cursor')
  assert.deepEqual(readDrawings(storage, 'key').records, [record()])
})

test('market adapter uses Shanghai trading dates and keeps shares/yuan units intact', () => {
  const [data] = chartData([{ date: '2026-12-01', open: 10, high: 12, low: 9, close: 11, volume: 10000, amount: 110000 }])
  assert.equal(data.timestamp, Date.UTC(2026, 10, 30, 16))
  assert.equal(data.volume, 10000)
  assert.equal(data.turnover, 110000)
  assert.deepEqual(chartPeriod('quarter'), { type: 'month', span: 3 })
})

test('agent drawings preserve manual drawings, replay idempotently and undo as one edit', () => {
  const storage = memory(); writeDrawings(storage, 'key', [record()])
  const controller = new DrawingController(storage, 'key'), chart = fakeChart()
  chart.getDataList = () => record().points.map(point => ({timestamp:point.timestamp}))
  controller.attach(chart)
  const drawings = [{ name: 'stFibonacci', points: record().points }]
  controller.applyAnalysis('chart-123-1', drawings)
  assert.equal(controller.getSnapshot().records.length, 2)
  controller.applyAnalysis('chart-123-1', drawings)
  assert.equal(controller.getSnapshot().records.length, 2)
  assert.equal(controller.getSnapshot().undoCount, 1)
  assert.deepEqual(controller.getSnapshot().records[0], record())
  assert.equal(controller.getSnapshot().records[1].agentChartId, 'chart-123-1')
  assert.throws(() => controller.applyAnalysis('chart-123-2', [{name: 'bad', points: []}]))
  assert.throws(() => controller.applyAnalysis('chart-123-2', [{name: 'segment', points: [{timestamp:1,value:10}]}]))
  controller.undo()
  assert.deepEqual(controller.getSnapshot().records, [record()])
})
