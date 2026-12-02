import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { MinutePoint } from "@/api";
import type { Indicator } from "../type";
import { average, macd, number, oscillator, overlayValues } from "../lib/indicators";
import { minuteBars, minuteSlots, percentChange, priceBounds } from "../lib/intraday";

const time = (value: number, date = false) => new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", ...(date ? { month: "2-digit", day: "2-digit" } : { hour: "2-digit", minute: "2-digit", hour12: false }),
}).format(value);
const red = "#d45248", green = "#5caa70";
const percent = (value: number | null) => value == null ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;

export function IntradayChart({ points, fiveDays, previousClose, overlay, indicator }: {
  points: MinutePoint[]; fiveDays: boolean; previousClose: number | null;
  overlay: "MA" | "BOLL" | "EMA" | "none"; indicator: Indicator;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [svgSize, setSvgSize] = useState({ width: 1100, height: 650 });
  useEffect(() => {
    if (!svgRef.current) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width > 0 && height > 0) setSvgSize({ width, height });
    });
    observer.observe(svgRef.current);
    return () => observer.disconnect();
  }, []);
  const id = useId().replaceAll(":", "");
  const bars = useMemo(() => minuteBars(points), [points]);
  const overlays = useMemo(() => overlayValues(points.map((p) => p.price), overlay), [points, overlay]);
  const technical = useMemo(() => indicator === "MACD" ? macd(bars) : null, [bars, indicator]);
  const oscillators = useMemo(() => technical ? [
    {name: "DIF", values: technical.dif, color: "#d79923"},
    {name: "DEA", values: technical.dea, color: "#668abb"},
  ] : oscillator(bars, indicator), [bars, indicator, technical]);
  const width = 1100, height = 650, left = 65, right = 76, top = 32, bottom = 355;
  const finite = (values: (number | null)[]) => values.filter((v): v is number => v != null && Number.isFinite(v));
  const prices = [...points.flatMap((p) => p.average == null ? [p.price] : [p.price, p.average]), ...overlays.flatMap((s) => finite(s.values))];
  const baseline = previousClose != null && previousClose > 0 ? previousClose : null;
  const [min, max] = priceBounds(prices, baseline);
  const slots = minuteSlots(points);
  const totalSlots = (fiveDays ? new Set(bars.map((b) => b.date)).size : 1) * 242;
  const slotX = (slot: number) => left + slot / Math.max(1, totalSlots - 1) * (width - left - right);
  const x = (i: number) => slotX(slots[i]);
  const y = (price: number) => bottom - (price - min) / (max - min) * (bottom - top);
  function path(values: (number | null)[], ordinate: (v: number) => number) {
    let gap = true;
    return values.map((value, i) => {
      if (value == null || !Number.isFinite(value)) { gap = true; return ""; }
      const result = `${gap ? "M" : "L"}${x(i)},${ordinate(value)}`;
      gap = false; return result;
    }).join(" ");
  }
  const volumeMax = Math.max(1, ...points.map((p) => p.volume));
  const selectedIndex = Math.min(hover ?? points.length - 1, points.length - 1);
  const selected = points[selectedIndex];
  const days = points.map((p, i) => i === 0 || time(p.time, true) !== time(points[i - 1].time, true) ? i : -1).filter((i) => i >= 0);
  const timeTicks = fiveDays
    ? days.map((index, day) => ({ slot: day * 242 + 120.5, label: time(points[index].time, true) }))
    : [
      { slot: 0, label: "09:30" }, { slot: 30, label: "10:00" },
      { slot: 60, label: "10:30" }, { slot: 90, label: "11:00" },
      { slot: 120.5, label: "11:30/13:00" }, { slot: 151, label: "13:30" },
      { slot: 181, label: "14:00" }, { slot: 211, label: "14:30" },
      { slot: 241, label: "15:00" },
    ];
  // Keep time labels legible when the SVG is stretched into a narrow workspace.
  const textScaleX = width / svgSize.width, textScaleY = height / svgSize.height;
  const hoverLabelWidth = 100 * textScaleX;
  const hoverLabelX = Math.max(left, Math.min(x(selectedIndex) - hoverLabelWidth / 2, width - right - hoverLabelWidth));
  const indicatorValues = [...oscillators.flatMap((s) => finite(s.values)), ...(technical?.histogram ?? [])];
  const indicatorMin = Math.min(0, ...indicatorValues), indicatorMax = Math.max(0, ...indicatorValues);
  const indicatorRange = indicatorMax - indicatorMin || 1;
  const iy = (value: number) => 610 - (value - indicatorMin) / indicatorRange * 108;
  const barWidth = Math.max(.5, (width - left - right) / totalSlots * .7);
  const volumeMA = [5, 10].map((period) => ({ name: `MA${period}`, values: average(points.map((p) => p.volume), period), color: period === 5 ? "#d79923" : "#668abb" }));
  return <div className="intraday-chart">
    <div className="intraday-readout">{selected && <>
      <span>{time(selected.time, true)} {time(selected.time)}</span><span>价格 {number(selected.price)}</span>
      <span style={{color: baseline == null ? "#aaa" : selected.price >= baseline ? red : green}}>涨幅 {percent(percentChange(selected.price, baseline))}</span>
      <span>均价 {number(selected.average ?? undefined)}</span><span>成交量 {number(selected.volume / 100)} 手</span>
    </>}</div>
    <div className="intraday-readout indicator-values"><span>{overlay}</span>{overlays.map((series) =>
      <span key={series.name} style={{color:series.color}}>{series.name}: {number(series.values[selectedIndex] ?? undefined)}</span>)}</div>
    <svg ref={svgRef} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img"
      aria-label={fiveDays ? "五日分时价格与成交量" : "实时分时价格与成交量"} data-indicator={indicator}
      onPointerMove={(event) => {
        const box = event.currentTarget.getBoundingClientRect(), px = (event.clientX - box.left) / box.width * width;
        setHover(points.reduce((nearest, _, i) => Math.abs(x(i) - px) < Math.abs(x(nearest) - px) ? i : nearest, 0));
      }} onPointerLeave={() => setHover(null)} onPointerCancel={() => setHover(null)}>
      <defs>{baseline != null && <>
        <clipPath id={`${id}-up`}><rect x={left} y={top} width={width-left-right} height={y(baseline)-top} /></clipPath>
        <clipPath id={`${id}-down`}><rect x={left} y={y(baseline)} width={width-left-right} height={bottom-y(baseline)} /></clipPath>
      </>}</defs>
      {[0, 1, 2, 3, 4].map((i) => {
        const value = max - i * (max - min) / 4;
        const color = baseline == null || i === 2 ? "#999" : value > baseline ? red : green;
        return <g key={i}>
          <line x1={left} x2={width-right} y1={y(value)} y2={y(value)} stroke={i === 2 && baseline != null ? "#888" : "#292929"} strokeDasharray={i === 2 ? "5 4" : undefined} />
          <text x={left-9} y={y(value)+4} textAnchor="end" fill={color} fontSize="11">{number(value)}</text>
          <text x={width-right+9} y={y(value)+4} fill={color} fontSize="11">{percent(percentChange(value,baseline))}</text>
        </g>;
      })}
      {fiveDays && days.slice(1).map((index, day) => <line key={index}
        x1={slotX((day + 1) * 242)} x2={slotX((day + 1) * 242)} y1={top} y2={620} stroke="#383838" strokeDasharray="3 4" />)}
      {timeTicks.map(({slot, label}, index) => <g key={slot} data-time-tick={label}>
        {!fiveDays && <line x1={slotX(slot)} x2={slotX(slot)} y1={top} y2={620} stroke="#232323" />}
        <line x1={slotX(slot)} x2={slotX(slot)} y1={620} y2={624} stroke="#555" />
        <text transform={`translate(${slotX(slot)} 637) scale(${textScaleX} ${textScaleY})`}
          textAnchor={fiveDays ? "middle" : index === 0 ? "start" : index === timeTicks.length - 1 ? "end" : "middle"}
          dominantBaseline="middle" fill="#aaa" fontSize="10">{label}</text>
      </g>)}
      {baseline != null ? <>
        <path data-price-direction="up" d={path(points.map((p)=>p.price),y)} clipPath={`url(#${id}-up)`} fill="none" stroke={red} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        <path data-price-direction="down" d={path(points.map((p)=>p.price),y)} clipPath={`url(#${id}-down)`} fill="none" stroke={green} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      </> : <path d={path(points.map((p)=>p.price),y)} fill="none" stroke="#bbb" />}
      <path d={path(points.map((p)=>p.average),y)} fill="none" stroke="#b89d61" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      {overlays.map((series)=><path key={series.name} d={path(series.values,y)} fill="none" stroke={series.color} strokeWidth="1" vectorEffect="non-scaling-stroke" />)}
      <text x={left} y={381} fill="#aaa" fontSize="11">成交量（手）</text>
      {points.map((p,i)=><rect key={p.time} x={x(i)} y={477-p.volume/volumeMax*80} width={barWidth} height={p.volume/volumeMax*80} fill={p.price>=(points[i-1]?.price??p.price)?red:green} />)}
      {volumeMA.map((series)=><path key={series.name} d={path(series.values,(v)=>477-v/volumeMax*80)} fill="none" stroke={series.color} strokeWidth="1" vectorEffect="non-scaling-stroke" />)}
      <line x1={left} x2={width-right} y1={487} y2={487} stroke="#333" />
      <text x={left} y={500} fill="#aaa" fontSize="11">{indicator}</text>
      {oscillators.map((series,i)=><text key={series.name} x={left+65+i*130} y={500} fill={series.color} fontSize="11">{series.name}: {number(series.values[selectedIndex] ?? undefined)}</text>)}
      <line x1={left} x2={width-right} y1={iy(0)} y2={iy(0)} stroke="#333" />
      {[indicatorMax, (indicatorMax+indicatorMin)/2, indicatorMin].map((value,index) => <text key={index}
        x={left-9} y={iy(value)+4} textAnchor="end" fill="#888" fontSize="10">{number(value)}</text>)}
      {technical?.histogram.map((v,i)=><rect key={i} x={x(i)} y={Math.min(iy(v),iy(0))} width={barWidth} height={Math.abs(iy(v)-iy(0))} fill={v>=0?red:green} />)}
      {oscillators.map((series)=><path key={series.name} d={path(series.values,iy)} fill="none" stroke={series.color} strokeWidth="1" vectorEffect="non-scaling-stroke" />)}
      {hover!=null && selected && <g pointerEvents="none">
        <line x1={x(selectedIndex)} x2={x(selectedIndex)} y1={top} y2={626} stroke="#888" strokeDasharray="4 4" />
        <circle cx={x(selectedIndex)} cy={y(selected.price)} r="3" fill="#ddd" />
        <g data-crosshair-time={`${time(selected.time, true)} ${time(selected.time)}`}
          transform={`translate(${hoverLabelX} ${650 - 22 * textScaleY}) scale(${textScaleX} ${textScaleY})`}>
          <rect width={100} height={22} rx={3} fill="#424242" />
          <text x={50} y={11} dominantBaseline="middle" textAnchor="middle" fill="#fff" fontSize="11">
            {time(selected.time, true)} {time(selected.time)}
          </text>
        </g>
      </g>}
    </svg>
    <span className="intraday-calculation">指标按分时采样价计算；KDJ、WR、CCI 高低范围取采样价。{fiveDays ? "五日涨幅统一以最新交易日昨收为基准。" : "涨幅以昨收为基准。"}{baseline == null && "昨收缺失，涨幅暂不可用。"}</span>
  </div>;
}
