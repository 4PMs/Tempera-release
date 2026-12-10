import { useRef, useState } from "react";
import type { DateRange } from "react-day-picker";
import { enUS, ko } from "react-day-picker/locale";
import { getLang, t } from "@/i18n";
import { Clock3 } from "@/components/ui/icons";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Input } from "@/components/ui/input";
import { Button as KitButton, Dropdown, Menu, Modal } from "@/components/ui/kit";
import { getTimezone } from "@/app/useTheme";
import { formatCompactTime } from "@/utils/format";
import { absoluteBounds, absoluteRange, fromWallTime, setTimeRange, useTimeRange, wallTime, type Preset, type TimeRange } from "@/lib/timeRange";

const PRESET_LABEL: Record<Preset, string> = { "15m": "최근 15분", "1h": "최근 1시간", "4h": "최근 4시간", "24h": "최근 24시간", "7d": "최근 7일", "30d": "최근 30일", all: "전체 기간" };
const PRESETS = Object.keys(PRESET_LABEL) as Preset[];

const pad = (n: number) => String(n).padStart(2, "0");
const clock = (ms: number, zone: string) => { const w = wallTime(ms, zone); return `${pad(w.hour)}:${pad(w.minute)}:${pad(w.second)}`; };
/** A calendar day as a local Date at noon, so the day cannot slip when the browser's own zone differs from the console's. */
const dayOf = (ms: number, zone: string) => { const w = wallTime(ms, zone); return new Date(w.year, w.month - 1, w.day, 12); };
const parseClock = (value: string) => { const [hour = 0, minute = 0, second = 0] = value.split(":").map(Number); return { hour, minute, second }; };

export function rangeLabel(range: TimeRange): string {
  const bounds = absoluteBounds(range);
  if (!bounds) return t(PRESET_LABEL[range as Preset]);
  return `${formatCompactTime(new Date(bounds.from).toISOString())} → ${formatCompactTime(new Date(bounds.to).toISOString())}`;
}

/** The shadcn range calendar with a time field under each end (their "date and time picker" pattern), to the second. */
function AbsolutePicker({ range, close }: { range: TimeRange; close: () => void }) {
  const zone = getTimezone();
  const bounds = absoluteBounds(range) ?? { from: Date.now() - 60 * 60 * 1000, to: Date.now() };
  const [days, setDays] = useState<DateRange | undefined>({ from: dayOf(bounds.from, zone), to: dayOf(bounds.to, zone) });
  const [from, setFrom] = useState(clock(bounds.from, zone));
  const [to, setTo] = useState(clock(bounds.to, zone));

  const at = (day: Date | undefined, time: string) => (day && time ? fromWallTime({ year: day.getFullYear(), month: day.getMonth() + 1, day: day.getDate(), ...parseClock(time) }, zone) : undefined);
  const start = at(days?.from, from);
  const end = at(days?.to ?? days?.from, to);
  const valid = start != null && end != null && end >= start;

  return (
    <div className="flex flex-col">
      <Calendar mode="range" selected={days} onSelect={setDays} defaultMonth={days?.from} weekStartsOn={1} locale={getLang() === "ko" ? ko : enUS} className="p-2" />
      <div className="grid grid-cols-2 gap-3 px-3 pb-2">
        {([["시작", from, setFrom], ["끝", to, setTo]] as const).map(([label, value, set]) => (
          <label key={label} className="flex flex-col gap-1.5 text-xs text-muted-foreground">
            {t(label)}
            <Input type="time" step="1" value={value} onChange={(event) => set(event.target.value)} className="appearance-none bg-background font-mono tabular-nums [&::-webkit-calendar-picker-indicator]:hidden [&::-webkit-calendar-picker-indicator]:appearance-none" />
          </label>
        ))}
      </div>
      <div className="flex items-center gap-2 border-t border-border px-3 pb-3 pt-3">
        <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{valid ? rangeLabel(absoluteRange(start, end)) : t(days?.from ? "끝이 시작보다 빠릅니다" : "날짜를 고르세요")} · {zone}</span>
        <Button type="button" size="sm" disabled={!valid} onClick={() => { setTimeRange(absoluteRange(start!, end!)); close(); }}>{t("적용")}</Button>
      </div>
    </div>
  );
}

/** The console-wide time range, in the header so it reads as applying to every page below it: a presets menu, with an absolute range in a modal. */
export function TimeRangeControl() {
  const range = useTimeRange();
  const [custom, setCustom] = useState(false);
  const returnFocus = useRef<null>(null);
  return (
    <>
      <Dropdown toggle={<KitButton appearance="subtle" isMenu aria-label={t("시간 범위")} className="h-9 md:h-[30px]" label={<span className="inline-flex items-center gap-2"><Clock3 className="size-4 sm:hidden" aria-hidden /><span className="max-sm:hidden">{rangeLabel(range)}</span></span>} />}>
        <Menu style={{ minWidth: 200 }}>
          <Menu.Heading>{t("빠른 선택")}</Menu.Heading>
          {PRESETS.map((preset) => <Menu.Item key={preset} active={range === preset} onClick={() => setTimeRange(preset)}>{t(PRESET_LABEL[preset])}</Menu.Item>)}
          <Menu.Divider />
          <Menu.Item active={absoluteBounds(range) != null} onClick={() => setCustom(true)}>{t("기간 직접 지정")}</Menu.Item>
        </Menu>
      </Dropdown>
      <Modal open={custom} returnFocus={returnFocus} onRequestClose={() => setCustom(false)} style={{ width: 360 }}>
        <Modal.Header title={t("기간 직접 지정")} onRequestClose={() => setCustom(false)} />
        <Modal.Body><AbsolutePicker range={range} close={() => setCustom(false)} /></Modal.Body>
      </Modal>
    </>
  );
}
