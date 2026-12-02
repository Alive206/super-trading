import type { AnalysisChart } from "../../../components/chart/analysis-types";
import type { RunEvent, ToolTrace } from "../../../api";

// Durable run events are the source; live and replay use the same projection.
// Sequence guards prevent duplicate deltas and stale tool states after reconnect.
export interface RunProjection {
  cursor: number;
  draft: string;
  round: number;
  trace: ToolTrace[];
  charts: AnalysisChart[];
}
export const emptyRunProjection = (): RunProjection => ({cursor:0,draft:"",round:0,trace:[],charts:[]});
export function projectRunEvent(state:RunProjection,event:RunEvent):RunProjection {
  if(event.id<=state.cursor)return state;
  const next={...state,cursor:event.id};
  if(event.event==="draft_reset")return {...next,draft:"",round:(event.data as {round:number}).round};
  if(event.event==="token")return {...next,draft:state.draft+((event.data as {text?:string}).text??"")};
  if(event.event==="chart") {
    const artifact=event.data as AnalysisChart;
    return {...next,charts:[...state.charts.filter(c=>c.id!==artifact.id),artifact]};
  }
  if(event.event==="trace") {
    const update=event.data as ToolTrace;
    const previous=state.trace.find(s=>s.id===update.id);
    const step={...previous,...update,seq:event.id,
      anchorSeq:previous?.anchorSeq??event.id,
      startedAt:previous?.startedAt??update.time,
      finishedAt:update.status!=="running"?update.time:undefined};
    return {...next,trace:previous?state.trace.map(s=>s.id===step.id?step:s):[...state.trace,step]};
  }
  return next;
}
