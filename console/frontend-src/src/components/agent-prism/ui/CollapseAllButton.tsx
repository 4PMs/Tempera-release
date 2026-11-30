import { t } from "@/i18n";
import type { ComponentPropsWithRef, ReactElement } from "react";

import { ChevronsDownUp } from "@/components/ui/icons";

import type { ReadonlyProps } from "./ReadonlyProps";

import { IconButton } from "./IconButton";

export type SpanCardCollapseAllButtonProps = ComponentPropsWithRef<"button"> & {
  onCollapseAll: () => void;
};

export const CollapseAllButton = ({
  "aria-label": ariaLabel = t("모두 접기"),
  onCollapseAll,
  ...rest
}: ReadonlyProps<SpanCardCollapseAllButtonProps>): ReactElement => {
  return (
    <IconButton
      aria-label={ariaLabel}
      onClick={onCollapseAll}
      size="6"
      {...rest}
    >
      <ChevronsDownUp className="size-3.5" />
    </IconButton>
  );
};
