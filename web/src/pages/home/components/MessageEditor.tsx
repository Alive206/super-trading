import { useEffect, useMemo, useRef, useState } from "react";
import type { BaseEditor, Descendant } from "slate";
import { createEditor, Editor, Transforms } from "slate";
import { Slate, Editable, ReactEditor, useSlateStatic } from "slate-react";
import type { RenderElementProps } from "slate-react";
import { withReact } from "slate-react";
import { withHistory } from "slate-history";
import type { HistoryEditor } from "slate-history";
import { Hash, X, Send } from "lucide-react";
import { IconButton } from "@/components/common/IconButton";
import type { StockItem } from "@/api";
import { AppSelect } from "@/components/common/AppSelect";
import type { SelectOption } from "@/components/common/AppSelect";
import { parseStockReference, serializeMessage, STOCK_MIME } from "../lib/stock-reference";

type Paragraph = { type: "paragraph"; children: (MessageText | StockElement)[] };
type MessageText = { text: string };
type StockElement = { type: "stock"; symbol: string; name: string; children: MessageText[] };
declare module "slate" {
  interface CustomTypes {
    Editor: BaseEditor & ReactEditor & HistoryEditor;
    Element: Paragraph | StockElement;
    Text: MessageText;
  }
}
const empty = (): Descendant[] => [{ type: "paragraph", children: [{ text: "" }] }];

function StockToken({ attributes, children, element }: RenderElementProps) {
  const editor = useSlateStatic();
  if (element.type !== "stock") return <p {...attributes}>{children}</p>;
  return (
    <span {...attributes} className="stock-token-wrap">
      {children}
      <span contentEditable={false} className="stock-token" title={element.symbol}>
        <Hash size={12} />{element.name}
        <button type="button" aria-label={`移除引用 ${element.name}`}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => Transforms.removeNodes(editor, { at: ReactEditor.findPath(editor, element) })}>
          <X size={12} />
        </button>
      </span>
    </span>
  );
}

export function MessageEditor({ stock, disabled, onSend, reference, onReferenceApplied, model, modelOptions, onModelChange }: {
  stock: StockItem | null;
  disabled: boolean;
  onSend: (text: string, symbols: string[], model: string) => Promise<boolean>;
  reference: StockItem | null;
  onReferenceApplied: () => void;
  model: string;
  modelOptions: SelectOption<string>[];
  onModelChange: (model: string) => void;
}) {
  const editor = useMemo(() => {
    const instance = withHistory(withReact(createEditor()));
    const { isInline, isVoid } = instance;
    instance.isInline = (node) => node.type === "stock" || isInline(node);
    instance.isVoid = (node) => node.type === "stock" || isVoid(node);
    instance.insertData = (data) => {
      const stock = parseStockReference(data.getData(STOCK_MIME));
      if (stock) insertStock(instance, stock);
      else instance.insertText(data.getData("text/plain"));
    };
    return instance;
  }, []);
  const [value, setValue] = useState<Descendant[]>(empty);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const sending = useRef(false);
  useEffect(() => {
    if (!reference || disabled) return;
    Transforms.select(editor, Editor.end(editor, []));
    insertStock(editor, reference);
    ReactEditor.focus(editor);
    onReferenceApplied();
  }, [reference, disabled, editor, onReferenceApplied]);
  const message = serializeMessage(value);
  async function send() {
    if (disabled || sending.current || !message.text) return;
    if (message.text.length > 2000 || message.symbols.length > 5) {
      setError("消息最多 2000 字，最多引用 5 只股票"); return;
    }
    sending.current = true;
    try {
      if (await onSend(message.text, message.symbols, model)) {
        Editor.withoutNormalizing(editor, () => {
          for (let i = editor.children.length - 1; i >= 0; i--) Transforms.removeNodes(editor, { at: [i] });
          Transforms.insertNodes(editor, empty(), { at: [0] });
        });
        Transforms.select(editor, Editor.end(editor, []));
        editor.history = { undos: [], redos: [] };
        setError("");
      }
    } finally { sending.current = false; }
  }
  return (
    <form className={`chat-composer shrink-0${dragging ? " composer-drop-active" : ""}`}
      onSubmit={(event) => { event.preventDefault(); void send(); }}>
      <Slate editor={editor} initialValue={empty()} onChange={setValue}>
        <Editable className="message-editor" aria-label="输入消息" placeholder="输入消息…"
          style={{ overflowWrap: "anywhere", minHeight: "var(--message-editor-min-height)" }}
          renderPlaceholder={({ attributes, children }) => <span {...attributes}
            style={{ ...attributes.style, left: 4, right: 4, top: 4, width: "auto", maxWidth: "none" }}>{children}</span>}
          readOnly={disabled} renderElement={(props) => <StockToken {...props} />}
          onDragOver={(event) => {
            if (!disabled && event.dataTransfer.types.includes(STOCK_MIME)) {
              event.preventDefault(); event.dataTransfer.dropEffect = "copy"; setDragging(true);
            }
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            setDragging(false);
            const reference = parseStockReference(event.dataTransfer.getData(STOCK_MIME));
            if (!reference) return;
            event.preventDefault();
            if (disabled) return;
            const range = ReactEditor.findEventRange(editor, event);
            Transforms.select(editor, range);
            insertStock(editor, reference);
            ReactEditor.focus(editor);
            return true;
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault(); void send();
            }
          }} />
      </Slate>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="composer-actions flex items-center gap-1">
        <IconButton label="引用当前股票" disabled={!stock || disabled}
          onClick={() => {
            if (!stock) return;
            ReactEditor.focus(editor);
            if (!editor.selection) Transforms.select(editor, Editor.end(editor, []));
            insertStock(editor, stock);
          }}><Hash size={16} /></IconButton>
        {modelOptions.length > 0 && <AppSelect value={model} onChange={onModelChange} options={modelOptions}
          label="选择聊天模型" className="composer-model-select" disabled={disabled} />}
        <span className="ml-auto" />
        <IconButton label="发送消息" type="submit" disabled={disabled || !message.text}>
          <Send size={16} />
        </IconButton>
      </div>
    </form>
  );
}

function insertStock(editor: Editor, stock: { symbol: string; name: string }) {
  const symbols = serializeMessage(editor.children).symbols;
  if (symbols.includes(stock.symbol) || symbols.length >= 5) return;
  if (!editor.selection) Transforms.select(editor, Editor.end(editor, []));
  const element: StockElement = { type: "stock", symbol: stock.symbol, name: stock.name, children: [{ text: "" }] };
  Transforms.insertNodes(editor, element);
  Transforms.move(editor);
  Transforms.insertText(editor, " ");
}
