import type { AssetLink, RouteStep } from "./ScenarioRouteGraph";

export function connectionProblem(source: string, destination: string, links: AssetLink[], steps: RouteStep[]): string | null {
  if (!source || !destination || source === destination) return "서로 다른 출발·도착 자산을 선택하세요.";
  if (steps.some((step) => step.from_asset_id === source && step.to_asset_id === destination)) return "같은 자산 구간에 이미 공격 단계가 있습니다.";
  if (!links.some((link) => link.from_asset_id === source && link.to_asset_id === destination)) return "환경에 등록되지 않은 연결입니다.";
  return null;
}

export function newRouteStep(source: string, destination: string, nameOf: (id: string) => string, id: string) {
  return {
    id,
    name: `${nameOf(source)} → ${nameOf(destination)}`,
    from_asset_id: source,
    to_asset_id: destination,
    asset_id: destination,
    technique_id: "",
    variant_id: "",
    phase: "Execution",
    tags: [],
    description: "",
    observation: "",
    requirements: "",
  };
}
