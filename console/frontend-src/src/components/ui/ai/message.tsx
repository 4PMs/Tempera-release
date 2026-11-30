// Adapted from Vercel AI Elements (Apache-2.0, https://github.com/vercel/ai-elements): message.tsx. Streamdown renders the Markdown of an answer.
import type { HTMLAttributes } from "react";
import { memo } from "react";
import { Streamdown } from "streamdown";
import { cn } from "@/lib/utils";

export const Message = ({ className, from, ...props }: HTMLAttributes<HTMLDivElement> & { from: "user" | "assistant" }) => (
  <div className={cn("group flex w-full max-w-[92%] flex-col gap-2", from === "user" ? "is-user ml-auto justify-end" : "is-assistant", className)} {...props} />
);

export const MessageContent = ({ className, ...props }: HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn(
      "flex w-fit min-w-0 max-w-full flex-col gap-2 overflow-hidden text-sm",
      "group-[.is-user]:ml-auto group-[.is-user]:rounded-lg group-[.is-user]:rounded-br-md group-[.is-user]:bg-primary group-[.is-user]:px-3.5 group-[.is-user]:py-2.5 group-[.is-user]:text-primary-foreground",
      "group-[.is-assistant]:text-foreground",
      className,
    )}
    {...props}
  />
);

export const MessageResponse = memo(
  ({ className, ...props }: React.ComponentProps<typeof Streamdown>) => (
    <Streamdown className={cn("size-full leading-relaxed [&>*:first-child]:mt-0 [&>*:last-child]:mb-0", className)} {...props} />
  ),
  (prev, next) => prev.children === next.children,
);
