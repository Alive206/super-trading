import assert from 'node:assert/strict'
import { chromium, expect } from '@playwright/test'

const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const context = await browser.newContext({ viewport: { width: 1280, height: 1100 } })
  await context.addInitScript(() => {
    localStorage.setItem('st_token', 'model-settings-test')
    localStorage.setItem('st_username', 'browser-test')
  })
  const writes = []
  let config = { hasKey: false, displayName: '自定义', baseUrl: '', apiKeyLast4: '',
    apiProtocol: 'openai-responses', modelMain: '', modelFast: '', models: [], updatedAt: '' }
  await context.route('**/v1/**', async route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    let data = {}
    if (path === '/v1/account/llm-config') {
      if (req.method() === 'PUT') {
        const input = req.postDataJSON()
        writes.push(input)
        const { apiKey, ...fields } = input
        config = { ...config, ...fields, hasKey: true, apiKeyLast4: apiKey ? apiKey.slice(-4) : config.apiKeyLast4 }
      }
      data = config
    } else if (path === '/v1/agent/models') {
      data = { items: [{ name: 'Model A', model: 'model-a' }, { name: 'Model B', model: 'model-b' }] }
    } else if (path === '/v1/account/profile') {
      data = { email: '', pendingEmail: '', emailVerified: false, mailAvailable: false }
    } else if (path === '/v1/agent/notifications') data = { items: [], unreadCount: 0 }
    await route.fulfill({ json: { code: 0, msg: 'ok', data } })
  })
  const page = await context.newPage()
  await page.goto('http://127.0.0.1:5789/settings')
  const panel = page.getByRole('region', { name: '模型配置' })
  const save = panel.getByRole('button', { name: '保存', exact: true })
  await expect(save).toBeEnabled()
  await panel.getByRole('textbox', { name: 'API 地址', exact: true }).fill('https://api.example.com/v1')
  await panel.getByLabel('API 密钥', { exact: true }).fill('test-model-secret-1234')
  await save.click()
  await expect(panel.getByRole('status')).toHaveText('已保存')
  assert.equal(writes[0].models.length, 0, 'credentials can be saved before discovering models')
  await panel.getByRole('button', { name: '获取可用模型' }).click()
  await expect(panel.getByLabel('模型 1 显示名称')).toHaveValue('Model A')
  for (const [label, value] of [
    ['OpenAI Chat Completions', 'openai-chat-completions'],
    ['OpenAI Responses', 'openai-responses'],
    ['Anthropic Messages', 'anthropic-messages'],
    ['Gemini API', 'gemini-api'],
  ]) {
    await panel.getByRole('combobox', { name: 'API 协议' }).click()
    await page.getByRole('option', { name: label, exact: true }).click()
    await expect(save).toBeEnabled()
    await save.click()
    await expect(save).toBeEnabled()
    assert.equal(writes.at(-1).apiProtocol, value)
    assert.equal(writes.at(-1).apiKey, '', 'repeated saves retain the existing key')
  }
  await panel.getByLabel('模型 1 ID', { exact: true }).fill('renamed-model')
  await expect(panel.getByLabel('模型 1 ID', { exact: true })).toBeFocused()
  await save.click()
  await expect(save).toBeEnabled()
  assert.equal(writes.at(-1).models[0].model, 'renamed-model')
  console.log('Model settings: initial save, discovery, four protocols, repeated overwrite and stable editing passed')
} finally {
  await browser.close()
}
