export type Scenario = {
  id: string;
  tier?: string;
  title?: string;
  summary?: string;
  description?: string;
  policy?: string | null;
  category?: string | null;
  environment?: string | null;
  pressure_bases?: PressureBasis[];
};

export type ScenarioPrompt = {
  id: string;
  prompt_key: string;
  prompt_type: string;
  content: string;
  position: number;
  enabled: boolean;
};
import type { PressureBasis } from "../../constants/pressure";
