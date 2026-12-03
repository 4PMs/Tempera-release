// Adapted from Vercel AI Elements (Apache-2.0, https://github.com/vercel/ai-elements): conversation.tsx. The scroll box that follows the newest message.
import { ArrowDown } from "@/components/ui/icons";
import type { ComponentProps } from "react";
import { StickToBottom, useStickToBottomContext } from "use-stick-to-bottom";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export const Conversation = ({ className, ...props }: ComponentProps<typeof StickToBottom>) => (
  <StickToBottom className={cn("relative min-h-0 flex-1 overflow-y-hidden", className)} initial="smooth" resize="smooth" role="log" {...props} />
);

export const ConversationContent = ({ className, ...props }: ComponentProps<typeof StickToBottom.Content>) => (
  <StickToBottom.Content className={cn("flex flex-col gap-6 p-4", className)} {...props} />
);

export const ConversationScrollButton = ({ className, ...props }: ComponentProps<typeof Button>) => {
  const { isAtBottom, scrollToBottom } = useStickToBottomContext();
  return !isAtBottom && (
    <Button type="button" size="icon" variant="outline" onClick={() => scrollToBottom()} className={cn("absolute bottom-3 left-1/2 size-8 -translate-x-1/2 rounded-full shadow-sm", className)} {...props}>
      <ArrowDown />
    </Button>
  );
};
