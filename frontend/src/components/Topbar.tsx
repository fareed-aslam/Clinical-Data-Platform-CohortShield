import type { ViewId } from "../types/clinical";

const TITLES: Record<ViewId, string> = {
  overview: "Clinical Overview",
  query: "Cohort Query Studio",
  attacks: "Safety Tests",
  reports: "Data Reports & Lineage",
  audit: "Privacy Audit Trail",
};

interface TopbarProps {
  activeView: ViewId;
  kThreshold: number;
}

export function Topbar({ activeView, kThreshold }: TopbarProps) {
  return (
    <header className="sticky top-0 z-10 flex h-[56px] items-center justify-between border-b border-[#eaeef4] bg-white px-8 max-md:px-4">
      <div className="flex items-center gap-2 text-[13px] text-[#8b95a5]">
        <span>Work Area</span>
        <span>/</span>
        <strong className="font-semibold text-[#111827]">{TITLES[activeView]}</strong>
      </div>

      <div className="flex items-center gap-4 text-[12.5px]">
        <span className="font-mono text-[11.5px] text-[#8b95a5] max-sm:hidden">
          Coherent Synthetic Dataset &middot; k &ge; {kThreshold}
        </span>
        <a
          href="/docs"
          target="_blank"
          rel="noreferrer"
          className="font-medium text-[#5b6574] transition-colors hover:text-[#0d7a8e]"
        >
          OpenAPI Docs
        </a>
      </div>
    </header>
  );
}
