// Dialog and side drawer on shadcn's Dialog and Sheet, keeping the Modal.Header/Body/Footer shape the pages already use.
import * as React from "react";
import { Dialog, DialogContent, DialogTitle } from "../shadcn/dialog";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "../shadcn/sheet";
import { cn } from "@/lib/utils";

type ModalProps = { open?: boolean; onRequestClose?: (event?: unknown) => void; returnFocus?: unknown; style?: React.CSSProperties; className?: string; children?: React.ReactNode };

function Modal({ open = false, onRequestClose, style, className, children }: ModalProps) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onRequestClose?.(); }}>
      <DialogContent className={cn("gap-0 rounded-lg p-0 sm:max-w-none", className)} style={{ maxWidth: "calc(100vw - 2rem)", ...style }} aria-describedby={undefined}>
        {children}
      </DialogContent>
    </Dialog>
  );
}
Modal.Header = function ModalHeader({ title, children }: { title?: React.ReactNode; onRequestClose?: unknown; children?: React.ReactNode }) {
  return <div className="border-b border-border px-5 py-3.5 pr-12"><DialogTitle className="m-0 text-base font-semibold leading-6">{title ?? children}</DialogTitle></div>;
};
Modal.Body = function ModalBody({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("max-h-[70vh] overflow-y-auto px-5 py-4 text-sm", className)} {...props} />;
};
Modal.Footer = function ModalFooter({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("flex items-center justify-end gap-2 border-t border-border px-5 py-3", className)} {...props} />;
};

type DrawerProps = { open?: boolean; onRequestClose?: (event?: unknown) => void; returnFocus?: unknown; width?: number | string; title?: React.ReactNode; subtitle?: React.ReactNode; divider?: string; children?: React.ReactNode };

function Drawer({ open = false, onRequestClose, width = 420, title, subtitle, children }: DrawerProps) {
  return (
    <Sheet open={open} onOpenChange={(next) => { if (!next) onRequestClose?.(); }}>
      <SheetContent side="right" className="gap-0 p-0 sm:max-w-none" style={{ width, maxWidth: "100vw" }} aria-describedby={undefined}>
        {title != null && (
          <div className="border-b border-border px-5 py-3.5 pr-12">
            <SheetTitle className="m-0 text-base font-semibold">{title}</SheetTitle>
            {subtitle && <SheetDescription className="m-0 mt-0.5 text-xs">{subtitle}</SheetDescription>}
          </div>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
      </SheetContent>
    </Sheet>
  );
}
Drawer.Header = function DrawerHeader({ title, subtitle }: { title?: React.ReactNode; subtitle?: React.ReactNode }) {
  return (
    <div className="border-b border-border px-5 py-3.5 pr-12">
      <SheetTitle className="m-0 text-base font-semibold">{title}</SheetTitle>
      {subtitle && <SheetDescription className="m-0 mt-0.5 text-xs">{subtitle}</SheetDescription>}
    </div>
  );
};

export { Modal, Drawer };
