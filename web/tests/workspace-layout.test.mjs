import test from 'node:test'
import assert from 'node:assert/strict'
import { defaultLayout, fitPanels, panelWidth, readLayout } from '../src/pages/home/lib/workspace-layout.ts'

test('saved workspace sizes are validated, bounded and versioned', () => {
  for (const value of [null, '{', JSON.stringify({ version: 2 }), JSON.stringify([])]) {
    assert.deepEqual(readLayout(value), defaultLayout)
  }
  assert.deepEqual(readLayout(JSON.stringify({ version: 1, stocksWidth: 9999, chatWidth: -20, stocksHidden: true, chatHidden: 'true' })), { stocksWidth: 420, chatWidth: 280, stocksHidden: true, chatHidden: false })
  assert.equal(panelWidth('chat', NaN), 360)
})

test('both panels leave at least 480px for the chart across viewport and size combinations', () => {
  for (const available of [480, 768, 980, 1228, 1388, 1900]) {
    for (const stocksWidth of [220, 260, 420]) for (const chatWidth of [280, 360, 600]) {
      const fitted = fitPanels({ ...defaultLayout, stocksWidth, chatWidth }, available)
      assert.ok(fitted.stocks >= 220 && fitted.stocks <= 420)
      assert.ok(fitted.chat >= 280 && fitted.chat <= 600)
      const space = Math.max(available, fitted.minimum)
      assert.ok(space - fitted.stocks - fitted.chat >= 480)
      assert.ok(space - fitted.stocksMax - fitted.chat >= 480)
      assert.ok(space - fitted.chatMax - fitted.stocks >= 480)
    }
  }
})

test('collapsing releases the whole panel width without erasing preferred sizes', () => {
  const layout = { ...defaultLayout, stocksWidth: 320, chatWidth: 440 }
  assert.equal(fitPanels({ ...layout, chatHidden: true }, 1388).chat, 0)
  assert.equal(fitPanels({ ...layout, stocksHidden: true }, 1388).stocks, 0)
  assert.equal(fitPanels({ ...layout, stocksHidden: true, chatHidden: true }, 800).minimum, 480)
  assert.deepEqual(fitPanels(layout, 1388), { stocks: 320, chat: 440, minimum: 980, stocksMax: 420, chatMax: 588 })
  assert.deepEqual(layout, { ...defaultLayout, stocksWidth: 320, chatWidth: 440 })
})
