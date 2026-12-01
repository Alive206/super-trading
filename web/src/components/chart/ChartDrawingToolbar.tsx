import {
  MousePointer2,
  Minus,
  MoveVertical,
  MoveUpRight,
  GitCommitHorizontal,
  ChartNoAxesCombined,
  RectangleHorizontal,
  Triangle,
  Spline,
  Type,
  Ruler,
  CalendarRange,
  Magnet,
  LockKeyhole,
  UnlockKeyhole,
  Eye,
  EyeOff,
  Undo2,
  Redo2,
  Trash2,
  Repeat2,
  PanelsTopLeft,
  Layers,
  ImageDown,
  ChevronRight,
} from "lucide-react";
import { AppMenu } from "@/components/common/AppMenu";
import { IconButton } from "@/components/common/IconButton";
import { cn } from "@/lib/utils";
import {
  tools,
  type DrawingSnapshot,
  type DrawingTool,
  type ToolName,
} from "./drawing-types";
import type { DrawingController } from "./lib/drawing-controller";

export function ChartDrawingToolbar({
  state,
  controller,
  choose,
  onClear,
  onObjects,
}: {
  state: DrawingSnapshot;
  controller: DrawingController;
  choose: (tool: DrawingTool) => void;
  onClear: () => void;
  onObjects: () => void;
}) {
  const groups: { label: string; icon: typeof Minus; names: ToolName[] }[] = [
    {
      label: "线条工具",
      icon: GitCommitHorizontal,
      names: [
        "segment",
        "rayLine",
        "straightLine",
        "horizontalStraightLine",
        "verticalStraightLine",
        "priceLine",
      ],
    },
    {
      label: "通道工具",
      icon: ChartNoAxesCombined,
      names: ["parallelStraightLine", "priceChannelLine"],
    },
    {
      label: "形状工具",
      icon: RectangleHorizontal,
      names: ["stRectangle", "stTriangle"],
    },
    {
      label: "测量工具",
      icon: Ruler,
      names: ["stRange", "stPriceRange", "stDateRange"],
    },
  ];
  const icons: Partial<Record<ToolName, typeof Minus>> = {
    segment: GitCommitHorizontal,
    rayLine: MoveUpRight,
    straightLine: Minus,
    horizontalStraightLine: Minus,
    verticalStraightLine: MoveVertical,
    stTriangle: Triangle,
    stRectangle: RectangleHorizontal,
    stDateRange: CalendarRange,
    stPriceRange: MoveVertical,
    stRange: Ruler,
  };
  return (
    <div className="drawing-rail" role="toolbar" aria-label="股票绘图工具">
      <IconButton
        label="选择 / 取消绘图 (Esc)"
        aria-pressed={state.activeTool === "cursor"}
        onClick={() => choose("cursor")}
      >
        <MousePointer2 />
      </IconButton>
      {groups.slice(0, 2).map((group) => (
        <AppMenu
          key={group.label}
          label={group.label}
          side="right"
          align="start"
          trigger={
            <IconButton
              label={group.label}
              className={cn(
                "drawing-group",
                group.names.includes(state.activeTool as ToolName) && "active",
              )}
            >
              <group.icon />
              <ChevronRight className="group-chevron" />
            </IconButton>
          }
          items={group.names.map((name) => {
            const Icon = icons[name] ?? group.icon;
            return {
              label: tools[name].label,
              icon: <Icon size={15} />,
              onSelect: () => choose(name),
            };
          })}
        />
      ))}
      <IconButton
        label="斐波那契回撤"
        className={cn(state.activeTool === "stFibonacci" && "active")}
        onClick={() => choose("stFibonacci")}
      >
        <Layers />
      </IconButton>
      {groups.slice(2).map((group) => (
        <AppMenu
          key={group.label}
          label={group.label}
          side="right"
          align="start"
          trigger={
            <IconButton
              label={group.label}
              className={cn(
                "drawing-group",
                group.names.includes(state.activeTool as ToolName) && "active",
              )}
            >
              <group.icon />
              <ChevronRight className="group-chevron" />
            </IconButton>
          }
          items={group.names.map((name) => {
            const Icon = icons[name] ?? group.icon;
            return {
              label: tools[name].label,
              icon: <Icon size={15} />,
              onSelect: () => choose(name),
            };
          })}
        />
      ))}
      <IconButton
        label="文字标注"
        className={cn(state.activeTool === "stText" && "active")}
        onClick={() => choose("stText")}
      >
        <Type />
      </IconButton>
      <IconButton
        label="画笔"
        className={cn(state.activeTool === "brush" && "active")}
        onClick={() => choose("brush")}
      >
        <Spline />
      </IconButton>
      <span className="drawing-rail-divider" />
      <AppMenu
        label="磁吸设置"
        side="right"
        align="start"
        trigger={
          <IconButton
            label="磁吸设置"
            aria-pressed={state.mode !== "normal"}
            className={cn(state.mode !== "normal" && "active")}
          >
            <Magnet />
          </IconButton>
        }
        items={[
          {
            label: "关闭磁吸",
            checked: state.mode === "normal",
            onSelect: () => controller.setMode("normal"),
          },
          {
            label: "弱磁吸 · 靠近 OHLC 时吸附",
            checked: state.mode === "weak_magnet",
            onSelect: () => controller.setMode("weak_magnet"),
          },
          {
            label: "强磁吸 · 始终吸附 OHLC",
            checked: state.mode === "strong_magnet",
            onSelect: () => controller.setMode("strong_magnet"),
          },
        ]}
      />
      <IconButton
        label="连续绘图"
        aria-pressed={state.stayDrawing}
        className={cn(state.stayDrawing && "active")}
        onClick={controller.toggleStay}
      >
        <Repeat2 />
      </IconButton>
      <IconButton
        label={
          state.records.length && state.records.every((r) => r.lock)
            ? "解锁全部图形"
            : "锁定全部图形"
        }
        disabled={!state.records.length}
        onClick={controller.toggleLocks}
      >
        {state.records.length && state.records.every((r) => r.lock) ? (
          <LockKeyhole />
        ) : (
          <UnlockKeyhole />
        )}
      </IconButton>
      <IconButton
        label={state.hidden ? "显示全部图形" : "隐藏全部图形"}
        aria-pressed={state.hidden}
        disabled={!state.records.length}
        onClick={controller.toggleHidden}
      >
        {state.hidden ? <EyeOff /> : <Eye />}
      </IconButton>
      <span className="drawing-rail-divider" />
      <IconButton
        label="撤销 (Ctrl+Z)"
        disabled={!state.undoCount}
        onClick={controller.undo}
      >
        <Undo2 />
      </IconButton>
      <IconButton
        label="重做 (Ctrl+Shift+Z)"
        disabled={!state.redoCount}
        onClick={controller.redo}
      >
        <Redo2 />
      </IconButton>
      <IconButton label="图形管理" onClick={onObjects}>
        <Layers />
      </IconButton>
      <IconButton
        label="删除全部图形"
        disabled={!state.records.length}
        onClick={onClear}
      >
        <Trash2 />
      </IconButton>
      <span className="drawing-rail-spacer" />
      <IconButton label="适应全部行情" onClick={controller.fit}>
        <PanelsTopLeft />
      </IconButton>
      <IconButton label="保存图表图片" onClick={controller.exportImage}>
        <ImageDown />
      </IconButton>
    </div>
  );
}
