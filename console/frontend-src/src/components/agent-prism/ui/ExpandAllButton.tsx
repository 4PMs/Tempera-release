import { t } from "@/i18n";
import type { ComponentPropsWithRef, ReactElement } from "react";

import { ChevronsUpDown } from "@/components/ui/icons";

import type { ReadonlyProps } from "./ReadonlyProps";

import { IconButton } from "./IconButton";

export type SpanCardExpandAllButtonProps = ComponentPropsWithRef<"button"> & {
  onExpandAll: () => void;
};

export const ExpandAllButton = ({
  "aria-label": ariaLabel = t("모두 펼치기"),
  onExpandAll,
  ...rest
}: ReadonlyProps<SpanCardExpandAllButtonProps>): ReactElement => {
  return (
    <IconButton aria-label={ariaLabel} onClick={onExpandAll} size="6" {...rest}>
      <ChevronsUpDown className="size-3.5" />
    </IconButton>
  );
};
