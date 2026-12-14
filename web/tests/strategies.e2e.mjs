import assert from 'node:assert/strict';
import { chromium } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { readFileSync } from 'node:fs';

const browser = await chromium.launch({channel: 'chrome', headless: true});
const baseURL = process.env.STRATEGY_TEST_BASE_URL || 'http://127.0.0.1:5789';
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const context = await browser.newContext({viewport: {width: 1600, height: 1000}});
await context.addInitScript(() => {localStorage.setItem('st_token', 'isolated-strategy-test'); localStorage.setItem('st_username', 'browser-test');});
let created = false, unread = true, lastBody, generationBody, manualBody;
const marketPreset = process.env.STRATEGY_MARKET_PRESET;
const definition = marketPreset ? JSON.parse(readFileSync(marketPreset, 'utf8')) : {name: '茅台量价观察', universe: {type: 'fixed', symbols: ['600519.SH']}, period: 'day', adjust: 'qfq', condition: {op: 'gt', left: {field: 'close'}, right: {constant: '100'}}};
const strategy = {id: 1, version: 1, name: definition.name, definition, prompt: marketPreset ? '每天从全市场选出近一个月上涨趋势最强的5只股票' : '检查600519.SH，收盘价上穿20日均线且成交量超过前5日均量1.5倍', explanation: marketPreset ? '收盘价高于20日均线，5日均线高于20日均线；按近20个交易日涨幅取前5只' : '收盘价上穿20日均线，且成交量 > 前5日均量 × 1.5', status: 'enabled', schedule_time: '16:00', trading_days_only: true, email_enabled: false, notify_mode: 'always', next_run_at: Date.now() + 86400000};
const execution = {id: 11, strategy_id: 1, version: 1, status: 'succeeded', scheduled_for: Date.now(), run_id: null, delivery_status: null, result: {summary: '条件未满足', dataDate: '2026-12-02', items: [{symbol: '600519.SH', rule: '收盘价 > 100', value: false, left: '99', right: '100', missing: []}], answer: ''}};
if (marketPreset) Object.assign(execution.result, {adjust: 'raw', rankingScope: 'covered', coverage: {total: 5581, scanned: 5581, eligible: 5, matched: 2, missing: 5576, insufficient: 0, unadjusted: 0, timedOut: false}});
const notice = {id: 5, title: strategy.name, summary: '条件未满足', strategy_id: 1, execution_id: 11, created_at: Date.now(), read_at: null};
await context.route('**/v1/**', async route => {
  const r = route.request(), path = new URL(r.url()).pathname;
  let data = {};
  if (path.endsWith('/events')) {await route.fulfill({status: 200, contentType: 'text/event-stream', body: ': heartbeat\n\n'}); return;}
  if (path === '/v1/account/profile') data = {username: 'browser-test', email: 'test@example.com', pendingEmail: '', emailVerified: true, emailVersion: 1, mailAvailable: true};
  else if (path === '/v1/account/llm-config') data = {hasKey: false, baseUrl: '', modelMain: '', modelFast: '', apiKeyLast4: ''};
  else if (path === '/v1/agent/notifications') data = {items: [notice], unreadCount: unread ? 1 : 0, total: 1};
  else if (path === '/v1/agent/notifications/5') {unread = false; data = {...notice, read_at: Date.now()};}
  else if (path === '/v1/agent/strategies') {
    if (r.method() === 'POST') {created = true; lastBody = r.postDataJSON(); data = strategy;}
    else data = {items: created ? [strategy] : [], total: created ? 1 : 0, mailAvailable: true};
  } else if (path === '/v1/agent/strategy-drafts') {generationBody = r.postDataJSON(); data = {id: 7, jobId: 7, status: 'ready', result: {definition, explanation: strategy.explanation, questions: []}};}
  else if (path === '/v1/agent/strategies/1') data = strategy;
  else if (path === '/v1/agent/strategies/1/runs') {
    if (r.method() === 'POST') {manualBody = r.postDataJSON(); data = {...execution, status: 'queued'};}
    else data = {items: [execution]};
  }
  else if (path === '/v1/agent/strategies/1/runs/11') data = execution;
  await route.fulfill({status: 200, json: {code: 0, msg: 'ok', data}});
});
const page = await context.newPage(), errors = [];
page.on('pageerror', error => errors.push(error.message));
try {
  await page.goto(`${baseURL}/strategies`);
  await page.getByText('暂无策略', {exact: true}).waitFor();
  const newStrategy = page.getByRole('link', {name: '新建策略'});
  const colors = await newStrategy.evaluate(el => {
    const style = getComputedStyle(el);
    return {foreground: style.color, background: style.backgroundColor};
  });
  function luminance(color) {
    const rgb = color.match(/\d+/g).slice(0, 3).map(value => {
      const channel = Number(value) / 255;
      return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    });
    return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
  }
  const foreground = luminance(colors.foreground), background = luminance(colors.background);
  assert((Math.max(foreground, background) + 0.05) / (Math.min(foreground, background) + 0.05) >= 4.5, `Unreadable button: ${JSON.stringify(colors)}`);
  await newStrategy.click();
  await page.getByRole('heading', {name: '新建策略', exact: true}).waitFor();
  await page.getByRole('button', {name: '全市场趋势前5只', exact: true}).waitFor();
  assert.equal(await page.getByLabel('执行时间（北京时间）').count(), 0);
  if (marketPreset) await page.getByRole('button', {name: '全市场趋势前5只', exact: true}).click();
  if (!['127.0.0.1', 'localhost'].includes(new URL(baseURL).hostname)) {
    assert.equal(await page.evaluate(() => window.isSecureContext), false);
    assert.equal(await page.evaluate(() => typeof crypto.randomUUID), 'undefined');
  }
  await page.getByLabel('策略描述', {exact: true}).fill(strategy.prompt);
  await page.getByRole('button', {name: '生成策略', exact: true}).click();
  await page.getByText(strategy.explanation, {exact: true}).waitFor();
  if (marketPreset) {
    await page.getByText('全市场筛选 · 日线 · 不复权', {exact: true}).waitFor();
    await page.getByText('采用的默认参数', {exact: true}).waitFor();
    for (const assumption of definition.assumptions) await page.getByText(assumption, {exact: true}).waitFor();
    await page.getByRole('button', {name: '调整设置', exact: true}).click();
    await page.getByLabel('执行时间（北京时间）').waitFor();
    await page.getByRole('button', {name: '收起设置', exact: true}).click();
  }
  await mkdir('test-results', {recursive: true});
  await page.waitForTimeout(200);
  await page.screenshot({path: marketPreset ? 'test-results/strategy-simple-market-editor.png' : 'test-results/strategy-editor.png', fullPage: true});
  await page.getByRole('button', {name: '确认并启用', exact: true}).click();
  await page.waitForURL('**/strategies/1');
  assert.equal(lastBody.draftId, 7);
  assert.equal(lastBody.status, 'enabled');
  assert.equal(lastBody.scheduleTime, '16:00');
  assert.match(lastBody.clientRequestId, uuidPattern);
  assert.match(generationBody.clientRequestId, uuidPattern);
  await page.getByRole('heading', {name: strategy.name}).waitFor();
  const manualRequest = page.waitForResponse(response => response.url().endsWith('/strategies/1/runs') && response.request().method() === 'POST');
  await page.getByRole('button', {name: '立即执行', exact: true}).click();
  await manualRequest;
  assert.match(manualBody.clientRequestId, uuidPattern);
  await page.getByRole('link', {name: '查看', exact: true}).click();
  await page.getByRole('heading', {name: '策略报告'}).waitFor();
  await page.getByText('实际值 99 · 对比值 100').waitFor();
  if (marketPreset) await page.getByText('排名仅适用于已覆盖标的，不能代表完整市场。', {exact: true}).waitFor();
  await page.getByRole('link', {name: /^消息/}).click();
  await page.getByRole('heading', {name: '消息', exact: true}).waitFor();
  await page.getByRole('link', {name: new RegExp(strategy.name)}).click();
  await page.waitForURL('**/strategies/1/runs/11');
  await page.screenshot({path: 'test-results/strategy-report.png', fullPage: true});
  await page.goto(`${baseURL}/settings`);
  await page.getByRole('heading', {name: '账号与邮箱'}).waitFor();
  assert.equal(errors.length, 0, errors.join('\n'));
  await context.clearCookies();
  await context.addInitScript(() => localStorage.clear());
  await page.evaluate(() => localStorage.clear());
  await page.goto(`${baseURL}/login`);
  await page.getByLabel('用户名或邮箱', {exact: true}).waitFor();
  await page.getByRole('button', {name: '立即注册'}).click();
  await page.getByLabel('邮箱（选填）', {exact: true}).waitFor();
  console.log('Strategy creation, report, notifications, settings and email registration passed.');
} finally {await browser.close();}
