import type { ResearchQuestionResponse } from "../types/clinical";

interface CohortFunnelChartProps {
  funnel: ResearchQuestionResponse["cohort_funnel"];
}

export function CohortFunnelChart({ funnel }: CohortFunnelChartProps) {
  const steps = [
    { label: "All Patients", short: "Population", val: Number(funnel.total_clean_patients) || 0, color: "#d7cce9" },
    { label: "T2 Diabetes", short: "SNOMED 44054006", val: Number(funnel.type2_diabetes_patients) || 0, color: "#a9dec8" },
    { label: "Metformin ≥18", short: "Adult Starters", val: Number(funnel.adult_18plus_at_first_metformin) || 0, color: "#62b6c4" },
    { label: "HbA1c > 5.7%", short: "Target Cohort", val: Number(funnel.answer_patient_count) || 0, color: "#0d7a8e" },
  ];

  const maxV = Math.max(...steps.map((s) => s.val), 1);
  const W = 540;
  const H = 200;
  const padL = 36;
  const padR = 20;
  const padT = 30;
  const padB = 42;
  const chartH = H - padT - padB;
  const slotW = (W - padL - padR) / steps.length;
  const barW = 52;

  const pts = steps.map((s, i) => {
    const norm = Math.pow(s.val / maxV, 0.42);
    const h = Math.max(18, Math.round(norm * chartH));
    const x = padL + i * slotW + (slotW - barW) / 2;
    const y = padT + chartH - h;
    return { ...s, x, y, h, cx: x + barW / 2 };
  });

  const linePath = pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.cx} ${p.y - 6}`).join(" ");

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" aria-label="Cohort inclusion funnel chart">
      {[0, 0.33, 0.66, 1].map((f) => {
        const gy = padT + chartH * (1 - f);
        return (
          <line
            key={f}
            x1={padL}
            y1={gy}
            x2={W - padR}
            y2={gy}
            stroke="#eaeef4"
            strokeDasharray="3 3"
          />
        );
      })}

      {pts.map((p) => (
        <g key={p.label}>
          <rect x={p.x} y={p.y} width={barW} height={p.h} rx="7" fill={p.color} />
          <text
            x={p.cx}
            y={p.y - 16}
            textAnchor="middle"
            fontSize="12"
            fontWeight="700"
            fill="#111827"
            fontFamily="JetBrains Mono, monospace"
          >
            {p.val.toLocaleString()}
          </text>
          <text x={p.cx} y={H - 20} textAnchor="middle" fontSize="11.5" fontWeight="600" fill="#111827">
            {p.label}
          </text>
          <text x={p.cx} y={H - 5} textAnchor="middle" fontSize="10" fill="#8b95a5">
            {p.short}
          </text>
        </g>
      ))}

      <path d={linePath} fill="none" stroke="#0d7a8e" strokeWidth="1.8" strokeOpacity="0.55" />
      {pts.map((p) => (
        <circle
          key={p.label}
          cx={p.cx}
          cy={p.y - 6}
          r="3.5"
          fill="#ffffff"
          stroke="#0d7a8e"
          strokeWidth="2"
        />
      ))}
    </svg>
  );
}
