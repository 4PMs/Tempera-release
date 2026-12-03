import { Children, Fragment, isValidElement, type ReactNode } from "react";

export type SelectEntry =
  | { kind: "group"; label: ReactNode }
  | { kind: "option"; value: string; label: ReactNode; disabled: boolean };

/** optgroup and fragments contain options; they are never selectable values themselves. */
export function selectOptions(children: ReactNode, disabled = false): SelectEntry[] {
  const entries: SelectEntry[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement<{ children?: ReactNode; value?: string | number; label?: string; disabled?: boolean }>(child)) return;
    const props = child.props;
    if (child.type === "optgroup") {
      entries.push({ kind: "group", label: props.label });
      entries.push(...selectOptions(props.children, disabled || !!props.disabled));
    } else if (child.type === Fragment) {
      entries.push(...selectOptions(props.children, disabled));
    } else if (child.type === "option") {
      entries.push({ kind: "option", value: String(props.value ?? props.children ?? ""), label: props.label ?? props.children, disabled: disabled || !!props.disabled });
    }
  });
  return entries;
}
