from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.market_types import Bar

SHANGHAI = ZoneInfo("Asia/Shanghai")
SYMBOL = re.compile(r"^[0-9]{6}\.(SH|SZ|BJ)$")


class Expression(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: (
        Literal[
            "and",
            "or",
            "gt",
            "gte",
            "lt",
            "lte",
            "cross_above",
            "cross_below",
            "mul",
            "add",
            "sub",
            "div",
        ]
        | None
    ) = None
    args: list[Expression] = Field(default_factory=list, max_length=8)
    left: Expression | None = None
    right: Expression | None = None
    field: Literal["open", "high", "low", "close", "volume"] | None = None
    indicator: Literal["SMA"] | None = None
    window: int = Field(default=1, ge=1, le=120)
    lag: int = Field(default=0, ge=0, le=120)
    constant: str | None = None

    @model_validator(mode="after")
    def shape(self) -> Expression:
        if sum([self.op is not None, self.field is not None, self.constant is not None]) != 1:
            raise ValueError("表达式必须为运算、字段或常数之一")
        if self.op:
            if (
                self.field
                or self.indicator
                or self.constant is not None
                or self.lag
                or self.window != 1
            ):
                raise ValueError("运算节点不能包含数值字段")
            if self.op in {"and", "or", "mul", "add", "sub", "div"}:
                if not self.args or self.left or self.right:
                    raise ValueError("逻辑/乘法运算需要args")
                if self.op in {"mul", "add", "sub", "div"} and len(self.args) != 2:
                    raise ValueError("数值运算需要两个参数")
            elif not self.left or not self.right or self.args:
                raise ValueError("比较运算需要left/right")
        elif self.args or self.left or self.right:
            raise ValueError("数值节点不能包含子节点")
        if self.constant is not None:
            try:
                value = Decimal(self.constant)
            except InvalidOperation as exc:
                raise ValueError("常数格式错误") from exc
            if not value.is_finite() or abs(value) > Decimal("1000000000000"):
                raise ValueError("常数超出范围")
            if self.indicator or self.lag or self.window != 1:
                raise ValueError("常数不能带指标")
        if self.field and not self.indicator and self.window != 1:
            raise ValueError("周期参数需要SMA指标")
        return self


class Universe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["fixed", "watchlist", "market"] = "fixed"
    symbols: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def valid(self) -> Universe:
        if self.type == "fixed" and not self.symbols:
            raise ValueError("请指定标的")
        if self.type != "fixed" and self.symbols:
            raise ValueError("动态范围不能同时指定固定标的")
        if len(set(self.symbols)) != len(self.symbols) or any(
            not SYMBOL.fullmatch(s) for s in self.symbols
        ):
            raise ValueError("标的代码不合法或重复")
        return self


def check_tree(node: Expression, depth: int = 0) -> tuple[str, int, int]:
    if depth > 6:
        raise ValueError("策略规则嵌套过深")
    if not node.op:
        return "number", node.window + node.lag, 1
    children = node.args or [c for c in (node.left, node.right) if c is not None]
    kinds, samples, counts = [], [], []
    for child in children:
        assert child is not None
        kind, sample, count = check_tree(child, depth + 1)
        kinds.append(kind)
        samples.append(sample)
        counts.append(count)
    expected = "boolean" if node.op in {"and", "or"} else "number"
    if any(kind != expected for kind in kinds):
        raise ValueError("规则条件与数值表达式类型不匹配")
    count = 1 + sum(counts)
    if count > 40:
        raise ValueError("策略规则超过40个节点")
    return (
        "number" if node.op in {"mul", "add", "sub", "div"} else "boolean",
        max(samples) + int(node.op in {"cross_above", "cross_below"}),
        count,
    )


def uses_market_data(node: Expression) -> bool:
    return bool(
        node.field
        or any(
            uses_market_data(child)
            for child in [*node.args, *[c for c in (node.left, node.right) if c is not None]]
        )
    )


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: Literal["return", "factor_score"] = "return"
    window: int = Field(default=20, ge=1, le=120)
    top: int = Field(default=5, ge=1, le=5)


class Factor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    name: str = Field(min_length=1, max_length=80)
    rationale: str = Field(min_length=1, max_length=600)
    condition: Expression
    weight: str = "1"
    evidenceIds: list[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def valid(self) -> Factor:
        kind, samples, _ = check_tree(self.condition)
        if kind != "boolean" or samples > 130 or not uses_market_data(self.condition):
            raise ValueError("因子必须是有市场数据支撑的布尔条件，最多130根日线")
        try:
            weight = Decimal(self.weight)
        except InvalidOperation as exc:
            raise ValueError("因子权重格式错误") from exc
        if not weight.is_finite() or not 0 < weight <= 100:
            raise ValueError("因子权重须大于0且不超过100")
        return self


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schemaVersion: Literal[1] = 1
    name: str = Field(min_length=1, max_length=100)
    universe: Universe
    period: Literal["day"] = "day"
    adjust: Literal["qfq", "raw"] = "qfq"
    condition: Expression
    selection: Selection | None = None
    assumptions: list[str] = Field(default_factory=list, max_length=10)
    factors: list[Factor] = Field(default_factory=list, max_length=8)
    minimumScore: int | None = Field(default=None, ge=0, le=100)
    generationReview: dict[str, Any] | None = None

    @model_validator(mode="after")
    def executable(self) -> Definition:
        kind, samples, _ = check_tree(self.condition)
        if kind != "boolean" or samples > 130 or not uses_market_data(self.condition):
            raise ValueError("需要可执行的条件，最多130根日线")
        if len({f.id for f in self.factors}) != len(self.factors):
            raise ValueError("因子ID不能重复")
        if self.minimumScore is not None and not self.factors:
            raise ValueError("最低评分需要因子")
        if self.selection and self.selection.metric == "factor_score" and not self.factors:
            raise ValueError("因子评分排名需要因子")
        if self.universe.type == "market" and self.selection is None:
            self.selection = Selection()
        if self.universe.type != "market" and self.selection is not None:
            raise ValueError("排名选股请使用全市场范围；固定标的和自选股直接计算条件")
        return self


def describe_definition(definition: Definition) -> str:
    explanation = describe(definition.condition)
    if definition.selection:
        s = definition.selection
        metric = "多因子加权评分" if s.metric == "factor_score" else f"近{s.window}个交易日涨幅"
        explanation += f"；按{metric}从高到低，选前{s.top}只"
    if definition.factors:
        explanation += "；因子条件满足计入权重，归一化评分0—100分，缺数据不计为零"
        if definition.minimumScore is not None:
            explanation += f"；评分至少{definition.minimumScore}分"
    return explanation


def describe(node: Expression) -> str:
    labels = {
        "open": "开盘价",
        "high": "最高价",
        "low": "最低价",
        "close": "收盘价",
        "volume": "成交量",
    }
    if node.constant is not None:
        return node.constant
    if node.field:
        value = labels[node.field]
        if node.indicator:
            value = f"{value}{node.window}日均值"
        return f"前{node.lag}日的{value}" if node.lag else value
    if node.op in {"and", "or", "mul", "add", "sub", "div"}:
        separator = {
            "and": " 且 ",
            "or": " 或 ",
            "mul": " × ",
            "add": " + ",
            "sub": " − ",
            "div": " ÷ ",
        }[node.op]
        return "(" + separator.join(describe(a) for a in node.args) + ")"
    assert node.left and node.right
    operators = {
        "gt": ">",
        "gte": "≥",
        "lt": "<",
        "lte": "≤",
        "cross_above": "上穿",
        "cross_below": "下穿",
    }
    return f"{describe(node.left)} {operators[str(node.op)]} {describe(node.right)}"


def number(node: Expression, bars: list[Bar], offset: int = 0) -> Decimal | None:
    if node.constant is not None:
        return Decimal(node.constant)
    if node.op in {"mul", "add", "sub", "div"}:
        values = [number(a, bars, offset) for a in node.args]
        a, b = values
        if a is None or b is None:
            return None
        if node.op == "div":
            return a / b if b else None
        if node.op == "add":
            return a + b
        if node.op == "sub":
            return a - b
        return a * b
    end = len(bars) - node.lag - offset
    start = end - node.window
    if start < 0 or end <= 0 or not node.field:
        return None
    numbers = [Decimal(str(getattr(b, node.field))) for b in bars[start:end]]
    if not all(v.is_finite() for v in numbers):
        return None
    return sum(numbers, Decimal(0)) / len(numbers)


def required_samples(definition: Definition) -> int:
    return max(
        check_tree(definition.condition)[1],
        *(check_tree(f.condition)[1] for f in definition.factors),
        definition.selection.window + 1
        if definition.selection and definition.selection.metric == "return"
        else 1,
    )


def evaluate_definition(definition: Definition, bars: list[Bar]) -> dict[str, Any]:
    result = evaluate(definition.condition, bars)
    if not definition.factors:
        return result
    factors = [
        {"id": f.id, "name": f.name, "weight": f.weight, **evaluate(f.condition, bars)}
        for f in definition.factors
    ]
    score = None
    if all(f["value"] is not None for f in factors):
        total = sum((Decimal(f.weight) for f in definition.factors), Decimal(0))
        matched = sum((Decimal(f["weight"]) for f in factors if f["value"]), Decimal(0))
        score = matched / total * 100
    elif result["value"] is not False:
        result["value"] = None
    if definition.minimumScore is not None:
        gate = None if score is None else score >= definition.minimumScore
        result["value"] = (
            False
            if False in (result["value"], gate)
            else (None if None in (result["value"], gate) else True)
        )
    return {**result, "factors": factors, "factorScore": str(score) if score is not None else None}


def evaluate(node: Expression, bars: list[Bar]) -> dict[str, Any]:
    label = describe(node)
    if node.op in {"and", "or"}:
        children = [evaluate(a, bars) for a in node.args]
        values = [c["value"] for c in children]
        decisive = node.op != "and"
        combined = decisive if decisive in values else None if None in values else not decisive
        return {"rule": label, "value": combined, "children": children}
    assert node.left and node.right
    left, right = number(node.left, bars), number(node.right, bars)
    value: bool | None = None
    previous: dict[str, Any] = {}
    if left is not None and right is not None:
        if node.op in {"cross_above", "cross_below"}:
            pl, pr = number(node.left, bars, 1), number(node.right, bars, 1)
            previous = {
                "previousLeft": str(pl) if pl is not None else None,
                "previousRight": str(pr) if pr is not None else None,
            }
            if pl is not None and pr is not None:
                value = (
                    pl <= pr and left > right
                    if node.op == "cross_above"
                    else (pl >= pr and left < right)
                )
        else:
            value = {
                "gt": left > right,
                "gte": left >= right,
                "lt": left < right,
                "lte": left <= right,
            }[str(node.op)]
    return {
        "rule": label,
        "value": value,
        "left": str(left) if left is not None else None,
        "right": str(right) if right is not None else None,
        **previous,
    }


def next_due(clock: str, now: datetime) -> datetime:
    if not re.fullmatch(r"(?:1[6-9]|2[0-3]):[0-5][0-9]", clock):
        raise ValueError("收盘日线策略执行时间须在16:00至23:59")
    hour, minute = map(int, clock.split(":"))
    local = now.astimezone(SHANGHAI)
    target = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return target if target > local else target + timedelta(days=1)
