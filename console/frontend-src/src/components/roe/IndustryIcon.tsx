import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Building, Factory, Gamepad, Hospital, Landmark, Plane, School, ShoppingCart, Smartphone, Tag, Truck, Zap } from "@/components/ui/icons";
import { industryKey, type IndustryKey } from "./industry";

const ICON: Record<IndustryKey, typeof Tag> = {
  commerce: ShoppingCart, finance: Landmark, manufacturing: Factory, health: Hospital, public: Building, education: School,
  travel: Plane, logistics: Truck, game: Gamepad, telecom: Smartphone, energy: Zap, other: Tag,
};

/** The line icon of an industry, in the colour of the text beside it. An industry nobody has taught it gets the tag. */
export function IndustryIcon({ name, className }: { name?: string | null; className?: string }) {
  const Icon = ICON[industryKey(name)];
  return <Icon className={cn("size-4 shrink-0 text-muted-foreground", className)} aria-hidden title={name ? t(name) : undefined} />;
}

/** The icon and the name, as the table and the preview write an industry. */
export function Industry({ name, className }: { name?: string | null; className?: string }) {
  return <span className={cn("flex min-w-0 items-center gap-1.5", className)}><IndustryIcon name={name} /><span className="truncate">{name ? t(name) : "—"}</span></span>;
}
