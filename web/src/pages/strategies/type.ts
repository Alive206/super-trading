export interface Rule {
  op?: string | null; args?: Rule[]; left?: Rule; right?: Rule;
  field?: string | null; indicator?: string | null; window?: number; lag?: number;
  constant?: string | null;
}
export interface StrategyDefinition {
  name: string;
  universe: {type: 'fixed' | 'watchlist' | 'market'; symbols: string[]};
  period: 'day'; adjust: 'qfq' | 'raw'; condition: Rule;
  selection?: {metric: 'return' | 'factor_score'; window: number; top: number} | null;
  assumptions?: string[];
  factors?: {id: string; name: string; rationale: string; condition: Rule; weight: string; evidenceIds: string[]}[];
  minimumScore?: number | null;
  generationReview?: Pick<NonNullable<StrategyDraft['result']>, 'evidence' | 'missing' | 'validation'> | null;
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
  result: {definition?: StrategyDefinition; explanation?: string; assumptions?: string[]; questions?: string[];
    evidence?: {id: string; kind: string; symbol: string | null; source: string; retrievedAt: string; data: unknown}[];
    missing?: string[];
    validation?: {status: string; note: string; screenMissing?: string;
      screen?: {summary?: string; dataDate?: string; coverage?: {eligible: number; total: number}};
      items: {symbol: string; dataDate?: string; observations?: number; triggered?: number; meanForward5SessionReturnPct?: number | null; missing?: string}[]};
  } | null;
}
export interface RuleResult {
  rule: string; value: boolean | null; children?: RuleResult[];
  left?: string | null; right?: string | null;
  factorScore?: string | null; factors?: (RuleResult & {id: string; name: string; weight: string})[];
}
export interface StrategyExecution {
  id: number; strategy_id: number; version: number; status: string;
  run_id: number | null; scheduled_for: number; created_at: number;
  error: string | null; delivery_status: string | null;
  result: {summary?: string; answer?: string; researchError?: string; dataDate?: string;
    adjust?: 'qfq' | 'raw'; rankingScope?: 'market' | 'covered';
    coverage?: {total: number; scanned: number; eligible: number; matched: number; missing: number; insufficient: number; unadjusted: number; timedOut: boolean};
    items?: (RuleResult & {symbol: string; name?: string; rank?: number; score?: string | null; dataDate?: string; missing: string[]})[]} | null;
}
export interface Profile {
  username: string; email: string; pendingEmail: string; emailVerified: boolean;
  emailVersion: number; mailAvailable: boolean;
}
export interface Notice {
  id: number; title: string; summary: string; created_at: number; read_at: number | null;
  execution_id: number; strategy_id: number;
}
