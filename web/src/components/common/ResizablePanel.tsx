import { useRef, type ReactNode, type PointerEvent } from "react";

export function ResizablePanel({
  id,
  label,
  side,
  width,
  min,
  max,
  hidden,
  onResize,
  onReset,
  children,
}: {
  id: string;
  label: string;
  side: "left" | "right";
  width: number;
  min: number;
  max: number;
  hidden: boolean;
  onResize: (width: number) => void;
  onReset: () => void;
  children: ReactNode;
}) {
  const drag = useRef<{ pointerId: number; x: number; width: number } | null>(
    null,
  );
  const clamp = (value: number) =>
    Math.round(Math.max(min, Math.min(max, value)));
  const finish = (event: PointerEvent<HTMLDivElement>) => {
    if (drag.current?.pointerId !== event.pointerId) return;
    drag.current = null;
    event.currentTarget.removeAttribute("data-dragging");
    if (event.currentTarget.hasPointerCapture(event.pointerId))
      event.currentTarget.releasePointerCapture(event.pointerId);
  };
  return (
    <div
      id={id}
      className={`resizable-panel resizable-panel-${side}`}
      style={{ width: hidden ? 0 : width }}
      data-collapsed={hidden}
      aria-hidden={hidden}
      inert={hidden}
    >
      <div className="panel-viewport">
        <div className="resizable-panel-content" style={{ width }}>
          {children}
        </div>
      </div>
      <div
        className={`panel-resize-handle panel-resize-${side}`}
        role="separator"
        aria-label={`调整${label}宽度`}
        aria-orientation="vertical"
        aria-controls={id}
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={width}
        aria-valuetext={`${width} 像素`}
        tabIndex={hidden ? -1 : 0}
        title="拖动调整宽度，双击恢复默认"
        onDoubleClick={onReset}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.preventDefault();
          event.currentTarget.focus();
          drag.current = {
            pointerId: event.pointerId,
            x: event.clientX,
            width,
          };
          event.currentTarget.setPointerCapture(event.pointerId);
          event.currentTarget.setAttribute("data-dragging", "true");
        }}
        onPointerMove={(event) => {
          const active = drag.current;
          if (!active || active.pointerId !== event.pointerId) return;
          onResize(
            clamp(
              active.width +
                (event.clientX - active.x) * (side === "right" ? 1 : -1),
            ),
          );
        }}
        onPointerUp={finish}
        onPointerCancel={finish}
        onLostPointerCapture={(event) => {
          if (drag.current?.pointerId === event.pointerId) drag.current = null;
          event.currentTarget.removeAttribute("data-dragging");
        }}
        onKeyDown={(event) => {
          const step = event.shiftKey ? 40 : 10;
          let next: number;
          if (event.key === "ArrowLeft")
            next = width + (side === "right" ? -step : step);
          else if (event.key === "ArrowRight")
            next = width + (side === "right" ? step : -step);
          else if (event.key === "Home") next = min;
          else if (event.key === "End") next = max;
          else return;
          event.preventDefault();
          onResize(clamp(next));
        }}
      />
    </div>
  );
}
