import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";

export function AppDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  icon,
  footer,
  className,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  icon?: ReactNode;
  footer?: ReactNode;
  className?: string;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className={cn("common-dialog", className)}>
        <DialogHeader className="common-dialog-header">
          {icon && (
            <span className="dialog-title-icon" aria-hidden="true">
              {icon}
            </span>
          )}
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <div className="common-dialog-body">
          <DialogDescription
            className={description ? "dialog-description" : "sr-only"}
          >
            {description ?? title}
          </DialogDescription>
          {children}
        </div>
        {footer && <div className="common-dialog-footer">{footer}</div>}
      </DialogContent>
    </Dialog>
  );
}
