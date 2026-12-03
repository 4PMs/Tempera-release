import { useEffect, useRef } from "react";

type LlmExtension = {
  mount: (element: HTMLElement) => void;
  unmount: (element: HTMLElement) => void;
};

export function LlmPage() {
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    const element = ref.current;
    const extension = (window as Window & { TemperaLlm?: LlmExtension }).TemperaLlm;
    if (element && extension) extension.mount(element);
    return () => {
      if (element && extension) extension.unmount(element);
    };
  }, []);

  return <main ref={ref} className="min-h-0 min-w-0 flex-1 overflow-y-auto" aria-label="LLM 모델" />;
}
