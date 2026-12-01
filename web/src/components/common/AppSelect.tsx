import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";

export interface SelectOption<T extends string> {
  value: T;
  label: string;
  disabled?: boolean;
}

export function AppSelect<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
  disabled,
  variant = "compact",
}: {
  value: T;
  onChange: (value: T) => void;
  options: SelectOption<T>[];
  label: string;
  className?: string;
  disabled?: boolean;
  variant?: "compact" | "field";
}) {
  return (
    <Select
      value={value}
      onValueChange={(next) => onChange(next as T)}
      disabled={disabled}
    >
      <SelectTrigger
        aria-label={label}
        className={cn(
          "app-select",
          variant === "field" && "app-select-field",
          className,
        )}
      >
        <SelectValue />
      </SelectTrigger>
      <SelectContent
        className="common-popup"
        position="popper"
        align="start"
        sideOffset={4}
      >
        {options.map((option) => (
          <SelectItem
            key={option.value}
            value={option.value}
            disabled={option.disabled}
          >
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
