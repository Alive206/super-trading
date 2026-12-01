import { useEffect, useRef, useState } from "react";
import {
  History,
  MoreVertical,
  Plus,
  Send,
  X,
  Trash2,
  Pencil,
  MessageSquarePlus,
  Loader2,
  Search,
  MessageSquare,
  PanelRightClose,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useAnalysis } from "../hooks/useAnalysis";
import { AppDialog } from "@/components/common/AppDialog";
import { AppMenu } from "@/components/common/AppMenu";
import { IconButton } from "@/components/common/IconButton";
import { Button } from "@/components/ui/button";
import type { Conversation } from "@/api";
import { cn } from "@/lib/utils";

export function ChatPanel({
  symbol,
  onHide,
}: {
  symbol: string | null;
  onHide: () => void;
}) {
  const chat = useAnalysis({ symbol });
  const threadRef = useRef<HTMLDivElement>(null);
  const hadMessages = useRef(false);
  useEffect(() => {
    const el = threadRef.current;
    if (el && hadMessages.current) el.scrollTop = el.scrollHeight;
    if (chat.messages.length) hadMessages.current = true;
  }, [chat.messages, chat.draft]);
  const [history, setHistory] = useState(false);
  const [historyQuery, setHistoryQuery] = useState("");
  const [deleting, setDeleting] = useState<Conversation | null>(null);
  const [attachment, setAttachment] = useState(false);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const current = chat.conversations.find((c) => c.id === chat.activeId);
  function startNewConversation() {
    if (chat.running || chat.sending) return;
    chat.startNew();
    setAttachment(false);
    textarea.current?.focus();
  }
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
          onClick={startNewConversation}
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
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {message.content}
              </ReactMarkdown>
            )}
          </div>
        ))}
        {chat.running && (
          <div className="model-message chat-message">
            {chat.draft ? (
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {chat.draft}
              </ReactMarkdown>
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
        {chat.lastRun?.confidence && (
          <small className="text-muted-foreground">
            置信度：
            {{ high: "高", medium: "中", low: "低" }[chat.lastRun.confidence]}
          </small>
        )}
        {chat.lastRun?.result?.notes.map((note) => (
          <p className="text-muted-foreground" key={note}>
            {note}
          </p>
        ))}
      </div>
      {chat.error && (
        <p className="chat-error error" role="alert">
          {chat.error}
        </p>
      )}
      <form
        className="chat-composer shrink-0"
        onSubmit={(event) => {
          event.preventDefault();
          void chat.submit();
        }}
      >
        {attachment && symbol && (
          <div className="context-chip flex items-center gap-1">
            <span>当前标的：{symbol}</span>
            <IconButton
              label="移除标的提示"
              onClick={() => setAttachment(false)}
            >
              <X size={12} />
            </IconButton>
          </div>
        )}
        <textarea
          ref={textarea}
          aria-label="输入消息"
          placeholder="输入消息…"
          value={chat.question}
          onChange={(event) => chat.setQuestion(event.target.value)}
          onKeyDown={chat.onKeyDown}
          maxLength={2000}
          disabled={chat.sending}
        />
        <div className="composer-actions flex items-center gap-1">
          <AppMenu
            label="添加上下文"
            align="start"
            trigger={
              <IconButton label="添加上下文">
                <Plus />
              </IconButton>
            }
            items={[
              {
                label: "引用当前股票",
                onSelect: () => {
                  setAttachment(true);
                  chat.setQuestion(
                    (q) => q + (q ? "\n" : "") + `请分析 ${symbol ?? ""} `,
                  );
                  textarea.current?.focus();
                },
                disabled: !symbol,
              },
            ]}
          />
          <span className="ml-auto" />
          <IconButton
            label="发送消息"
            type="submit"
            disabled={chat.running || chat.sending || !chat.question.trim()}
          >
            {chat.sending || chat.running ? (
              <Loader2 className="animate-spin" />
            ) : (
              <Send />
            )}
          </IconButton>
        </div>
      </form>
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
}
