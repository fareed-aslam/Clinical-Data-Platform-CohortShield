import {
  BarChart3,
  ChevronRight,
  FileText,
  Home,
  ListChecks,
  Search,
  ShieldCheck,
} from "lucide-react";
import type { ViewId } from "../types/clinical";

interface SidebarProps {
  activeView: ViewId;
  auditCount: number;
  onSelect: (view: ViewId) => void;
}

export function Sidebar({ activeView, auditCount, onSelect }: SidebarProps) {
  const primaryNav: { id: ViewId; label: string; icon: typeof Home; meta?: string }[] = [
    { id: "overview", label: "Overview", icon: Home },
    { id: "query", label: "Cohort Query", icon: Search },
    { id: "attacks", label: "Safety Tests", icon: ShieldCheck, meta: "6" },
    { id: "reports", label: "Data Reports", icon: BarChart3 },
  ];

  return (
    <aside className="fixed inset-y-0 left-0 z-20 flex w-[212px] flex-col border-r border-[#eaeef4] bg-white max-md:static max-md:w-full max-md:border-r-0 max-md:border-b">
      <div className="flex h-[56px] items-center border-b border-[#eaeef4] px-5">
        <button
          type="button"
          onClick={() => onSelect("overview")}
          className="inline-flex cursor-pointer items-center gap-2 text-[18px] font-bold tracking-[-0.03em] text-[#0d7a8e]"
        >
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M12 2.5L4.5 5.6V11.8C4.5 16.9 7.7 21 12 22.5C16.3 21 19.5 16.9 19.5 11.8V5.6L12 2.5Z"
              fill="#e6f4f7"
              stroke="#0d7a8e"
              strokeWidth="1.8"
              strokeLinejoin="round"
            />
            <path
              d="M12 8.5V15.5M8.5 12H15.5"
              stroke="#0d7a8e"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
          CohortShield
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-3.5">
        <div className="flex flex-col gap-1">
          {primaryNav.map((item) => {
            const Icon = item.icon;
            const active = activeView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelect(item.id)}
                className={`flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
                  active
                    ? "bg-[#e6f4f7] font-semibold text-[#0d7a8e]"
                    : "font-medium text-[#5b6574] hover:bg-[#f8fafc] hover:text-[#111827]"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" strokeWidth={1.8} />
                <span>{item.label}</span>
                {item.meta && (
                  <span
                    className={`ml-auto font-mono text-[11px] ${
                      active ? "text-[#0d7a8e]" : "text-[#8b95a5]"
                    }`}
                  >
                    {item.meta}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="my-3.5 h-px bg-[#eaeef4]" />

        <div className="flex flex-col gap-1">
          <button
            type="button"
            onClick={() => onSelect("audit")}
            className={`flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
              activeView === "audit"
                ? "bg-[#e6f4f7] font-semibold text-[#0d7a8e]"
                : "font-medium text-[#5b6574] hover:bg-[#f8fafc] hover:text-[#111827]"
            }`}
          >
            <FileText className="h-4 w-4 shrink-0" strokeWidth={1.8} />
            <span>Audit Trail</span>
            <span
              className={`ml-auto font-mono text-[11px] ${
                activeView === "audit" ? "text-[#0d7a8e]" : "text-[#8b95a5]"
              }`}
            >
              {auditCount}
            </span>
          </button>

          <a
            href="/docs"
            target="_blank"
            rel="noreferrer"
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium text-[#5b6574] transition-colors hover:bg-[#f8fafc] hover:text-[#111827]"
          >
            <ListChecks className="h-4 w-4 shrink-0" strokeWidth={1.8} />
            <span>API Reference</span>
            <ChevronRight className="ml-auto h-3.5 w-3.5 text-[#8b95a5]" />
          </a>
        </div>
      </nav>
    </aside>
  );
}
