import axios from 'axios'
import type { AnalysisChart } from './components/chart/analysis-types'
import { APIRequest } from '@/utils/request'
import {
  clearAuthSession,
  getAuthToken,
  saveAuthSession,
  UNAUTHORIZED_EVENT,
} from '@/utils/auth'

export { UNAUTHORIZED_EVENT }

const USERNAME_KEY = 'st_username'

export type Period = 'day' | 'week' | 'month'
export type Adjust = 'qfq' | 'raw'

export interface Session {
  token: string
  username: string
}

export interface StockItem {
  symbol: string
  name: string
  exchange: string
  pinyinAbbr: string
}

export interface Bar {
  date: string
  open: number
  high: number
  low: number
  close: number
  volume: number
  amount: number
}

export interface MinutePoint {
  time: number
  price: number
  average: number | null
  volume: number
  amount: number
}
export interface IntradayData {
  symbol: string
  date: string | null
  availableDates: string[]
  points: MinutePoint[]
  source: string
}
export interface LiveQuote {
  symbol: string
  price: number | null
  previousClose: number | null
  open: number | null
  high: number | null
  low: number | null
  volume: number | null
  amount: number | null
  change: number | null
  changePct: number | null
  fetchedAt: number
  source: string
  average?: number | null
  turnoverRate?: number | null
  volumeRatio?: number | null
  pe?: number | null
  marketCap?: number | null
  floatMarketCap?: number | null
  bids?: DepthLevel[]
  asks?: DepthLevel[]
}
export interface DepthLevel {
  level: number
  price: number | null
  volume: number | null
}
export function getIntraday(symbol: string, date?: string): Promise<IntradayData> {
  return request('GET', `/market/stocks/${encodeURIComponent(symbol)}/intraday${date ? `?date=${date}` : ''}`)
}
export function getQuote(symbol: string): Promise<LiveQuote> {
  return request('GET', `/market/stocks/${encodeURIComponent(symbol)}/quote`)
}

export function createRealtimeTicket(): Promise<{ ticket: string; expiresAt: number }> {
  return request('POST', '/account/realtime/ticket')
}

export class ApiError extends Error {
  status: number
  code: number
  msg: string

  constructor(status: number, code: number, msg: string) {
    super(msg)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.msg = msg
  }
}

export function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.msg || '请求失败' : '请求失败，请稍后重试'
}

export function loadSession(): Session | null {
  const token = getAuthToken()
  const username = localStorage.getItem(USERNAME_KEY)
  return token && username ? { token, username } : null
}

export function saveSession({ token, username }: Session) {
  saveAuthSession(token, username)
}

export function clearSession() {
  clearAuthSession()
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  try {
    return await APIRequest<T>({
      method,
      url: path,
      data: body,
    })
  } catch (err) {
    if (err instanceof ApiError) throw err
    if (axios.isAxiosError(err)) {
      const status = err.response?.status ?? 0
      const payload = err.response?.data as { code?: number; msg?: string } | undefined
      throw new ApiError(status, payload?.code ?? -1, payload?.msg || (status ? `请求失败（${status}）` : '无法连接服务器'))
    }
    if (err instanceof Error && 'code' in err) {
      const apiErr = err as Error & { code?: number; status?: number }
      throw new ApiError(apiErr.status ?? 0, apiErr.code ?? -1, apiErr.message || '请求失败')
    }
    throw new ApiError(0, -1, '请求失败，请稍后重试')
  }
}

export async function register(username: string, password: string, email: string): Promise<void> {
  await request('POST', '/account/auth/register', { username, password, email })
}

export function login(username: string, password: string) {
  return request<{ token: string; expiresAt: number; userId: number; username: string }>(
    'POST',
    '/iam/login',
    { identifier: username, password },
  )
}

export async function getWatchlist(): Promise<string[]> {
  return (await request<{ symbols: string[] }>('GET', '/account/watchlist')).symbols
}

export async function addToWatchlist(symbol: string): Promise<string[]> {
  return (await request<{ symbols: string[] }>('POST', '/account/watchlist', { symbol })).symbols
}

export async function removeFromWatchlist(symbol: string): Promise<string[]> {
  const path = `/account/watchlist/${encodeURIComponent(symbol)}`
  return (await request<{ symbols: string[] }>('DELETE', path)).symbols
}

export async function searchStocks(q: string): Promise<StockItem[]> {
  const params = new URLSearchParams({ q, limit: '20' })
  return (await request<{ items: StockItem[] }>('GET', `/market/stocks/search?${params.toString()}`)).items
}

export async function syncStock(symbol: string): Promise<void> {
  await request('POST', `/market/stocks/${encodeURIComponent(symbol)}/sync`)
}

export async function getBars(symbol: string, period: Period, adjust: Adjust, limit = 500): Promise<Bar[]> {
  return (await getBarResult(symbol, period, adjust, limit)).bars
}

export interface BarResult {
  bars: Bar[]
  adjusted: boolean
  hasMore: boolean
  nextBefore: string | null
  cacheWarning?: string | null
  historyStart?: string | null
  listingDate?: string | null
}
export async function getBarResult(symbol: string, period: Period, adjust: Adjust, limit = 500, before?: string): Promise<BarResult> {
  const params = new URLSearchParams({ period, adjust, limit: String(limit) })
  if (before) params.set('before', before)
  const path = `/market/stocks/${encodeURIComponent(symbol)}/bars?${params.toString()}`
  return request<BarResult>('GET', path)
}

// ---- 智能分析（agent）----

export interface Conversation {
  id: number
  title: string
  createdAt: string
  updatedAt: string
}

export interface Message {
  id: number
  role: 'user' | 'assistant'
  content: string
  runId: number | null
  createdAt: string
}

export interface RunView {
  runId: number
  conversationId: number
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'interrupted'
  model: string | null
  confidence: 'high' | 'medium' | 'low' | null
  result: { answer: string; confidence: string; evidence: Evidence[]; notes: string[];
    usage?: {modelCalls: number; toolCalls: number};
    validation?: {passed: boolean; problems: string[]; confidenceBySymbol?: Record<string, string>}
  } | null
  error: string | null
  createdAt: string
  finishedAt: string | null
  charts?: AnalysisChart[]
  trace?: ToolTrace[]
}

export interface Evidence {
  id: string
  kind: string
  text: string
  source: string
  published: string | null
  url?: string | null
  numbers: Record<string, number>
}

export interface RunEvent {
  id: number
  // status | node | token | done | error。token 的 data 为 { text }，只是草稿，最终答案以 GET 运行为准。
  event: string
  data: unknown
}

export interface ToolTrace {
  id: string
  title: string
  status: 'running' | 'completed' | 'failed'
  message: string
  arguments?: unknown
  result?: unknown
  detail?: unknown
  seq?: number
  anchorSeq?: number
  time?: number
  callId?: string
  parentId?: string
  startedAt?: number
  finishedAt?: number
  kind?: 'node' | 'tool'
  node?: string
  tool?: string
}

export async function createConversation(title?: string): Promise<Conversation> {
  return request<Conversation>('POST', '/agent/conversations', title ? { title } : {})
}

export async function listConversations(): Promise<Conversation[]> {
  return (await request<{ items: Conversation[] }>('GET', '/agent/conversations')).items
}

export interface MessageList {
  items: Message[]
  // 正在运行的 runId，没有则为 null。刷新页面后据此续接事件流。
  activeRunId: number | null
}

export async function listMessages(conversationId: number): Promise<MessageList> {
  const path = `/agent/conversations/${conversationId}/messages`
  return request<MessageList>('GET', path)
}

export async function renameConversation(conversationId: number, title: string): Promise<Conversation> {
  return request<Conversation>('PATCH', `/agent/conversations/${conversationId}`, { title })
}

// 删除会话及其消息。会话有进行中的运行时服务端返回 409。
export async function deleteConversation(conversationId: number): Promise<void> {
  await request('DELETE', `/agent/conversations/${conversationId}`)
}

// 发送一个问题。clientRequestId 由前端生成：同一次点击的重试会返回同一个 runId，不重复执行。
export async function askQuestion(
  conversationId: number,
  clientRequestId: string,
  question: string,
  symbols: string[],
  model?: string,
): Promise<{ runId: number; status: string }> {
  return request('POST', `/agent/conversations/${conversationId}/messages`, {
    clientRequestId,
    question,
    symbols,
    model,
    chartClient: true,
  })
}

export async function getRun(runId: number): Promise<RunView> {
  return request<RunView>('GET', `/agent/runs/${runId}`)
}

export function reportChartResult(runId: number, chartId: string, status: 'rendered' | 'applied' | 'failed') {
  return request('POST', `/agent/runs/${runId}/charts/${encodeURIComponent(chartId)}/result`, { status })
}

// 读取运行事件流。使用 fetch 而不是 EventSource，因为 EventSource 无法携带 Authorization 头。
// 返回的 stop() 用于取消读取。断线后用 lastEventId 续传。
export function streamRunEvents(
  runId: number,
  onEvent: (e: RunEvent) => void,
  lastEventId = 0,
): { stop: () => void; done: Promise<void> } {
  const controller = new AbortController()
  const token = getAuthToken()
  const headers: Record<string, string> = { Accept: 'text/event-stream' }
  if (token) headers.Authorization = `Bearer ${token}`
  if (lastEventId > 0) headers['Last-Event-ID'] = String(lastEventId)

  const done = (async () => {
    let cursor=lastEventId;
    let failures=0;
    while(!controller.signal.aborted){
    if(cursor>0)headers['Last-Event-ID']=String(cursor);
    try {
    const res = await fetch(`/v1/agent/runs/${runId}/events`, {
      headers,
      signal: controller.signal,
    })
    if (res.status === 401) {
      clearAuthSession()
      return
    }
    if (!res.ok || !res.body) throw new ApiError(res.status, -1, '事件流不可用')

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    while (true) {
      const { value, done: finished } = await reader.read()
      if (finished) break
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g,'\n')
      let boundary = buffer.indexOf('\n\n')
      while (boundary !== -1) {
        const block = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const parsed = parseSseBlock(block)
        if (parsed && parsed.id>cursor) {
          cursor=parsed.id; failures=0; onEvent(parsed);
          if(parsed.event==='done'||parsed.event==='error') {await reader.cancel();return}
        }
        boundary = buffer.indexOf('\n\n')
      }
    }
    const run=await getRun(runId);
    if(['succeeded','failed','interrupted'].includes(run.status))return;
    } catch(err) {
      if(controller.signal.aborted)return;
      if(++failures>=4)throw err;
    }
    await new Promise<void>(resolve=>{
      const finish=()=>{clearTimeout(timer);controller.signal.removeEventListener('abort',finish);resolve()};
      const timer=setTimeout(finish,Math.min(500*2**failures,4000));
      controller.signal.addEventListener('abort',finish,{once:true});
    });
    }
  })().catch((err: unknown) => {
    if (controller.signal.aborted) return
    throw err
  })

  return { stop: () => controller.abort(), done }
}

// 解析一个 SSE 块。注释行（以 : 开头）与空块返回 null。
export function parseSseBlock(block: string): RunEvent | null {
  let id = 0
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    if (!line || line.startsWith(':')) continue
    const idx = line.indexOf(':')
    const field = idx === -1 ? line : line.slice(0, idx)
    const value = idx === -1 ? '' : line.slice(idx + 1).replace(/^ /, '')
    if (field === 'id') id = Number(value) || 0
    else if (field === 'event') event = value
    else if (field === 'data') dataLines.push(value)
  }
  if (dataLines.length === 0) return null
  let data: unknown = dataLines.join('\n')
  try {
    data = JSON.parse(String(data))
  } catch {
    // 保留原始文本。
  }
  return { id, event, data }
}

// ---- 模型配置（user）----

export interface ModelConfig {
  hasKey: boolean
  displayName: string
  baseUrl: string
  apiKeyLast4: string
  apiProtocol: ModelProtocol
  modelMain: string
  modelFast: string
  models: ModelCatalogEntry[]
  updatedAt: string
}

export type ModelProtocol = "openai-chat-completions" | "openai-responses" | "anthropic-messages" | "gemini-api"

export interface ModelCatalogEntry {
  name: string
  model: string
}

export interface ModelConfigInput {
  displayName: string
  baseUrl: string
  apiKey: string
  apiProtocol: ModelProtocol
  modelMain: string
  modelFast: string
  models: ModelCatalogEntry[]
}

// 读取自己的配置。响应不含 Key，只有是否已设置与末 4 位。
export function getModelConfig(): Promise<ModelConfig> {
  return request<ModelConfig>('GET', '/account/llm-config')
}

export async function getAvailableModels(input?: {baseUrl: string; apiKey: string; apiProtocol: ModelProtocol}): Promise<ModelCatalogEntry[]> {
  return (await request<{ items: ModelCatalogEntry[] }>(input ? 'POST' : 'GET', '/agent/models', input)).items
}

// 保存覆盖配置；apiKey 留空时保留已存密文，响应不含 Key。
export async function saveModelConfig(input: ModelConfigInput): Promise<ModelConfig> {
  const saved = await request<Omit<ModelConfig, 'hasKey'>>('PUT', '/account/llm-config', input)
  return { ...saved, hasKey: true }
}
