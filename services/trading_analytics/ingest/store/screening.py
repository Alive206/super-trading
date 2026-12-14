"""Batch reads of market-owned daily history, bounded per symbol."""

from datetime import date
from typing import Any

from psycopg.rows import dict_row

from shared.db import Pool


async def universe(pool: Pool) -> list[dict[str, Any]]:
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT symbol,name FROM trade_market_stock_basic WHERE list_status='L' ORDER BY symbol"
        )
        return list(await cur.fetchall())


async def batch(
    pool: Pool, symbols: list[str], day: date, limit: int, adjusted: bool
) -> list[dict[str, Any]]:
    async with (
        pool.connection() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute("SET LOCAL statement_timeout = '45000'")
        # Identifiers are fixed code, parameters are always bound.
        if adjusted:
            query = """
                SELECT s.symbol,k.*,f.factor FROM unnest(%s::varchar[]) s(symbol)
                CROSS JOIN LATERAL (
                    SELECT trade_date,open,high,low,close,volume,amount
                    FROM trade_market_kline_bar
                    WHERE symbol=s.symbol AND period='day' AND trade_date<=%s
                    ORDER BY trade_date DESC LIMIT %s
                ) k LEFT JOIN LATERAL (
                    SELECT factor FROM trade_market_adj_factor
                    WHERE symbol=s.symbol AND trade_date<=k.trade_date
                    ORDER BY trade_date DESC LIMIT 1
                ) f ON true ORDER BY s.symbol,k.trade_date
            """
        else:
            query = """
                SELECT s.symbol,k.*,NULL::numeric AS factor
                FROM unnest(%s::varchar[]) s(symbol) CROSS JOIN LATERAL (
                    SELECT trade_date,open,high,low,close,volume,amount
                    FROM trade_market_kline_bar
                    WHERE symbol=s.symbol AND period='day' AND trade_date<=%s
                    ORDER BY trade_date DESC LIMIT %s
                ) k ORDER BY s.symbol,k.trade_date
            """
        await cur.execute(query, (symbols, day, limit))
        return list(await cur.fetchall())
