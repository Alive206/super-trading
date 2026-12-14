import { Clock3 } from "lucide-react";
import type { RunView } from "@/api";

export function MessageMetadata({run}:{run:RunView|null}){
  if(!run)return null;
  const elapsed=run.finishedAt&&run.createdAt?
    Math.max(0,(Date.parse(run.finishedAt)-Date.parse(run.createdAt))/1000):null;
  const stamp=run.finishedAt||run.createdAt;
  const valid=stamp&&Number.isFinite(Date.parse(stamp));
  return <div className="message-metadata" aria-label="消息信息">
    {valid&&<time dateTime={stamp!}>{new Date(stamp!).toLocaleTimeString("zh-CN",{
      timeZone:"Asia/Shanghai",hour:"2-digit",minute:"2-digit"})}</time>}
    {run.model&&<span>{run.model}</span>}
    {elapsed!=null&&Number.isFinite(elapsed)&&<span className="inline-flex items-center gap-1"><Clock3 size={11}/>{elapsed.toFixed(1)}秒</span>}
    <span>{{queued:"排队中",running:"生成中",succeeded:"已完成",failed:"失败",interrupted:"已中断"}[run.status]}</span>
    {run.confidence && <span>证据覆盖：{{high:"高",medium:"中",low:"低"}[run.confidence]}</span>}
  </div>;
}
