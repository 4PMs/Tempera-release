import type { ReactNode } from "react";

/** The dashed empty state every Overview panel uses when it has nothing to list. */
export const Placeholder = ({ children }: { children: ReactNode }) => <p className="m-0 flex h-16 items-center justify-center rounded-lg border border-dashed border-border px-4 text-center text-sm text-muted-foreground">{children}</p>;
