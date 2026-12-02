import assert from 'node:assert/strict';
import { chromium } from '@playwright/test';
import { mkdir } from 'node:fs/promises';

const browser = await chromium.launch({channel: 'chrome', headless: true});
const context = await browser.newContext({viewport: {width: 1600, height: 1000}});
await context.addInitScript(() => {localStorage.setItem('st_token', 'isolated-strategy-test'); localStorage.setItem('st_username', 'browser-test');});
let created = false, unread = true, lastBody;
const definition = {name: '茅台量价观察', universe: {type: 'fixed', symbols: ['600519.SH']}, period: 'day', adjust: 'qfq', condition: {op: 'gt', left: {field: 'close'}, right: {constant: '100'}}};
const strategy = {id: 1, version: 1, name: definition.name, definition, prompt: '检查600519.SH，收盘价上穿20日均线且成交量超过前5日均量1.5倍', explanation: '收盘价上穿20日均线，且成交量 > 前5日均量 × 1.5', status: 'enabled', schedule_time: '16:00', trading_days_only: true, email_enabled: false, notify_mode: 'always', next_run_at: Date.now() + 86400000};
const execution = {id: 11, strategy_id: 1, version: 1, status: 'succeeded', scheduled_for: Date.now(), run_id: null, delivery_status: null, result: {summary: '条件未满足', dataDate: '2026-12-02', items: [{symbol: '600519.SH', rule: '收盘价 > 100', value: false, left: '99', right: '100', missing: []}], answer: ''}};
const notice = {id: 5, title: strategy.name, summary: '条件未满足', strategy_id: 1, execution_id: 11, created_at: Date.now(), read_at: null};
await context.route('**/v1/**', async route => {
  const r = route.request(), path = new URL(r.url()).pathname;
  let data = {};
  if (path.endsWith('/events')) {await route.fulfill({status: 200, contentType: 'text/event-stream', body: ': heartbeat\n\n'}); return;}
  if (path === '/v1/account/profile') data = {username: 'browser-test', email: 'test@example.com', pendingEmail: '', emailVerified: true, emailVersion: 1, mailAvailable: true};
  else if (path === '/v1/agent/notifications') data = {items: [notice], unreadCount: unread ? 1 : 0, total: 1};
  else if (path === '/v1/agent/notifications/5') {unread = false; data = {...notice, read_at: Date.now()};}
  else if (path === '/v1/agent/strategies') {
    if (r.method() === 'POST') {created = true; lastBody = r.postDataJSON(); data = strategy;}
    else data = {items: created ? [strategy] : [], total: created ? 1 : 0, mailAvailable: true};
  } else if (path === '/v1/agent/strategy-drafts') data = {id: 7, jobId: 7, status: 'ready', result: {definition, explanation: strategy.explanation, questions: []}};
  else if (path === '/v1/agent/strategies/1') data = strategy;
  else if (path === '/v1/agent/strategies/1/runs') data = {items: [execution]};
  else if (path === '/v1/agent/strategies/1/runs/11') data = execution;
  await route.fulfill({status: 200, json: {code: 0, msg: 'ok', data}});
});
const page = await context.newPage(), errors = [];
page.on('pageerror', error => errors.push(error.message));
try {
  await page.goto('http://127.0.0.1:5789/strategies');
  await page.getByText('暂无策略', {exact: true}).waitFor();
  await page.getByRole('link', {name: '新建策略'}).click();
  await page.getByLabel('策略描述', {exact: true}).fill(strategy.prompt);
  await page.getByRole('button', {name: '生成策略', exact: true}).click();
  await page.getByText(strategy.explanation, {exact: true}).waitFor();
  await mkdir('test-results', {recursive: true});
  await page.screenshot({path: 'test-results/strategy-editor.png', fullPage: true});
  await page.getByRole('button', {name: '启用策略', exact: true}).click();
  await page.waitForURL('**/strategies/1');
  assert.equal(lastBody.draftId, 7);
  assert.equal(lastBody.status, 'enabled');
  assert.equal(lastBody.scheduleTime, '16:00');
  await page.getByRole('heading', {name: strategy.name}).waitFor();
  await page.getByRole('link', {name: '查看', exact: true}).click();
  await page.getByRole('heading', {name: '策略报告'}).waitFor();
  await page.getByText('实际值 99 · 对比值 100').waitFor();
  await page.getByRole('link', {name: /^消息/}).click();
  await page.getByRole('heading', {name: '消息', exact: true}).waitFor();
  await page.getByRole('link', {name: /茅台量价观察/}).click();
  await page.waitForURL('**/strategies/1/runs/11');
  await page.screenshot({path: 'test-results/strategy-report.png', fullPage: true});
  await page.goto('http://127.0.0.1:5789/settings');
  await page.getByRole('heading', {name: '账号与邮箱'}).waitFor();
  assert.equal(errors.length, 0, errors.join('\n'));
  await context.clearCookies();
  await context.addInitScript(() => localStorage.clear());
  await page.evaluate(() => localStorage.clear());
  await page.goto('http://127.0.0.1:5789/login');
  await page.getByLabel('用户名或邮箱', {exact: true}).waitFor();
  await page.getByRole('button', {name: '立即注册'}).click();
  await page.getByLabel('邮箱（选填）', {exact: true}).waitFor();
  console.log('Strategy creation, report, notifications, settings and email registration passed.');
} finally {await browser.close();}
