import type { ReactNode } from "react";

type TagTone = "clinical" | "warn" | "danger" | "neutral";

interface StatusTagProps {
  tone?: TagTone;
  children: ReactNode;
}

const TONE_CLASSES: Record<TagTone, string> = {
  clinical: "bg-[#e6f4f7] border-[#0d7a8e]/20 text-[#0d7a8e]",
  warn: "bg-[#faf5eb] border-[#ebd8b7] text-[#9a5b13]",
  danger: "bg-[#fdf2f2] border-[#efcaca] text-[#b94a48] font-semibold",
  neutral: "bg-[#f8fafc] border-[#eaeef4] text-[#5b6574]",
};

export function StatusTag({ tone = "clinical", children }: StatusTagProps) {
  return (
    <span
      className={`inline-flex items-center rounded-[5px] border px-2 py-[3px] font-mono text-[11px] font-medium tracking-[-0.01em] whitespace-nowrap ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}
