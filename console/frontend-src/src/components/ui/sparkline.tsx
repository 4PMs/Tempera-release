"use client";

import * as React from "react";
import {
  Area,
  AreaChart,
  Line,
  LineChart,
  ResponsiveContainer,
} from "recharts";
import { cn } from "@/lib/utils";

export interface SparklineProps extends React.ComponentProps<"div"> {
  data: number[];
  variant?: "area" | "line";
  color?: string;
  strokeWidth?: number;
  animate?: boolean;
}

function Sparkline({
  data,
  variant = "area",
  color = "var(--primary)",
  strokeWidth = 1.5,
  animate = true,
  className,
  ...props
}: SparklineProps) {
  const points = data.map((v, i) => ({ i, v }));

  return (
    <div
      aria-hidden
      className={cn("h-10 w-full", className)}
      {...props}
    >
      <ResponsiveContainer width="100%" height="100%">
        {variant === "line" ? (
          <LineChart data={points}>
            <Line
              type="monotone"
              dataKey="v"
              stroke={color}
              strokeWidth={strokeWidth}
              dot={false}
              isAnimationActive={animate}
            />
          </LineChart>
        ) : (
          <AreaChart data={points}>
            <defs>
              <linearGradient id={`sg-${color.replace(/[^a-z0-9]/gi, "")}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor={color} stopOpacity={0.3} />
                <stop offset="95%" stopColor={color} stopOpacity={0} />
              </linearGradient>
            </defs>
            <Area
              type="monotone"
              dataKey="v"
              stroke={color}
              strokeWidth={strokeWidth}
              fill={`url(#sg-${color.replace(/[^a-z0-9]/gi, "")})`}
              dot={false}
              isAnimationActive={animate}
            />
          </AreaChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}

export { Sparkline };
