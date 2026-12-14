import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import {
  History,
  MoreVertical,
  Trash2,
  Pencil,
  MessageSquarePlus,
  Loader2,
  Search,
  MessageSquare,
  PanelRightClose,
} from "lucide-react";
import { useAnalysis } from "../hooks/useAnalysis";
import { AppDialog } from "@/components/common/AppDialog";
import { AppMenu } from "@/components/common/AppMenu";
import { IconButton } from "@/components/common/IconButton";
import { Button } from "@/components/ui/button";
import { getModelConfig, type Conversation, type ModelCatalogEntry, type StockItem } from "@/api";
import { MessageEditor } from "./MessageEditor";
import { AnalysisMessage } from "./AnalysisMessage";
import { AnalysisChart } from "@/components/chart/AnalysisChart";
import { ToolChain } from "./ToolChain";
import { cn } from "@/lib/utils";

export interface ChatPanelHandle {
  analyze: (stock: StockItem) => void;
}

export const ChatPanel = forwardRef<ChatPanelHandle, {
  stock: StockItem | null;
  onHide: () => void;
}>(function ChatPanel({
  stock,
  onHide,
}, ref) {
  const chat = useAnalysis({ symbol: stock?.symbol ?? null });
  const threadRef = useRef<HTMLDivElement>(null);
  const hadMessages = useRef(false);
  useEffect(() => {
    const el = threadRef.current;
    if (el && (hadMessages.current || chat.trace.length)) el.scrollTop = el.scrollHeight;
    if (chat.messages.length) hadMessages.current = true;
  }, [chat.messages, chat.draft, chat.trace, chat.charts]);
  const [history, setHistory] = useState(false);
  const [historyQuery, setHistoryQuery] = useState("");
  const [deleting, setDeleting] = useState<Conversation | null>(null);
  const [editorKey, setEditorKey] = useState(0);
  const [editorReference, setEditorReference] = useState<StockItem | null>(null);
  const [modelChoices, setModelChoices] = useState<ModelCatalogEntry[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  useEffect(() => {
    let cancelled = false;
    getModelConfig().then((config) => {
      if (cancelled) return;
      const choices = config.models.length ? config.models : [...new Set(
        [config.modelMain, config.modelFast].filter((model): model is string => !!model),
      )].map((model) => ({ name: model, model }));
      setModelChoices(choices);
      setSelectedModel((currentModel) => currentModel || choices[0]?.model || "");
    }).catch(() => undefined);
    return () => { cancelled = true; };
  }, []);
  const startChat = chat.startNew;
  const startNewConversation = useCallback((force = false) => {
    if (!startChat(force)) return false;
    setEditorReference(null);
    setEditorKey((key) => key + 1);
    return true;
  }, [startChat]);
  const analyze = useCallback((selected: StockItem) => {
    if (!startNewConversation(true)) return;
    setEditorReference(selected);
  }, [startNewConversation]);
  useImperativeHandle(ref, () => ({ analyze }), [analyze]);
  const current = chat.conversations.find((c) => c.id === chat.activeId);
  return (
    <aside
      className="chat-panel flex min-h-0 shrink-0 flex-col border-l border-border"
      aria-label="分析对话"
    >
      <header className="chat-header flex shrink-0 items-center gap-2">
        <IconButton label="历史记录" onClick={() => setHistory(true)}>
          <History />
        </IconButton>
        <span className="min-w-0 flex-1 truncate">
          会话：{current?.title ?? "新会话"}
        </span>
        <IconButton
          label="新建会话"
          onClick={() => startNewConversation()}
          disabled={chat.running || chat.sending}
        >
          <MessageSquarePlus />
        </IconButton>
        <AppMenu
          label="会话操作"
          trigger={
            <IconButton label="会话操作">
              <MoreVertical />
            </IconButton>
          }
          items={[
            {
              label: "重命名会话",
              onSelect: () => {
                if (current) chat.beginRename(current);
              },
              disabled: !current || chat.sending,
            },
            {
              label: "删除会话",
              onSelect: () => {
                if (current) setDeleting(current);
              },
              disabled: !current || chat.running || chat.sending,
              danger: true,
            },
          ]}
        />
        <IconButton
          label="隐藏AI会话"
          aria-controls="ai-chat-panel"
          aria-expanded={true}
          onClick={onHide}
        >
          <PanelRightClose />
        </IconButton>
      </header>
      <div
        className="chat-thread min-h-0 flex-1 overflow-y-auto"
        ref={threadRef}
        aria-live="polite"
      >
        {chat.messages.map((message) => (
          <div
            key={message.id}
            className={cn(
              "chat-message",
              message.role === "user" ? "user-message" : "model-message",
            )}
          >
            {message.role === "user" ? (
              message.content
            ) : (
              <AnalysisMessage content={message.content} runId={message.runId} />
            )}
          </div>
        ))}
        {chat.running && (
          <div className="model-message chat-message">
            <ToolChain steps={chat.trace}/>
            {chat.chartRunId && chat.charts.map((artifact) => <AnalysisChart key={artifact.id}
              artifact={artifact} runId={chat.chartRunId!} />)}
            {chat.draft ? (
              <AnalysisMessage content={chat.draft} runId={null} pending />
            ) : (
              <span className="flex items-center gap-2 text-muted-foreground">
                <Loader2 className="animate-spin" size={14} />
                {chat.status ?? "分析中"}…
              </span>
            )}
          </div>
        )}
        {!chat.messages.length && !chat.running && (
          <div className="chat-empty">
            {!chat.ready ? "加载会话…" : "输入问题开始分析"}
          </div>
        )}
        {chat.lastRun?.error && (
          <p className="error" role="alert">
            {chat.lastRun.error}
          </p>
        )}
      </div>
      {chat.error && (
        <p className="chat-error error" role="alert">
          {chat.error}
        </p>
      )}
      <MessageEditor key={editorKey} stock={stock} disabled={chat.running || chat.sending}
        reference={editorReference}
        model={selectedModel}
        modelOptions={modelChoices.map((choice) => ({ value: choice.model, label: choice.name }))}
        onModelChange={setSelectedModel}
        onReferenceApplied={() => setEditorReference(null)}
        onSend={(text, symbols, model) => chat.submit(text, symbols, model)} />
      <AppDialog
        open={history}
        onOpenChange={setHistory}
        title="历史记录"
        icon={<History />}
      >
        <div className="dialog-toolbar">
          <label className="search-field flex items-center gap-2">
            <Search size={14} />
            <input
              aria-label="搜索历史会话"
              placeholder="搜索会话"
              value={historyQuery}
              onChange={(e) => setHistoryQuery(e.target.value)}
            />
          </label>
          <Button
            size="sm"
            variant="outline"
            disabled={chat.running || chat.sending}
            onClick={() => {
              startNewConversation();
              setHistory(false);
            }}
          >
            <MessageSquarePlus size={16} />
            新建会话
          </Button>
        </div>
        <div className="dialog-list">
          {chat.conversations
            .filter((conversation) =>
              conversation.title
                .toLowerCase()
                .includes(historyQuery.trim().toLowerCase()),
            )
            .map((conversation) => (
              <div
                key={conversation.id}
                className={cn(
                  "dialog-list-row",
                  conversation.id === chat.activeId && "active",
                )}
              >
                <button
                  className="dialog-list-pick"
                  onClick={() => {
                    chat.select(conversation.id);
                    setHistory(false);
                  }}
                >
                  <MessageSquare className="dialog-list-leading" />
                  <span className="dialog-list-text">
                    <span className="dialog-list-title">
                      {conversation.title}
                    </span>
                    <span className="dialog-list-meta">
                      {conversation.id === chat.activeId
                        ? "当前会话"
                        : "历史会话"}
                    </span>
                  </span>
                </button>
                <IconButton
                  label={`重命名 ${conversation.title}`}
                  onClick={() => {
                    setHistory(false);
                    chat.beginRename(conversation);
                  }}
                >
                  <Pencil size={14} />
                </IconButton>
                <IconButton
                  label={`删除 ${conversation.title}`}
                  disabled={chat.running || chat.sending}
                  onClick={() => {
                    setHistory(false);
                    setDeleting(conversation);
                  }}
                >
                  <Trash2 size={14} />
                </IconButton>
              </div>
            ))}
          {!chat.conversations.some((conversation) =>
            conversation.title
              .toLowerCase()
              .includes(historyQuery.trim().toLowerCase()),
          ) && (
            <div className="dialog-empty">
              <History />
              <span>
                {historyQuery.trim() ? "未找到匹配会话" : "暂无历史记录"}
              </span>
            </div>
          )}
        </div>
      </AppDialog>
      <AppDialog
        open={chat.editingId !== null}
        onOpenChange={(open) => {
          if (!open) chat.cancelRename();
        }}
        title="重命名会话"
        icon={<Pencil />}
        footer={
          <>
            <Button size="sm" variant="outline" onClick={chat.cancelRename}>
              取消
            </Button>
            <Button
              size="sm"
              type="submit"
              form="rename-conversation"
              disabled={!chat.editTitle.trim()}
            >
              保存
            </Button>
          </>
        }
      >
        <form
          id="rename-conversation"
          onSubmit={(e) => {
            e.preventDefault();
            if (chat.editingId !== null) void chat.saveTitle(chat.editingId);
          }}
        >
          <label className="field-label">
            会话名称
            <input
              aria-label="会话名称"
              value={chat.editTitle}
              onChange={(e) => chat.setEditTitle(e.target.value)}
              maxLength={100}
              autoFocus
              placeholder="输入会话名称"
            />
          </label>
        </form>
      </AppDialog>
      <AppDialog
        open={!!deleting}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title="删除会话"
        icon={<Trash2 />}
        description={`删除“${deleting?.title ?? ""}”及全部消息？`}
        footer={
          <>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setDeleting(null)}
            >
              取消
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={async () => {
                if (deleting) {
                  await chat.remove(deleting);
                  setDeleting(null);
                }
              }}
            >
              删除
            </Button>
          </>
        }
      >
        <p className="m-0 text-xs text-muted-foreground">删除后无法恢复。</p>
      </AppDialog>
    </aside>
  );
});
