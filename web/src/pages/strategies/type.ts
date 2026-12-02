export interface Rule {
  op?: string | null; args?: Rule[]; left?: Rule; right?: Rule;
  field?: string | null; indicator?: string | null; window?: number; lag?: number;
  constant?: string | null;
}
export interface StrategyDefinition {
  name: string;
  universe: {type: 'fixed' | 'watchlist'; symbols: string[]};
  period: 'day'; adjust: 'qfq'; condition: Rule;
}
export interface Strategy {
  id: number; name: string; version: number;
  status: 'draft' | 'enabled' | 'paused' | 'archived';
  prompt: string; definition: StrategyDefinition; explanation: string;
  schedule_time: string; trading_days_only: boolean; email_enabled: boolean;
  notify_mode: 'always' | 'triggered'; next_run_at: number | null;
}
export interface StrategyDraft {
  id: number; jobId: number; status: 'queued' | 'running' | 'ready' | 'clarification' | 'failed';
  result: {definition?: StrategyDefinition; explanation?: string; questions?: string[]} | null;
}
export interface RuleResult {
  rule: string; value: boolean | null; children?: RuleResult[];
  left?: string | null; right?: string | null;
}
export interface StrategyExecution {
  id: number; strategy_id: number; version: number; status: string;
  run_id: number | null; scheduled_for: number; created_at: number;
  error: string | null; delivery_status: string | null;
  result: {summary?: string; answer?: string; researchError?: string; dataDate?: string;
    items?: (RuleResult & {symbol: string; dataDate?: string; missing: string[]})[]} | null;
}
export interface Profile {
  username: string; email: string; pendingEmail: string; emailVerified: boolean;
  emailVersion: number; mailAvailable: boolean;
}
export interface Notice {
  id: number; title: string; summary: string; created_at: number; read_at: number | null;
  execution_id: number; strategy_id: number;
}
