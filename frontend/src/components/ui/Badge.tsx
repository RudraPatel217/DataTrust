import React from "react";

type Tone = "neutral" | "info" | "success" | "warning" | "error";

const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-slate-800/80 text-slate-300 border-slate-700/70",
  info: "bg-blue-500/10 text-blue-300 border-blue-500/25",
  success: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  warning: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  error: "bg-rose-500/10 text-rose-300 border-rose-500/25",
};

export function Badge({
  children,
  tone = "neutral",
}: {
  children: React.ReactNode;
  tone?: Tone;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium tabular-nums ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}
