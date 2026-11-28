import { useEffect, useRef, useState } from 'react'
import {
  ApiError,
  addToWatchlist,
  errorMessage,
  getBars,
  getWatchlist,
  removeFromWatchlist,
  searchStocks,
  syncStock,
  type Adjust,
  type Bar,
  type Period,
  type StockItem,
} from '../api'
import { KLineChart } from './KLineChart'
import { AnalysisPanel } from './AnalysisPanel'
import { ModelSettings } from './ModelSettings'

const PERIODS: { value: Period; label: string }[] = [
  { value: 'day', label: '日线' },
  { value: 'week', label: '周线' },
  { value: 'month', label: '月线' },
]

const ADJUSTS: { value: Adjust; label: string }[] = [
  { value: 'qfq', label: '前复权' },
  { value: 'raw', label: '不复权' },
]

interface Props {
  username: string
  onLogout: () => void
}

interface SearchState {
  q: string
  items: StockItem[]
  error: string
}

interface BarsState {
  key: string
  bars: Bar[]
  error: string
}

export function MainScreen({ username, onLogout }: Props) {
  const [view, setView] = useState<'market' | 'analysis' | 'settings'>('market')
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState<SearchState | null>(null)
  const [names, setNames] = useState<Record<string, string>>({})
  const [watchlist, setWatchlist] = useState<string[]>([])
  const [watchError, setWatchError] = useState('')
  const [watchBusy, setWatchBusy] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
  const [ready, setReady] = useState<string | null>(null)
  const [syncMsg, setSyncMsg] = useState('')
  const [period, setPeriod] = useState<Period>('day')
  const [adjust, setAdjust] = useState<Adjust>('qfq')
  const [barsState, setBarsState] = useState<BarsState | null>(null)
  const selectSeq = useRef(0)

  const trimmed = query.trim()

  useEffect(() => {
    if (!trimmed) return
    let stale = false
    const timer = window.setTimeout(() => {
      searchStocks(trimmed).then(
        (items) => {
          if (stale) return
          setSearch({ q: trimmed, items, error: '' })
          setNames((prev) => ({
            ...prev,
            ...Object.fromEntries(items.map((i): [string, string] => [i.symbol, i.name])),
          }))
        },
        (err: unknown) => {
          if (!stale) setSearch({ q: trimmed, items: [], error: errorMessage(err) })
        },
      )
    }, 300)
    return () => {
      stale = true
      window.clearTimeout(timer)
    }
  }, [trimmed])

  useEffect(() => {
    let stale = false
    getWatchlist().then(
      (symbols) => {
        if (!stale) setWatchlist(symbols)
      },
      (err: unknown) => {
        if (!stale) setWatchError(errorMessage(err))
      },
    )
    return () => {
      stale = true
    }
  }, [])

  useEffect(() => {
    if (!selected || ready !== selected) return
    const key = `${selected}|${period}|${adjust}`
    let stale = false
    getBars(selected, period, adjust).then(
      (bars) => {
        if (!stale) setBarsState({ key, bars, error: '' })
      },
      (err: unknown) => {
        if (!stale) setBarsState({ key, bars: [], error: errorMessage(err) })
      },
    )
    return () => {
      stale = true
    }
  }, [selected, ready, period, adjust])

  async function selectSymbol(symbol: string) {
    const id = ++selectSeq.current
    setSelected(symbol)
    setReady(null)
    setSyncMsg('')
    let msg = ''
    try {
      await syncStock(symbol)
    } catch (err) {
      msg = err instanceof ApiError && err.status === 409 ? '同步进行中，请稍后' : errorMessage(err)
    }
    if (id === selectSeq.current) {
      setSyncMsg(msg)
      setReady(symbol)
    }
  }

  async function addSelected() {
    if (!selected) return
    setWatchBusy(true)
    setWatchError('')
    try {
      setWatchlist(await addToWatchlist(selected))
    } catch (err) {
      setWatchError(errorMessage(err))
    } finally {
      setWatchBusy(false)
    }
  }

  async function removeSymbol(symbol: string) {
    setWatchError('')
    try {
      setWatchlist(await removeFromWatchlist(symbol))
    } catch (err) {
      setWatchError(errorMessage(err))
    }
  }

  const label = (symbol: string) => (names[symbol] ? `${symbol} ${names[symbol]}` : symbol)
  const key = selected ? `${selected}|${period}|${adjust}` : ''
  const current = selected && ready === selected && barsState?.key === key ? barsState : null
  const searchCurrent = trimmed && search?.q === trimmed ? search : null
  const inWatchlist = selected !== null && watchlist.includes(selected)

  return (
    <div className="app">
      <header className="topbar">
        <strong>超级交易</strong>
        <nav className="view-switch" aria-label="视图">
          <button
            type="button"
            aria-pressed={view === 'market'}
            onClick={() => setView('market')}
          >
            行情
          </button>
          <button
            type="button"
            aria-pressed={view === 'analysis'}
            onClick={() => setView('analysis')}
          >
            分析
          </button>
          <button
            type="button"
            aria-pressed={view === 'settings'}
            onClick={() => setView('settings')}
          >
            模型配置
          </button>
        </nav>
        <div className="user">
          <span>{username}</span>
          <button type="button" onClick={onLogout}>
            退出登录
          </button>
        </div>
      </header>

      <div className="layout">
        <aside className="side">
          <section className="panel">
            <input
              className="search"
              type="search"
              placeholder="代码 / 名称 / 拼音首字母"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {trimmed && !searchCurrent && <p className="muted">搜索中…</p>}
            {searchCurrent?.error && <p className="error">{searchCurrent.error}</p>}
            {searchCurrent && !searchCurrent.error && searchCurrent.items.length === 0 && (
              <p className="muted">未找到匹配股票</p>
            )}
            {searchCurrent && searchCurrent.items.length > 0 && (
              <ul className="list">
                {searchCurrent.items.map((item) => (
                  <li key={item.symbol}>
                    <button type="button" className="row" onClick={() => selectSymbol(item.symbol)}>
                      <span>{item.name}</span>
                      <span className="sub">{item.symbol}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="panel">
            <div className="panel-head">
              <h3>自选</h3>
              <button
                type="button"
                onClick={addSelected}
                disabled={!selected || inWatchlist || watchBusy}
              >
                {inWatchlist ? '已在自选' : '加入自选'}
              </button>
            </div>
            {watchError && <p className="error">{watchError}</p>}
            <ul className="list">
              {watchlist.map((symbol) => (
                <li key={symbol} className={symbol === selected ? 'item active' : 'item'}>
                  <button type="button" className="row" onClick={() => selectSymbol(symbol)}>
                    {label(symbol)}
                  </button>
                  <button
                    type="button"
                    className="icon"
                    aria-label={`移除 ${symbol}`}
                    onClick={() => removeSymbol(symbol)}
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
            {watchlist.length === 0 && <p className="muted">暂无自选股</p>}
          </section>
        </aside>

        <main className="content">
          {view === 'settings' ? (
            <ModelSettings />
          ) : view === 'analysis' ? (
            <AnalysisPanel symbol={selected} />
          ) : (
          <>
          <div className="stock-head">
            <h2>{selected ? label(selected) : '未选择股票'}</h2>
            {selected && (
              <button type="button" onClick={() => selectSymbol(selected)}>
                重新同步
              </button>
            )}
          </div>

          <div className="toolbar">
            <div className="seg">
              {PERIODS.map((p) => (
                <button
                  key={p.value}
                  type="button"
                  className={p.value === period ? 'active' : ''}
                  aria-pressed={p.value === period}
                  onClick={() => setPeriod(p.value)}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <div className="seg">
              {ADJUSTS.map((a) => (
                <button
                  key={a.value}
                  type="button"
                  className={a.value === adjust ? 'active' : ''}
                  aria-pressed={a.value === adjust}
                  onClick={() => setAdjust(a.value)}
                >
                  {a.label}
                </button>
              ))}
            </div>
          </div>

          {syncMsg && <p className="error">{syncMsg}</p>}

          <div className="chart-area">
            {!selected ? (
              <p className="placeholder muted">请在左侧搜索或选择股票</p>
            ) : !current ? (
              <p className="placeholder muted">
                <span className="spinner" />
                加载中…
              </p>
            ) : current.error ? (
              <p className="placeholder error">{current.error}</p>
            ) : current.bars.length === 0 ? (
              <p className="placeholder muted">暂无数据</p>
            ) : (
              <KLineChart bars={current.bars} />
            )}
          </div>
          </>
          )}
        </main>
      </div>
    </div>
  )
}
