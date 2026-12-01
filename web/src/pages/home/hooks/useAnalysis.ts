import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import {
  askQuestion,
  createConversation,
  deleteConversation,
  errorMessage,
  getRun,
  listConversations,
  listMessages,
  renameConversation,
  streamRunEvents,
  type Conversation,
  type Message,
  type RunView,
} from "@/api";

const ACTIVE_KEY = "st_agent_conversation";

const TERMINAL = new Set<RunView["status"]>([
  "succeeded",
  "failed",
  "interrupted",
]);

// 一次提问的 clientRequestId。同一次点击的重试复用它，服务端据此返回同一个运行，不重复执行。
function newRequestId(): string {
  return `q-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

function storedConversationId(): number | null {
  const raw = localStorage.getItem(ACTIVE_KEY);
  const id = raw ? Number(raw) : NaN;
  return Number.isInteger(id) && id > 0 ? id : null;
}

function readText(data: unknown): string {
  if (data && typeof data === "object" && "text" in data) {
    const text = (data as { text: unknown }).text;
    return typeof text === "string" ? text : "";
  }
  return "";
}

interface Props {
  symbol: string | null;
}

export function useAnalysis({ symbol }: Props) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [running, setRunning] = useState(false);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [lastRun, setLastRun] = useState<RunView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [ready, setReady] = useState(false);
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false);
  const retryRef = useRef<{
    text: string;
    id: string;
    conversationId: number | null;
  } | null>(null);

  const streamRef = useRef<{ stop: () => void } | null>(null);
  // 每次切换会话或开始新运行都会递增。过期的异步结果据此丢弃，避免写进别的会话。
  const generationRef = useRef(0);
  // submit() 新建会话时，由它自己加载消息并跟随运行；effect 对这个会话跳过一次加载，避免两条流同时开启。
  const skipLoadRef = useRef<number | null>(null);
  // 当前正在重命名的会话。保存只执行一次：Enter 之后的 blur 会因为它已清空而被忽略。
  const editingIdRef = useRef<number | null>(null);

  const stopStream = useCallback(() => {
    streamRef.current?.stop();
    streamRef.current = null;
  }, []);

  // 跟随一个运行：边收边显示草稿，结束后以服务端保存的消息为准。
  const follow = useCallback(
    async (runId: number, conversationId: number) => {
      stopStream();
      const generation = ++generationRef.current;
      const current = () => generationRef.current === generation;

      setRunning(true);
      setDraft("");
      setLastRun(null);
      setStatus("排队中");

      const stream = streamRunEvents(runId, (e) => {
        if (!current()) return;
        if (e.event === "token") {
          const text = readText(e.data);
          if (text) setDraft((prev) => prev + text);
        } else if (e.event === "status" || e.event === "node") {
          setStatus("分析中");
        }
      });
      streamRef.current = stream;
      try {
        await stream.done;
      } catch {
        // 流中断时仍然轮询运行状态，保证最终结果能显示。
      }
      if (!current()) return;

      let latest: RunView | null = null;
      for (let i = 0; i < 120 && current(); i++) {
        try {
          latest = await getRun(runId);
        } catch (err) {
          if (current()) setError(errorMessage(err));
          break;
        }
        if (TERMINAL.has(latest.status)) break;
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
      if (!current()) return;

      try {
        const result = await listMessages(conversationId);
        if (!current()) return;
        setMessages(result.items);
      } catch (err) {
        if (current()) setError(errorMessage(err));
      }
      if (!current()) return;
      setDraft("");
      setStatus(null);
      setLastRun(latest);
      setRunning(false);
      streamRef.current = null;
      // 运行结束会更新会话时间，重新排序。
      listConversations()
        .then((items) => {
          if (current()) setConversations(items);
        })
        .catch(() => undefined);
    },
    [stopStream],
  );

  const openConversation = useCallback(
    async (id: number) => {
      stopStream();
      const generation = ++generationRef.current;
      setMessages([]);
      setDraft("");
      setStatus(null);
      setLastRun(null);
      setRunning(false);
      setError(null);
      try {
        const result = await listMessages(id);
        if (generationRef.current !== generation) return;
        setMessages(result.items);
        // 刷新页面时运行可能还在进行：从头回放事件流，草稿会重新累积。
        if (result.activeRunId !== null) void follow(result.activeRunId, id);
      } catch (err) {
        if (generationRef.current === generation) setError(errorMessage(err));
      }
    },
    [follow, stopStream],
  );

  useEffect(() => {
    let cancelled = false;
    listConversations()
      .then((items) => {
        if (cancelled) return;
        setConversations(items);
        const stored = storedConversationId();
        const pick = items.find((c) => c.id === stored) ?? items[0];
        if (pick) setActiveId(pick.id);
        setReady(true);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(errorMessage(err));
        setReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!ready) return;
    if (activeId === null) {
      localStorage.removeItem(ACTIVE_KEY);
      return;
    }
    localStorage.setItem(ACTIVE_KEY, String(activeId));
    if (skipLoadRef.current === activeId) {
      skipLoadRef.current = null;
      return;
    }
    void openConversation(activeId);
  }, [activeId, ready, openConversation]);

  // 离开页面时停止事件流，并让过期的异步结果失效。
  useEffect(
    () => () => {
      generationRef.current++;
      streamRef.current?.stop();
    },
    [],
  );

  function startNew() {
    if (running || sendingRef.current) return;
    stopStream();
    generationRef.current++;
    setActiveId(null);
    setMessages([]);
    setLastRun(null);
    setError(null);
    retryRef.current = null;
    setQuestion("");
  }

  function select(id: number) {
    if (id === activeId || sendingRef.current) return;
    retryRef.current = null;
    editingIdRef.current = null;
    setEditingId(null);
    setActiveId(id);
  }

  async function submit() {
    const text = question.trim();
    if (!text || running || sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    setError(null);
    try {
      let conversationId = activeId;
      if (conversationId === null) {
        const created = await createConversation(text.slice(0, 30));
        setConversations((prev) => [created, ...prev]);
        generationRef.current++;
        conversationId = created.id;
        skipLoadRef.current = created.id;
        localStorage.setItem(ACTIVE_KEY, String(created.id));
        setActiveId(created.id);
      }
      if (
        !retryRef.current ||
        retryRef.current.text !== text ||
        retryRef.current.conversationId !== conversationId
      )
        retryRef.current = { text, id: newRequestId(), conversationId };
      const accepted = await askQuestion(
        conversationId,
        retryRef.current.id,
        text,
        symbol ? [symbol] : [],
      );
      retryRef.current = null;
      setQuestion("");
      const result = await listMessages(conversationId);
      setMessages(result.items);
      void follow(accepted.runId, conversationId);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    // 输入法组字期间的 Enter 用于确认候选词，不发送。Shift+Enter 换行。
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    void submit();
  }

  async function saveTitle(id: number) {
    if (editingIdRef.current !== id) return;
    editingIdRef.current = null;
    const title = editTitle.trim();
    setEditingId(null);
    if (!title) return;
    try {
      const updated = await renameConversation(id, title);
      setConversations((prev) => prev.map((c) => (c.id === id ? updated : c)));
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function remove(c: Conversation) {
    try {
      await deleteConversation(c.id);
    } catch (err) {
      setError(errorMessage(err));
      return;
    }
    const rest = conversations.filter((x) => x.id !== c.id);
    setConversations(rest);
    if (c.id === activeId) {
      stopStream();
      generationRef.current++;
      setMessages([]);
      setActiveId(rest[0]?.id ?? null);
    }
  }

  return {
    conversations,
    activeId,
    messages,
    question,
    setQuestion,
    running,
    sending,
    draft,
    status,
    lastRun,
    error,
    ready,
    startNew,
    select,
    submit,
    onKeyDown,
    remove,
    editingId,
    editTitle,
    setEditTitle,
    saveTitle,
    cancelRename: () => {
      editingIdRef.current = null;
      setEditingId(null);
    },
    beginRename: (c: Conversation) => {
      editingIdRef.current = c.id;
      setEditingId(c.id);
      setEditTitle(c.title);
    },
  };
}
