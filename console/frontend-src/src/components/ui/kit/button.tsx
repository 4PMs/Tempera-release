import * as React from "react";
import { ChevronDown } from "@/components/ui/icons";
import { Button as BaseButton } from "../button";

const VARIANT: Record<string, "default" | "outline" | "ghost" | "destructive" | "secondary"> = { primary: "default", secondary: "outline", subtle: "ghost", default: "outline", destructive: "destructive", toggle: "outline" };

type Props = Omit<React.ComponentProps<"button">, "ref"> & { label?: React.ReactNode; appearance?: string; icon?: React.ReactNode; isMenu?: boolean; inline?: boolean; to?: string };

/** The labelled button the pages use: `label` or children, an optional icon and a menu chevron. */
export const Button = React.forwardRef<HTMLButtonElement, Props>(function Button({ label, appearance = "secondary", icon, isMenu, inline: _inline, to: _to, children, type = "button", ...props }, ref) {
  return (
    <BaseButton ref={ref as never} type={type} variant={VARIANT[appearance] ?? "outline"} size="default" {...props}>
      {icon}{label}{children}{isMenu && <ChevronDown aria-hidden />}
    </BaseButton>
  );
});
