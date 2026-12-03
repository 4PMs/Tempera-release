import { Multiselect } from "@/components/ui/kit";

export type FacetOption = { value: string; label: string; count?: number; /** Hover explanation of the option. */ title?: string };

/** A multi-value filter as a compact Multiselect: no selection means no filtering. */
export function FacetSelect({ label, options, selected, onChange, width = 160 }: { width?: number; label: string; options: FacetOption[]; selected: Set<string>; onChange: (next: Set<string>) => void }) {
  return (
    <Multiselect inline compact placeholder={label} values={[...selected]} onChange={(_event: unknown, data: { values: (string | number | boolean)[] }) => onChange(new Set(data.values.map(String)))} style={{ width, flex: "none" }}>
      {options.map((option) => <Multiselect.Option key={option.value} title={option.title} value={option.value} label={option.count == null ? option.label : `${option.label} (${option.count})`} />)}
    </Multiselect>
  );
}
