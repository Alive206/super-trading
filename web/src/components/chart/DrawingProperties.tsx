import {
  LockKeyhole,
  UnlockKeyhole,
  Eye,
  EyeOff,
  Trash2,
  Pencil,
  X,
} from "lucide-react";
import { IconButton } from "@/components/common/IconButton";
import { AppSelect } from "@/components/common/AppSelect";
import { drawingColors, tools, type DrawingSnapshot } from "./drawing-types";
import type { DrawingController } from "./lib/drawing-controller";

export function DrawingProperties({
  state,
  controller,
  editText,
}: {
  state: DrawingSnapshot;
  controller: DrawingController;
  editText: (id: string, text: string) => void;
}) {
  const selected = state.records.find((r) => r.id === state.selectedId);
  const style = selected?.style ?? state.style;
  return (
    <div className="drawing-properties" role="toolbar" aria-label="图形属性">
      <span className="drawing-properties-name">
        {selected ? tools[selected.name].label : "画线样式"}
      </span>
      <label className="drawing-color" title="线条颜色">
        <span style={{ background: style.color }} />
        <input
          aria-label="线条颜色"
          type="color"
          value={style.color}
          onChange={(e) => controller.changeStyle({ color: e.target.value })}
          list="drawing-palette"
        />
      </label>
      <datalist id="drawing-palette">
        {drawingColors.map((color) => (
          <option key={color} value={color} />
        ))}
      </datalist>
      <AppSelect
        label="线宽"
        value={String(style.width)}
        onChange={(value) => controller.changeStyle({ width: Number(value) })}
        options={[1, 2, 3, 4].map((n) => ({
          value: String(n),
          label: `${n}px`,
        }))}
      />
      <AppSelect
        label="线型"
        value={style.dashed ? "dashed" : "solid"}
        onChange={(value) =>
          controller.changeStyle({ dashed: value === "dashed" })
        }
        options={[
          { value: "solid", label: "实线" },
          { value: "dashed", label: "虚线" },
        ]}
      />
      {selected && (
        <>
          <span className="toolbar-divider" />
          {selected.name === "stText" && (
            <IconButton
              label="编辑文字"
              onClick={() => editText(selected.id, selected.text ?? "")}
            >
              <Pencil />
            </IconButton>
          )}
          <IconButton
            label={selected.lock ? "解锁选中图形" : "锁定选中图形"}
            onClick={() =>
              controller.updateRecord(selected.id, { lock: !selected.lock })
            }
          >
            {selected.lock ? <LockKeyhole /> : <UnlockKeyhole />}
          </IconButton>
          <IconButton
            label={selected.visible ? "隐藏选中图形" : "显示选中图形"}
            onClick={() =>
              controller.updateRecord(selected.id, {
                visible: !selected.visible,
              })
            }
          >
            {selected.visible ? <Eye /> : <EyeOff />}
          </IconButton>
          <IconButton
            label="删除选中图形 (Delete)"
            onClick={() => controller.remove()}
          >
            <Trash2 />
          </IconButton>
          <IconButton label="取消选择" onClick={() => controller.select(null)}>
            <X />
          </IconButton>
        </>
      )}
    </div>
  );
}
