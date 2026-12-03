// Adapted from Vercel AI Elements (Apache-2.0, https://github.com/vercel/ai-elements): suggestion.tsx.
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export const Suggestions = ({ className, ...props }: ComponentProps<"div">) => (
  <div className={cn("flex flex-wrap items-center gap-2", className)} {...props} />
);

export const Suggestion = ({ suggestion, onClick, className, ...props }: Omit<ComponentProps<typeof Button>, "onClick"> & { suggestion: string; onClick?: (suggestion: string) => void }) => (
  <Button type="button" variant="outline" size="sm" onClick={() => onClick?.(suggestion)} className={cn("h-auto rounded-md px-3 py-1.5 text-left text-xs font-normal text-muted-foreground hover:text-foreground", className)} {...props}>
    {suggestion}
  </Button>
);
