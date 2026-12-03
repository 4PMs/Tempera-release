import { useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Drawer } from "@/components/ui/kit";

type Props = {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
  /** Override the body wrapper (e.g. to let children own scrolling and a fixed footer). */
  bodyClassName?: string;
};

/** Right-side panel: the Drawer with its header (title, subtitle, close button) and a scrolling body. `max-w-2xl` in className asks for the wide one. */
export function Sheet({ open, onClose, title, description, children, className, bodyClassName }: Props) {
  const returnFocus = useRef<null>(null);
  return (
    <Drawer open={open} returnFocus={returnFocus} divider="header" width={className?.includes("max-w-2xl") ? "42rem" : className?.includes("max-w-md") ? "28rem" : "36rem"} onRequestClose={() => onClose()}>
      <Drawer.Header title={title} subtitle={description} />
      <div className={cn("min-h-0 flex-1 overflow-y-auto p-5", bodyClassName)}>{children}</div>
    </Drawer>
  );
}
