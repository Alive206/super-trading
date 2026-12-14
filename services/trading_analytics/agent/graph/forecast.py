"""Enforce a final, evidence-linked short-horizon section without inventing forecasts."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

TITLE = "未来1—5个交易日趋势预测总结"
DISCLAIMER = "仅供研究参考，不构成投资建议。"
HEADING = re.compile(r"(?m)^#{1,6}\s+未来\s*1\s*[—–至到~～-]\s*5\s*个交易日趋势预测总结\s*$")
CITATION = re.compile(r"\[(E[1-9]\d*)\]")


def section(answer: str) -> str | None:
    matches = list(HEADING.finditer(answer))
    if not matches:
        return None
    return answer[matches[-1].end() :].strip()


def forecast_problems(
    answer: str, evidence: list[dict[str, Any]], symbols: list[str], today: date | None = None
) -> list[str]:
    if not symbols:
        return []
    text = section(answer)
    if text is None:
        return [f"正文最后必须有独立标题“## {TITLE}”，不能以数据列表结束"]
    problems = []
    if re.search(r"(?m)^#{1,6}\s+", text):
        problems.append("趋势预测总结必须是正文最后一节，之后只能保留研究参考说明")
    known = {item["id"]: item for item in evidence}
    for symbol in symbols:
        # Each symbol gets its own paragraph block, preserving its evidence scope.
        block = text
        if len(symbols) > 1:
            position = text.find(symbol)
            if position < 0:
                problems.append(f"趋势预测总结缺少{symbol}的单独判断")
                continue
            end = min(
                [
                    p
                    for other in symbols
                    if other != symbol and (p := text.find(other, position + len(symbol))) >= 0
                ]
                or [len(text)]
            )
            block = text[position:end]
        for horizon in ("1—2", "3—5"):
            first, last = horizon.split("—")
            match = re.search(
                rf"(?:未来|第)?{first}\s*[—–至到~～-]\s*{last}\s*个?交易日[^\n]*", block
            )
            if not match:
                problems.append(f"{symbol}总结须包含{horizon}个交易日方向判断")
                continue
            line = match.group()
            if not any(word in line for word in ("看涨", "看跌", "中性", "无法判断", "暂不判断")):
                problems.append(f"{symbol}的{horizon}个交易日缺少中文方向或无法判断说明")
            refs = CITATION.findall(line)
            if (
                "无法判断" not in line
                and "暂不判断" not in line
                and not any(
                    ref in known
                    and known[ref].get("symbol") == symbol
                    and known[ref].get("kind") in {"price", "technical"}
                    and (today is None or fresh(known[ref], today))
                    for ref in refs
                )
            ):
                problems.append(f"{symbol}的{horizon}个交易日判断必须引用本轮同标的行情或技术证据")
        if not all(label in block for label in ("成立条件", "失效条件", "证据")):
            problems.append(f"{symbol}总结须给出成立条件、失效条件及相关证据")
        if not any(ref in known for ref in CITATION.findall(block)) and known:
            problems.append(f"{symbol}总结缺少有效本轮证据引用")
    return problems


def fresh(item: dict[str, Any], today: date) -> bool:
    try:
        return (today - date.fromisoformat(str(item.get("published")))).days in range(8)
    except ValueError:
        return False


def incomplete_response(metadata: dict[str, Any]) -> bool:
    return metadata.get("finish_reason") in {"length", "max_tokens"} or (
        metadata.get("status") == "incomplete" or bool(metadata.get("incomplete_details"))
    )


def ensure_forecast(
    answer: str, evidence: list[dict[str, Any]], symbols: list[str], today: date
) -> tuple[str, bool]:
    """If repair was exhausted, append an honest unavailable section, never a made-up direction."""
    if not forecast_problems(answer, evidence, symbols, today):
        return answer, False
    body = answer.replace(DISCLAIMER, "").rstrip()
    existing = list(HEADING.finditer(body))
    if existing:
        body = body[: existing[-1].start()].rstrip()
    lines = [body, f"\n## {TITLE}", "预测总结未完成有效校验，以下保留已取得证据，暂不补造方向。"]
    for symbol in symbols:
        items = [
            item
            for item in evidence
            if item.get("symbol") == symbol and item.get("kind") in {"price", "technical"}
        ][:3]
        refs = " ".join(f"[{item['id']}]" for item in items)
        lines.extend(
            [
                f"\n**{symbol}**",
                f"- 1—2个交易日：无法判断；现有证据不足以形成通过校验的短期预测。{refs}",
                f"- 3—5个交易日：无法判断；不能将当前走势直接外推为确定趋势。{refs}",
                "- 成立条件：补齐同口径且时间有效的量价与技术证据，并通过预测校验后再判断。",
                "- 失效条件：当前未发布有效方向判断；数据缺失或校验失败时不得据此推断走势。",
                "- 相关证据：",
            ]
        )
        if not items:
            lines.append("  - 本轮没有取得该标的可核实的行情或技术证据。")
        for item in items:
            published = item.get("published")
            try:
                stale = not published or (today - date.fromisoformat(published)).days not in range(
                    8
                )
            except ValueError:
                stale = True
            text = str(item.get("text", "")).replace("\n", " ")[:500]
            lines.append(
                f"  - {text} [{item['id']}]"
                + ("（日期缺失或过旧，不足以支撑短期方向）" if stale else "")
            )
    lines.append(f"\n{DISCLAIMER}")
    return "\n".join(lines), True
