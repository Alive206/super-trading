import { request } from '@/api';
import type { Notice, Strategy, StrategyDraft, StrategyExecution } from './type';
import type { StrategyDefinition } from './type';

export function universeText(definition: StrategyDefinition): string {
  return definition.universe.type === 'market' ? '全市场筛选'
    : definition.universe.type === 'watchlist' ? '本人自选股' : definition.universe.symbols.join('、');
}

export const listStrategies = (page = 1) => request<{items: Strategy[]; total: number; mailAvailable: boolean}>('GET', `/agent/strategies?page=${page}`);
export const getStrategy = (id: number) => request<Strategy>('GET', `/agent/strategies/${id}`);
export const generateStrategy = (prompt: string, clientRequestId: string) => request<StrategyDraft>('POST', '/agent/strategy-drafts', {prompt, clientRequestId});
export const getDraft = (id: number) => request<StrategyDraft>('GET', `/agent/strategy-drafts/${id}`);
export const saveStrategy = (body: unknown) => request<Strategy>('POST', '/agent/strategies', body);
export const updateStrategy = (id: number, body: unknown) => request<Strategy>('PATCH', `/agent/strategies/${id}`, body);
export const startStrategy = (id: number, clientRequestId: string) => request<StrategyExecution>('POST', `/agent/strategies/${id}/runs`, {clientRequestId});
export const listExecutions = (id: number, page = 1) => request<{items: StrategyExecution[]}>('GET', `/agent/strategies/${id}/runs?page=${page}`);
export const getExecution = (id: number, eid: number) => request<StrategyExecution>('GET', `/agent/strategies/${id}/runs/${eid}`);
export const listNotices = (page = 1, unread = false) => request<{items: Notice[]; unreadCount: number; total: number}>('GET', `/agent/notifications?page=${page}&unread=${unread}`);
export const readNotice = (id: number) => request<Notice>('PATCH', `/agent/notifications/${id}`);
export const readAllNotices = (throughId: number) => request('POST', '/agent/notifications/read-all', {throughId});
export const formatTime = (value?: number | null) => value ? new Intl.DateTimeFormat('zh-CN', {timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false}).format(value) : '—';
export const statusText: Record<string, string> = {draft: '草稿', enabled: '已启用', paused: '已暂停', archived: '已归档', queued: '排队中', running: '分析中', succeeded: '已完成', failed: '失败', limited: '报告未完成', interrupted: '已中断', blocked: '暂不可执行', skipped: '已跳过', missed: '已错过', pending: '待发送', sent: '已发送', cancelled: '已取消'};
