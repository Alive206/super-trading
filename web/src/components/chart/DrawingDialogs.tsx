import { useState } from "react";
import {
  Type,
  Layers,
  Trash2,
  Eye,
  EyeOff,
  LockKeyhole,
  UnlockKeyhole,
} from "lucide-react";
import { AppDialog } from "@/components/common/AppDialog";
import { IconButton } from "@/components/common/IconButton";
import { Button } from "@/components/ui/button";
import { tools, type DrawingSnapshot } from "./drawing-types";
import type { DrawingController } from "./lib/drawing-controller";

export function DrawingTextDialog({
  initial,
  onClose,
  onSave,
}: {
  initial: string;
  onClose: () => void;
  onSave: (text: string) => void;
}) {
  const [text, setText] = useState(initial);
  return (
    <AppDialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title="文字标注"
      icon={<Type />}
      footer={
        <>
          <Button size="sm" variant="outline" onClick={onClose}>
            取消
          </Button>
          <Button
            size="sm"
            type="submit"
            form="drawing-text"
            disabled={!text.trim()}
          >
            确定
          </Button>
        </>
      }
    >
      <form
        id="drawing-text"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) onSave(text.trim());
        }}
      >
        <label className="field-label">
          标注文字
          <input
            aria-label="标注文字"
            autoFocus
            maxLength={200}
            value={text}
            placeholder="输入标注文字"
            onChange={(e) => setText(e.target.value)}
          />
        </label>
      </form>
    </AppDialog>
  );
}
export function DrawingObjectsDialog({
  state,
  controller,
  onClose,
}: {
  state: DrawingSnapshot;
  controller: DrawingController;
  onClose: () => void;
}) {
  return (
    <AppDialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title="图形管理"
      icon={<Layers />}
      footer={
        <>
          <span className="mr-auto text-xs text-muted-foreground">
            {state.records.length} 个图形 · 本机保存
          </span>
          <Button size="sm" onClick={onClose}>
            完成
          </Button>
        </>
      }
    >
      <div className="dialog-list">
        {state.records.map((r, i) => (
          <div className="dialog-list-row" key={r.id}>
            <button
              className="dialog-list-pick"
              onClick={() => {
                controller.select(r.id);
                onClose();
              }}
            >
              <span
                className="drawing-object-color"
                style={{ background: r.style.color }}
              />
              <span className="dialog-list-text">
                <span className="dialog-list-title">
                  {tools[r.name].label} {i + 1}
                </span>
                <span className="dialog-list-meta">
                  {r.text ??
                    `${new Date(r.points[0].timestamp).toLocaleDateString("zh-CN", { timeZone: "Asia/Shanghai" })} · ${r.points[0].value.toFixed(2)}`}
                </span>
              </span>
            </button>
            <IconButton
              label={`${r.visible ? "隐藏" : "显示"}图形 ${i + 1}`}
              onClick={() =>
                controller.updateRecord(r.id, { visible: !r.visible })
              }
            >
              {r.visible ? <Eye /> : <EyeOff />}
            </IconButton>
            <IconButton
              label={`${r.lock ? "解锁" : "锁定"}图形 ${i + 1}`}
              onClick={() => controller.updateRecord(r.id, { lock: !r.lock })}
            >
              {r.lock ? <LockKeyhole /> : <UnlockKeyhole />}
            </IconButton>
            <IconButton
              label={`删除图形 ${i + 1}`}
              onClick={() => controller.remove(r.id)}
            >
              <Trash2 />
            </IconButton>
          </div>
        ))}
        {!state.records.length && (
          <div className="dialog-empty">
            <Layers />
            <span>暂无图形</span>
          </div>
        )}
      </div>
    </AppDialog>
  );
}
