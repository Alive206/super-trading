import { ChevronRight, Loader2, Search, TriangleAlert, Wrench } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ToolTrace } from "@/api";
import { foldProcessSteps, groupLabel, processBlocks, toolResultLines, toolTarget } from "../lib/process-presentation";

/** Compact tool groups separated by public progress text. */
export function ToolChain({steps,settled=false}:{steps:ToolTrace[];settled?:boolean}){
  const blocks=processBlocks(steps);
  if(!blocks.length){
    const active=foldProcessSteps(steps).reverse().find(step=>step.status==="running");
    return !settled&&active?<div className="process-wait"><Loader2 size={13} className="animate-spin"/>{active.title}</div>:null;
  }
  return <div className="execution-transcript" aria-label="分析执行过程">
    {blocks.map(block=>block.kind==="commentary"?
      <div className="process-commentary" key={block.id}>
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{block.text}</ReactMarkdown>
      </div>:
      <details className="process-group" key={block.id}>
        <summary>
          {block.calls.some(call=>call.status==="running")?<Loader2 size={14} className="animate-spin"/>:
            block.calls.some(call=>call.status==="failed")?<TriangleAlert size={14}/>:<Search size={14}/>}
          <span>{groupLabel(block.calls)}</span><ChevronRight className="process-chevron" size={13}/>
        </summary>
        <div className="process-group-body" role="list" aria-label="工具调用详情">
          {block.calls.map(call=><ToolRow key={call.id} step={call}
            childrenSteps={block.children.filter(child=>child.parentId===call.id)}/>)}
        </div>
      </details>)}
  </div>;
}

function ToolRow({step,childrenSteps}:{step:ToolTrace;childrenSteps:ToolTrace[]}){
  const target=toolTarget(step);
  const lines=toolResultLines(step.result);
  return <details className={`process-call ${step.status}`} data-step-id={step.id} data-node={step.node} data-tool={step.tool} role="listitem">
    <summary><Wrench size={13}/><span>{step.title}{target&&<> · <span className="process-target">{target}</span></>}</span>
      <span className="process-status">{{running:"执行中",completed:"已完成",failed:"未完成"}[step.status]}</span>
      <ChevronRight className="process-chevron" size={12}/></summary>
    <div className="process-call-body">
      {step.message&&<p>{step.message}</p>}
      {lines.length>0&&<ul aria-label="工具结果">{lines.map((line,i)=><li key={i}>{line}</li>)}</ul>}
      {step.arguments!=null&&<details><summary>调用参数</summary><pre>{JSON.stringify(step.arguments,null,2)}</pre></details>}
      {step.result!=null&&<details><summary>完整结果</summary><pre>{JSON.stringify(step.result,null,2)}</pre></details>}
      {childrenSteps.length>0&&<details><summary>查看子步骤</summary>{childrenSteps.map(child=><div
        className="process-substep" key={child.id} data-node={child.node}>{child.title} · {
          {running:"执行中",completed:"已完成",failed:"未完成"}[child.status]}<p>{child.message}</p></div>)}</details>}
    </div>
  </details>;
}
