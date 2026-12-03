// After Vercel AI Elements' shimmer.tsx (Apache-2.0, https://github.com/vercel/ai-elements), as a CSS animation instead of the motion library.
import { cn } from "@/lib/utils";

/** Text with a light band running across it: "the answer is being written". */
export function Shimmer({ children, className }: { children: string; className?: string }) {
  return (
    <span
      className={cn("inline-block bg-[length:250%_100%] bg-clip-text text-sm text-transparent motion-safe:animate-[shimmer_2s_linear_infinite]", className)}
      style={{ backgroundImage: "linear-gradient(90deg, transparent calc(50% - 24px), var(--background), transparent calc(50% + 24px)), linear-gradient(var(--muted-foreground), var(--muted-foreground))", backgroundRepeat: "no-repeat, padding-box" }}
    >
      {children}
    </span>
  );
}
