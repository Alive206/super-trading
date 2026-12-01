import { useId, useState, type ComponentProps } from "react";
import { Eye, EyeOff, type LucideIcon } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

type Props = Omit<ComponentProps<typeof Input>, "id" | "className"> & {
  label: string;
  icon: LucideIcon;
  error?: string;
};

export function AuthField({ label, icon: Icon, error, type = "text", ...props }: Props) {
  const id = useId();
  const [revealed, setRevealed] = useState(false);
  const isPassword = type === "password";

  return (
    <div className="auth-field">
      <label htmlFor={id}>{label}</label>
      <div className="auth-input-wrap">
        <Icon className="auth-field-icon" size={16} aria-hidden="true" />
        <Input
          {...props}
          id={id}
          type={isPassword && revealed ? "text" : type}
          className="auth-input"
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
        />
        {isPassword && (
          <Button
            variant="ghost"
            size="icon-sm"
            className="auth-password-toggle"
            type="button"
            aria-label={revealed ? "隐藏密码" : "显示密码"}
            aria-pressed={revealed}
            aria-controls={id}
            disabled={props.disabled}
            onClick={() => setRevealed((value) => !value)}
          >
            {revealed ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
          </Button>
        )}
      </div>
      {error && <p className="auth-field-error" id={`${id}-error`} role="alert">{error}</p>}
    </div>
  );
}
