import { useEffect, useState, type RefObject } from "react";
import { loadSession } from "@/api";
import {
  defaultLayout,
  fitPanels,
  panelBounds,
  panelWidth,
  readLayout,
} from "../lib/workspace-layout";

export function useWorkspaceLayout(
  container: RefObject<HTMLDivElement | null>,
) {
  const [storageKey] = useState(
    () =>
      `st:workspace:v1:user:${loadSession()?.username ?? "unknown"}`,
  );
  const [layout, setLayout] = useState(() => {
    try {
      return readLayout(localStorage.getItem(storageKey));
    } catch {
      return { ...defaultLayout };
    }
  });
  const [available, setAvailable] = useState(() =>
    Math.max(480, window.innerWidth - 52),
  );
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver((entries) =>
      setAvailable(entries[0].contentRect.width),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [container]);
  useEffect(() => {
    try {
      localStorage.setItem(
        storageKey,
        JSON.stringify({ version: 1, ...layout }),
      );
    } catch {
      /* Resizing still works when browser storage is unavailable. */
    }
  }, [layout, storageKey]);
  const fitted = fitPanels(layout, available);
  function resize(panel: "stocks" | "chat", width: number) {
    setLayout((old) => {
      const current = fitPanels(old, available);
      return {
        ...old,
        stocksWidth: current.stocks || old.stocksWidth,
        chatWidth: current.chat || old.chatWidth,
        [panel === "stocks" ? "stocksWidth" : "chatWidth"]: panelWidth(
          panel,
          Math.min(
            width,
            panel === "stocks" ? current.stocksMax : current.chatMax,
          ),
        ),
      };
    });
  }
  function toggle(panel: "stocks" | "chat", hidden: boolean) {
    setLayout((old) => ({
      ...old,
      [panel === "stocks" ? "stocksHidden" : "chatHidden"]: hidden,
    }));
    if (hidden)
      requestAnimationFrame(() => {
        document
          .querySelector<HTMLButtonElement>(
            panel === "stocks"
              ? '[aria-label="显示股票列表"]'
              : '[aria-label="展开AI会话"]',
          )
          ?.focus();
      });
  }
  return {
    layout,
    fitted,
    resize,
    toggle,
    reset: (panel: "stocks" | "chat") =>
      resize(panel, panelBounds[panel].default),
  };
}
