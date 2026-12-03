// Adapted from Magic UI MagicCard (MIT, https://github.com/magicuidesign/magicui), the gradient mode: a soft spotlight follows the pointer over the card. Without next-themes: the colour is passed in.
import { motion, useMotionTemplate, useMotionValue } from "motion/react";
import { cn } from "@/lib/utils";

export function MagicCard({ children, className, gradientSize = 180, gradientColor = "var(--primary)", gradientOpacity = 0.14 }: { children?: React.ReactNode; className?: string; gradientSize?: number; gradientColor?: string; gradientOpacity?: number }) {
  const mouseX = useMotionValue(-gradientSize);
  const mouseY = useMotionValue(-gradientSize);
  const spotlight = useMotionTemplate`radial-gradient(${gradientSize}px circle at ${mouseX}px ${mouseY}px, color-mix(in srgb, ${gradientColor} ${gradientOpacity * 100}%, transparent), transparent 100%)`;
  return (
    <div
      className={cn("group relative overflow-hidden rounded-xl border border-border bg-card", className)}
      onPointerMove={(event) => { const rect = event.currentTarget.getBoundingClientRect(); mouseX.set(event.clientX - rect.left); mouseY.set(event.clientY - rect.top); }}
      onPointerLeave={() => { mouseX.set(-gradientSize); mouseY.set(-gradientSize); }}
    >
      <motion.div aria-hidden className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover:opacity-100" style={{ background: spotlight }} />
      <div className="relative">{children}</div>
    </div>
  );
}
