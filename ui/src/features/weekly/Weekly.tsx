import { useState } from "react";
import { EmptyState } from "../../components/States";
import { COLOR, DESIGN, gbp } from "../../lib/format";
import type { Week } from "../../lib/types";
import styles from "./Weekly.module.css";

const W = 760;
const H = 260;
const P = { l: 56, r: 16, t: 16, b: 32 };
const SERIES = ["status_quo", "naive_ml", "accelerator"] as const;

export function Weekly({ rows, marks }: { rows: Week[]; marks: { week: number; label: string }[] }) {
  const [hover, setHover] = useState<number | null>(null);
  if (!rows.length) return <EmptyState title="No weekly results">The snapshot has no weekly breakdown.</EmptyState>;
  const max = Math.ceil(Math.max(...rows.flatMap((r) => SERIES.map((s) => r[s]))) / 250) * 250 || 250;
  const x = (i: number) => P.l + (i / Math.max(rows.length - 1, 1)) * (W - P.l - P.r);
  const y = (v: number) => H - P.b - (v / max) * (H - P.t - P.b);
  return (
    <figure className={styles.fig}>
      <figcaption>Cost per store per week, all retailers</figcaption>
      <ul className={styles.legend} aria-hidden="true">
        {SERIES.map((s) => (
          <li key={s}>
            <span style={{ background: COLOR[s] }} />
            {DESIGN[s]}
          </li>
        ))}
      </ul>
      <div className={styles.chart}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Cost per store per week for the buyer's rule, the proof of concept and the accelerator" onMouseLeave={() => setHover(null)}>
          {[0, max / 2, max].map((t) => (
            <g key={t}>
              <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} className={styles.grid} />
              <text x={P.l - 8} y={y(t) + 4} textAnchor="end" className={styles.tick}>
                {gbp(t)}
              </text>
            </g>
          ))}
          {marks.map((m, i) => (
            <g key={m.label}>
              <line x1={x(m.week - 1)} x2={x(m.week - 1)} y1={P.t} y2={H - P.b} className={styles.mark} />
              <text x={x(m.week - 1) + 4} y={P.t + 10 + i * 14} className={styles.markLabel}>
                {m.label}
              </text>
            </g>
          ))}
          {rows.map((r, i) => (
            <text key={r.week} x={x(i)} y={H - 10} textAnchor="middle" className={styles.tick}>
              {r.week}
            </text>
          ))}
          {SERIES.map((s) => (
            <polyline key={s} points={rows.map((r, i) => `${x(i)},${y(r[s])}`).join(" ")} fill="none" stroke={COLOR[s]} strokeWidth={2} strokeLinejoin="round" />
          ))}
          {rows.map((_, i) => (
            <rect key={`h${i}`} x={x(i) - (W - P.l - P.r) / rows.length / 2} y={P.t} width={(W - P.l - P.r) / rows.length} height={H - P.t - P.b} fill="transparent" onMouseEnter={() => setHover(i)} />
          ))}
          {hover !== null ? <line x1={x(hover)} x2={x(hover)} y1={P.t} y2={H - P.b} className={styles.cross} /> : null}
          {hover !== null
            ? SERIES.map((s) => <circle key={s} cx={x(hover)} cy={y(rows[hover]![s])} r={4.5} fill={COLOR[s]} stroke="var(--surface)" strokeWidth={2} />)
            : null}
        </svg>
        {hover !== null ? (
          <div className={styles.tip} style={{ left: `${(x(hover) / W) * 100}%` }} role="status">
            <strong>Week {rows[hover]!.week}</strong>
            {SERIES.map((s) => (
              <span key={s}>
                {DESIGN[s]}: {gbp(rows[hover]![s])}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </figure>
  );
}
