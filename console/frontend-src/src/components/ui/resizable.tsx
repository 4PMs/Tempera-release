// After shadcn/ui resizable (MIT, https://github.com/shadcn-ui/ui), on react-resizable-panels 4 (Group, Panel, Separator).
import { GripVertical } from "@/components/ui/icons";
import { Group, Panel, Separator } from "react-resizable-panels";
import { cn } from "@/lib/utils";

export const ResizablePanelGroup = ({ className, ...props }: React.ComponentProps<typeof Group>) => (
  <Group className={cn("flex h-full w-full", className)} {...props} />
);

export const ResizablePanel = Panel;

export const ResizableHandle = ({ className, ...props }: React.ComponentProps<typeof Separator>) => (
  <Separator className={cn("relative flex w-px items-center justify-center bg-border after:absolute after:inset-y-0 after:left-1/2 after:w-3 after:-translate-x-1/2 focus-visible:outline-none", className)} {...props}>
    <div className="z-10 flex h-5 w-3 items-center justify-center rounded-sm border border-border bg-card"><GripVertical className="size-2.5 text-muted-foreground" /></div>
  </Separator>
);
