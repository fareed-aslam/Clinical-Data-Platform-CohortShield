import type { HealthResponse } from "../types/clinical";

interface RecordsDonutChartProps {
  tableCounts: HealthResponse["table_counts"];
}

function formatCompactCount(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 10_000) return `${(n / 1_000).toFixed(1)}K`;
  return n.toLocaleString();
}

export function RecordsDonutChart({ tableCounts }: RecordsDonutChartProps) {
  const totalRejected = Object.values(tableCounts).reduce((s, x) => s + x.rejected_rows, 0);

  const slices = [
    { name: "Observations", val: tableCounts.observations.clean_rows, color: "#a9dec8" },
    { name: "Medications", val: tableCounts.medications.clean_rows, color: "#f3c8a4" },
    { name: "Conditions", val: tableCounts.conditions.clean_rows, color: "#0d7a8e" },
    {
      name: "Patients & Quarantined",
      val: tableCounts.patients.clean_rows + totalRejected,
      color: "#d7cce9",
    },
  ];

  const total = slices.reduce((sum, s) => sum + s.val, 0) || 1;
  const r = 64;
  const cx = 86;
  const cy = 86;
  const circ = 2 * Math.PI * r;

  let offset = 0;
  const arcs = slices.map((s) => {
    const frac = s.val / total;
    const dash = Math.max(8, frac * circ - 4);
    const currentOffset = offset;
    offset += frac * circ;
    return { ...s, dash, offset: currentOffset };
  });

  return (
    <div className="flex flex-col items-center gap-4">
      <svg width="172" height="172" viewBox="0 0 172 172" aria-label="Records distribution donut">
        {arcs.map((a) => (
          <circle
            key={a.name}
            cx={cx}
            cy={cy}
            r={r}
            fill="none"
            stroke={a.color}
            strokeWidth="22"
            strokeDasharray={`${a.dash} ${circ}`}
            strokeDashoffset={-a.offset}
            transform={`rotate(-90 ${cx} ${cy})`}
          />
        ))}
        <text x={cx} y={cy - 4} textAnchor="middle" fontSize="20" fontWeight="700" fill="#111827">
          {formatCompactCount(total)}
        </text>
        <text x={cx} y={cy + 14} textAnchor="middle" fontSize="11" fill="#8b95a5">
          Total Records
        </text>
      </svg>

      <div className="grid w-full grid-cols-2 gap-x-4 gap-y-2.5">
        {slices.map((s) => (
          <div key={s.name} className="flex items-center justify-between text-[12px] text-[#5b6574]">
            <span className="flex items-center gap-1.5">
              <span
                className="h-2.5 w-2.5 shrink-0 rounded-[3px]"
                style={{ backgroundColor: s.color }}
              />
              {s.name}
            </span>
            <span className="font-mono text-[11.5px] font-semibold text-[#111827]">
              {((s.val / total) * 100).toFixed(1)}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
