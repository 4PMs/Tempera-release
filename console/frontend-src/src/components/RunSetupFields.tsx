import { t } from "@/i18n";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/input";

type RunSetupFieldsProps = {
  environments?: { name: string; display_name: string; base_url?: string | null }[];
  environmentName?: string;
  onEnvironmentChange?: (name: string) => void;
};

export function RunSetupFields({ environments = [], environmentName = "", onEnvironmentChange }: RunSetupFieldsProps) {
  return (
    <Field label={t("대상 환경")}>
      {onEnvironmentChange && (
        <Select className="w-full" aria-label={t("대상 환경")} value={environmentName} onChange={(e) => onEnvironmentChange(e.target.value)}>
          {environments.map((environment) => <option key={environment.name} value={environment.name}>{environment.display_name || environment.name}</option>)}
        </Select>
      )}
    </Field>
  );
}
