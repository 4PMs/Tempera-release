// Source: Magic UI DotPattern (MIT, https://github.com/magicuidesign/magicui), the static form: a field of dots in an SVG pattern, coloured by the text colour.
import { useId } from "react";
import { cn } from "@/lib/utils";

export function DotPattern({ width = 16, height = 16, x = 0, y = 0, cx = 1, cy = 1, cr = 1, className, ...props }: React.SVGProps<SVGSVGElement> & { width?: number; height?: number; x?: number; y?: number; cx?: number; cy?: number; cr?: number }) {
  const id = useId();
  return (
    <svg aria-hidden="true" className={cn("pointer-events-none absolute inset-0 h-full w-full text-muted-foreground", className)} {...props}>
      <defs>
        <pattern id={id} width={width} height={height} patternUnits="userSpaceOnUse" patternContentUnits="userSpaceOnUse" x={x} y={y}>
          <circle cx={cx} cy={cy} r={cr} fill="currentColor" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" strokeWidth={0} fill={`url(#${id})`} />
    </svg>
  );
}
