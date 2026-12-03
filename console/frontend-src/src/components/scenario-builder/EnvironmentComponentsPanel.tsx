import { useState } from "react";
import { ArrowRight, Link2, Pencil, Plus, Trash2, X } from "@/components/ui/icons";
import { api } from "../../api/client";
import { Button } from "../ui/button";
import { confirm } from "../ui/confirm";
import { Input, Select, Textarea } from "../ui/input";
import { toast } from "../ui/sonner";
import type { Asset, AssetLink } from "./ScenarioRouteGraph";

type AssetType = "external" | "web" | "api" | "service" | "database" | "mobile-device" | "mobile-application" | "other";
type AssetForm = { id: string; name: string; asset_type: AssetType; address: string; description: string };
type LinkForm = { id: string; from_asset_id: string; to_asset_id: string; label: string };
const emptyAsset = (): AssetForm => ({ id: "", name: "", asset_type: "web", address: "", description: "" });
const emptyLink = (): LinkForm => ({ id: "", from_asset_id: "", to_asset_id: "", label: "" });
const assetTypes: { value: AssetType; label: string }[] = [
  { value: "external", label: "외부 사용자·클라이언트" }, { value: "web", label: "웹" },
  { value: "api", label: "API" }, { value: "service", label: "내부 서비스" },
  { value: "database", label: "데이터베이스" }, { value: "mobile-device", label: "Android 기기" },
  { value: "mobile-application", label: "Android 앱" }, { value: "other", label: "기타" },
];

export function EnvironmentComponentsPanel({ environmentId, assets, links, protectedAssetIds, onUpdated }: {
  environmentId: string; assets: Asset[]; links: AssetLink[]; protectedAssetIds: Set<string>; onUpdated: () => Promise<void>;
}) {
  const [tab, setTab] = useState<"assets" | "links">("assets");
  const [assetForm, setAssetForm] = useState<AssetForm>(emptyAsset);
  const [linkForm, setLinkForm] = useState<LinkForm>(emptyLink);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const nameOf = (id: string) => assets.find((asset) => asset.id === id)?.name || id;
  const failure = (reason: unknown) => {
    const message = reason instanceof Error ? reason.message : "저장하지 못했습니다.";
    setError(message.includes("asset is referenced by a saved scenario draft")
      ? "저장된 시나리오가 이 구성 요소를 사용합니다. 해당 시나리오에서 먼저 제거한 뒤 삭제하세요."
      : message);
  };

  const saveAsset = async () => {
    if (!assetForm.name.trim()) { setError("구성 요소 이름을 입력하세요."); return; }
    setBusy(true); setError("");
    const body = { ...assetForm, id: assetForm.id || `asset-${crypto.randomUUID()}`, name: assetForm.name.trim(), address: assetForm.address.trim() || null, description: assetForm.description.trim() || null };
    try {
      if (assetForm.id) await api.updateEnvironmentAsset(environmentId, assetForm.id, body);
      else await api.createEnvironmentAsset(environmentId, body);
      await onUpdated(); setAssetForm(emptyAsset()); toast.success("환경 구성 요소를 저장했습니다.");
    } catch (reason) { failure(reason); } finally { setBusy(false); }
  };
  const removeAsset = async (asset: Asset) => {
    if (protectedAssetIds.has(asset.id)) { setError("현재 편집 중인 루트에서 이 구성 요소를 사용합니다. 루트에서 먼저 제거하세요."); return; }
    if (!(await confirm({ title: `${asset.name} 구성 요소를 삭제할까요?`, description: "이 자산과 연결된 시스템 연결도 삭제됩니다. 저장된 시나리오가 참조하는 자산은 삭제할 수 없습니다.", confirmLabel: "삭제", destructive: true }))) return;
    setBusy(true); setError("");
    try { await api.deleteEnvironmentAsset(environmentId, asset.id); await onUpdated(); if (assetForm.id === asset.id) setAssetForm(emptyAsset()); toast.success("구성 요소를 삭제했습니다."); }
    catch (reason) { failure(reason); } finally { setBusy(false); }
  };
  const saveLink = async () => {
    if (!linkForm.from_asset_id || !linkForm.to_asset_id || linkForm.from_asset_id === linkForm.to_asset_id) { setError("서로 다른 두 구성 요소를 선택하세요."); return; }
    if (!linkForm.label.trim()) { setError("연결 설명을 입력하세요."); return; }
    setBusy(true); setError("");
    const body = { ...linkForm, id: linkForm.id || `link-${crypto.randomUUID()}`, label: linkForm.label.trim() };
    try {
      if (linkForm.id) await api.updateEnvironmentAssetLink(environmentId, linkForm.id, body);
      else await api.createEnvironmentAssetLink(environmentId, body);
      await onUpdated(); setLinkForm(emptyLink()); toast.success("시스템 연결을 저장했습니다.");
    } catch (reason) { failure(reason); } finally { setBusy(false); }
  };
  const removeLink = async (link: AssetLink) => {
    if (!(await confirm({ title: "시스템 연결을 삭제할까요?", description: `${nameOf(link.from_asset_id)} → ${nameOf(link.to_asset_id)} 연결을 환경 구성도에서 지웁니다.`, confirmLabel: "삭제", destructive: true }))) return;
    setBusy(true); setError("");
    try { await api.deleteEnvironmentAssetLink(environmentId, link.id); await onUpdated(); if (linkForm.id === link.id) setLinkForm(emptyLink()); toast.success("시스템 연결을 삭제했습니다."); }
    catch (reason) { failure(reason); } finally { setBusy(false); }
  };

  return <div className="min-w-0" aria-label="환경 구성 요소 관리">
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><div><h3 className="m-0 text-sm font-semibold">환경 구성 편집</h3><p className="mt-1 text-xs text-muted-foreground">구성 요소를 등록하고 시스템 간 연결을 지정하세요. 이 환경의 모든 시나리오에서 같은 구성도를 사용합니다.</p></div><div className="flex gap-1 rounded-lg bg-muted p-1"><Button size="sm" variant={tab === "assets" ? "secondary" : "ghost"} aria-pressed={tab === "assets"} onClick={() => { setTab("assets"); setError(""); }}>구성 요소 {assets.length}</Button><Button size="sm" variant={tab === "links" ? "secondary" : "ghost"} aria-pressed={tab === "links"} onClick={() => { setTab("links"); setError(""); }}>시스템 연결 {links.length}</Button></div></div>
    <p className="mb-3 text-xs text-muted-foreground">현재 루트나 저장된 시나리오에서 사용 중인 구성 요소는 참조를 제거한 뒤 삭제할 수 있습니다.</p>
    {error && <div role="alert" className="mb-3 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">{error}</div>}
    {tab === "assets" ? <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="space-y-2">{assets.map((asset) => <div key={asset.id} className="flex items-start gap-3 rounded-lg border px-3 py-2.5"><span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary"><Plus className="size-4" /></span><div className="min-w-0 flex-1"><div className="truncate text-sm font-medium">{asset.name}</div><div className="truncate text-xs text-muted-foreground">{assetTypes.find((type) => type.value === asset.asset_type)?.label || asset.asset_type}{asset.address ? ` · ${asset.address}` : ""}</div>{asset.description && <p className="m-0 mt-1 text-xs text-muted-foreground">{asset.description}</p>}</div><Button variant="ghost" size="icon" aria-label={`${asset.name} 수정`} disabled={busy} onClick={() => { setAssetForm({ id: asset.id, name: asset.name, asset_type: asset.asset_type as AssetType, address: asset.address || "", description: asset.description || "" }); setError(""); }}><Pencil /></Button><Button variant="ghost" size="icon" className="text-destructive" aria-label={`${asset.name} 삭제`} disabled={busy} onClick={() => void removeAsset(asset)}><Trash2 /></Button></div>)}{assets.length === 0 && <div className="rounded-lg border border-dashed px-4 py-8 text-center text-sm text-muted-foreground">구성 요소를 추가하면 위 구성도에 표시됩니다.</div>}</div>
      <div className="space-y-3 rounded-lg border bg-muted/20 p-4"><div className="flex items-center justify-between"><strong className="text-sm">{assetForm.id ? "구성 요소 수정" : "구성 요소 추가"}</strong>{assetForm.id && <Button variant="ghost" size="icon" aria-label="새 구성 요소 입력" onClick={() => setAssetForm(emptyAsset())}><X /></Button>}</div><div><label className="text-xs font-medium" htmlFor="asset-name">이름 *</label><Input id="asset-name" className="mt-1" value={assetForm.name} onChange={(event) => setAssetForm({ ...assetForm, name: event.target.value })} placeholder="예: 주문 API" /></div><div><label className="text-xs font-medium" htmlFor="asset-type">유형 *</label><Select id="asset-type" className="mt-1" value={assetForm.asset_type} onChange={(event) => setAssetForm({ ...assetForm, asset_type: event.target.value as AssetType })}>{assetTypes.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}</Select></div><div><label className="text-xs font-medium" htmlFor="asset-address">{assetForm.asset_type === "mobile-device" ? "안전한 Android 기기 참조" : assetForm.asset_type === "mobile-application" ? "Android 패키지명" : "주소 (선택)"}</label><Input id="asset-address" className="mt-1" value={assetForm.address} onChange={(event) => setAssetForm({ ...assetForm, address: event.target.value })} placeholder={assetForm.asset_type === "mobile-device" ? "android-…" : assetForm.asset_type === "mobile-application" ? "com.example.app" : "https://api.example.com 또는 내부 호스트"} /></div><div><label className="text-xs font-medium" htmlFor="asset-description">설명 (선택)</label><Textarea id="asset-description" className="mt-1" value={assetForm.description} onChange={(event) => setAssetForm({ ...assetForm, description: event.target.value })} placeholder="이 구성 요소의 역할" /></div><Button disabled={busy || !assetForm.name.trim()} onClick={() => void saveAsset()}>{assetForm.id ? <Pencil /> : <Plus />}{assetForm.id ? "변경 저장" : "구성 요소 추가"}</Button></div>
    </div> : <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="space-y-2">{links.map((link) => <div key={link.id} className="flex items-center gap-2 rounded-lg border px-3 py-2.5"><Link2 className="size-4 shrink-0 text-primary" /><div className="min-w-0 flex-1"><div className="flex items-center gap-1 truncate text-sm font-medium">{nameOf(link.from_asset_id)} <ArrowRight className="size-3 shrink-0" /> {nameOf(link.to_asset_id)}</div><div className="truncate text-xs text-muted-foreground">{link.label}</div></div><Button variant="ghost" size="icon" aria-label={`${link.label} 연결 수정`} disabled={busy} onClick={() => { setLinkForm({ id: link.id, from_asset_id: link.from_asset_id, to_asset_id: link.to_asset_id, label: link.label }); setError(""); }}><Pencil /></Button><Button variant="ghost" size="icon" className="text-destructive" aria-label={`${link.label} 연결 삭제`} disabled={busy} onClick={() => void removeLink(link)}><Trash2 /></Button></div>)}{links.length === 0 && <div className="rounded-lg border border-dashed px-4 py-8 text-center text-sm text-muted-foreground">두 구성 요소를 연결하면 위 구성도에 화살표가 표시됩니다.</div>}</div>
      <div className="space-y-3 rounded-lg border bg-muted/20 p-4"><div className="flex items-center justify-between"><strong className="text-sm">{linkForm.id ? "시스템 연결 수정" : "시스템 연결 추가"}</strong>{linkForm.id && <Button variant="ghost" size="icon" aria-label="새 연결 입력" onClick={() => setLinkForm(emptyLink())}><X /></Button>}</div><div><label className="text-xs font-medium" htmlFor="link-source">출발 구성 요소 *</label><Select id="link-source" className="mt-1" value={linkForm.from_asset_id} onChange={(event) => setLinkForm({ ...linkForm, from_asset_id: event.target.value })}><option value="">선택하세요</option>{assets.map((asset) => <option key={asset.id} value={asset.id}>{asset.name}</option>)}</Select></div><div><label className="text-xs font-medium" htmlFor="link-target">도착 구성 요소 *</label><Select id="link-target" className="mt-1" value={linkForm.to_asset_id} onChange={(event) => setLinkForm({ ...linkForm, to_asset_id: event.target.value })}><option value="">선택하세요</option>{assets.map((asset) => <option key={asset.id} value={asset.id}>{asset.name}</option>)}</Select></div><div><label className="text-xs font-medium" htmlFor="link-label">연결 설명 *</label><Input id="link-label" className="mt-1" value={linkForm.label} onChange={(event) => setLinkForm({ ...linkForm, label: event.target.value })} placeholder="예: 주문 조회 요청" /></div><Button disabled={busy || !linkForm.from_asset_id || !linkForm.to_asset_id || !linkForm.label.trim()} onClick={() => void saveLink()}>{linkForm.id ? <Pencil /> : <Plus />}{linkForm.id ? "변경 저장" : "시스템 연결 추가"}</Button></div>
    </div>}
  </div>;
}
