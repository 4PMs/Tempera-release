import { t } from "@/i18n";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";

type RunAdvancedFieldsProps = {
  provider: string;
  /** Providers from the console (built-in and registered). Falls back to the built-in names while loading. */
  providers?: { id: string; label: string }[];
  /** More than one model is selected: each model uses its own provider, so a single choice would not apply. */
  providerLocked?: boolean;
  onProviderChange: (value: string) => void;
  workers: number;
  onWorkersChange: (value: number) => void;
};

const FALLBACK_PROVIDERS = ["deepseek", "openai", "codex-app-server", "ollama"].map((id) => ({ id, label: id }));

export function RunAdvancedFields({
  provider,
  providers = FALLBACK_PROVIDERS,
  providerLocked = false,
  onProviderChange,
  workers,
  onWorkersChange,
}: RunAdvancedFieldsProps) {
  return (
    <>
      <Field label={t("프로바이더")} hint={providerLocked ? t("모델을 여러 개 고르면 모델별로 자동 지정됩니다.") : undefined}>
        <Select className="w-full" value={provider} disabled={providerLocked} onChange={(e) => onProviderChange(e.target.value)}>
          {providers.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
          {!providers.some((item) => item.id === provider) && <option value={provider}>{provider}</option>}
        </Select>
      </Field>
      <Field label={t("병렬 작업 수")} hint={t("최대 8")}>
        <Input type="number" min="1" max="8" value={workers} onChange={(e) => onWorkersChange(Math.max(1, Number(e.target.value)))} />
      </Field>
    </>
  );
}
