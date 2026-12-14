import { useEffect, useState } from "react";
import { AnalysisChart } from "@/components/chart/AnalysisChart";
import type { AnalysisChart as ChartArtifact } from "@/components/chart/analysis-types";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { BookOpen, ExternalLink, Loader2 } from "lucide-react";
import { getRun, errorMessage } from "@/api";
import type { Evidence } from "@/api";
import type { ToolTrace } from "@/api";
import { ToolChain } from "./ToolChain";
import { MessageMetadata } from "./MessageMetadata";
import type { RunView } from "@/api";
import { AppDialog } from "@/components/common/AppDialog";
import { Button } from "@/components/ui/button";
import { analysisText, remarkAnalysis, safeSourceURL, unwrapAnalysisMarkdown } from "../lib/analysis-markdown";

export function AnalysisMessage({ content, runId, pending = false }: {
  content: string; runId: number | null; pending?: boolean;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<Evidence[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [charts, setCharts] = useState<ChartArtifact[]>([]);
  const [trace,setTrace]=useState<ToolTrace[]>([]);
  const [run,setRun]=useState<RunView|null>(null);
  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    getRun(runId).then((run) => {
      if (!cancelled) { setRun(run); setCharts(run.charts ?? []); setEvidence(run.result?.evidence ?? []); setTrace(run.trace??[]); }
    }).catch(() => undefined);
    return () => { cancelled = true; };
  }, [runId]);
  async function open(id: string) {
    setSelected(id);
    if (!runId || evidence || loading) return;
    setLoading(true); setError("");
    try { setEvidence((await getRun(runId)).result?.evidence ?? []); }
    catch (err) { setError(errorMessage(err)); }
    finally { setLoading(false); }
  }
  const item = evidence?.find((entry) => entry.id === selected);
  const url = safeSourceURL(item?.url);
  return <>
    <ToolChain steps={trace} settled/>
    {runId && charts.map((artifact) => <AnalysisChart key={artifact.id} artifact={artifact} runId={runId} />)}
    {!!run?.result?.notes?.length && <details className="mb-4 text-xs text-muted-foreground">
      <summary className="cursor-pointer">数据缺口（{run.result.notes.length}）</summary>
      {run.result.notes.map(note => <p className="mt-2 mb-0" key={note}>{note}</p>)}
    </details>}
    <ReactMarkdown remarkPlugins={[remarkGfm, remarkAnalysis]} components={{
      a: ({ href, children }) => {
        const citation = /^#evidence-(E[1-9]\d*)$/.exec(href ?? "");
        if (citation) return <span className="evidence-reference"><button type="button"
          aria-label={`查看来源 ${citation[1].slice(1)}`} onClick={() => void open(citation[1])}>{children}</button></span>;
        const safe = safeSourceURL(href);
        return safe ? <a href={safe} target="_blank" rel="noopener noreferrer">{children}</a> : <span>{children}</span>;
      },
    }}>{unwrapAnalysisMarkdown(content)}</ReactMarkdown>
    <MessageMetadata run={run}/>
    <AppDialog open={selected !== null} onOpenChange={(value) => { if (!value) setSelected(null); }}
      title={`来源 ${selected?.slice(1) ?? ""}`} icon={<BookOpen />}>
      {loading ? <p className="flex items-center gap-2"><Loader2 size={14} className="animate-spin" />加载来源…</p>
        : error ? <p role="alert">{error} <Button variant="ghost" size="sm" onClick={() => selected && void open(selected)}>重试</Button></p>
        : item ? <div className="evidence-detail">
          <p className="evidence-source">{item.source}</p>
          {item.published && <time>{item.published}</time>}
          <p>{analysisText(item.text)}</p>
          {url && <a className="inline-flex items-center gap-1 underline" href={url} target="_blank" rel="noopener noreferrer">打开原文<ExternalLink size={12} /></a>}
        </div> : <p className="text-muted-foreground">{pending ? "分析尚未完成，来源将在结果保存后提供。" : "该编号的来源记录不可用，无法核实此处引用。"}</p>}
    </AppDialog>
  </>;
}
