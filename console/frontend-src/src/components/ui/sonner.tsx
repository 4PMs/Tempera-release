import { useSyncExternalStore } from "react";
import { Toaster as Sonner, toast } from "sonner";

const subscribe = (notify: () => void) => {
  const observer = new MutationObserver(notify);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => observer.disconnect();
};
const isDark = () => document.documentElement.classList.contains("dark");

/** App-wide toast outlet, themed from the <html> .dark class. */
function Toaster() {
  const dark = useSyncExternalStore(subscribe, isDark, () => false);
  return (
    <Sonner
      theme={dark ? "dark" : "light"}
      position="bottom-right"
      closeButton
      toastOptions={{ classNames: { toast: "!rounded-lg !border-border !bg-card !text-card-foreground !shadow-lg", description: "!text-muted-foreground" } }}
    />
  );
}

export { Toaster, toast };
