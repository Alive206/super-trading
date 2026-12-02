import { registerIndicator } from "klinecharts";
import type { Chart } from "klinecharts";
import type { AnalysisChart } from "../analysis-types";

const name = "ST_AGENT_SERIES";
const colors = ["#d7a64a", "#719bc9", "#71a886", "#d46861"];
let registered = false;
export function applyResearchSeries(chart: Chart, artifact: AnalysisChart) {
  if (!registered) {
    registerIndicator<Record<string, number>, number[], Record<string, number>[]>({
      name, shortName: "", figures: [], calc: (_data, indicator) => indicator.extendData ?? [],
    });
    registered = true;
  }
  chart.getIndicators().filter((item) => item.name === name).forEach((item) => chart.removeIndicator({id:item.id}));
  const replaced = new Set(artifact.indicators.map(indicator=>`ST_${indicator === "VOL" ? "VOLUME" : indicator}`));
  chart.getIndicators().filter(item=>replaced.has(item.name)).forEach(item=>chart.removeIndicator({id:item.id}));
  const groups = new Map<string, typeof artifact.series>();
  artifact.series.forEach((line) => {
    const group = line.pane === "price" ? "price" : line.group;
    groups.set(group, [...(groups.get(group) ?? []), line]);
  });
  const indices = new Map(artifact.bars.map((bar, i) => [Date.parse(`${bar.date}T00:00:00+08:00`), i]));
  groups.forEach((lines, group) => {
    const paneId = group === "price" ? "candle_pane" : group === "VOL" ? "volume_pane" : `research_${group}`;
    const id = chart.createIndicator({
      name, shortName: group === "price" ? "" : group, paneId, precision: 4,
      series: group === "price" ? "price" : "normal",
      figures: lines.map((line, i) => ({key:`v${i}`, title:`${line.name}: `, type:line.kind,
        baseValue:0, styles:()=>({color:colors[i%colors.length],size:1,style:"fill"})})),
      extendData: chart.getDataList().map((bar) => {
        const i = indices.get(bar.timestamp);
        return i === undefined ? {} : Object.fromEntries(lines.flatMap((line, j) =>
          line.values[i] == null ? [] : [[`v${j}`,line.values[i]]]));
      }),
      ...(group === "price" ? {createTooltipDataSource:()=>({name:"",calcParamsText:"",features:[],legends:[]})} : {}),
    }, true);
    if (!id) throw new Error("指标渲染失败");
    if (group !== "price") chart.setPaneOptions({id:paneId,height:90,minHeight:50,dragEnabled:true});
  });
}
