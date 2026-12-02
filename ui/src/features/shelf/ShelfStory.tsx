import { motion } from "framer-motion";
import { useId, useMemo, useState } from "react";
import { EmptyState } from "../../components/States";
import { units } from "../../lib/format";
import type { Client, Story } from "../../lib/types";
import styles from "./ShelfStory.module.css";

type Mode = "status_quo" | "accelerator";
const MODE_LABEL: Record<Mode, string> = { status_quo: "Buyer's rule", accelerator: "Accelerator" };

const W = 1080;
const TOP = 12;
const BASE = 196;
const H = 250;
const LEFT = 36;

function Strip({ story, mode }: { story: Story; mode: Mode }) {
  const run = story[mode];
  const n = story.demand.length;
  const col = (W - LEFT) / n;
  const raw = Math.max(...story.demand, ...story.status_quo.sales, ...story.accelerator.sales, 1);
  const step = raw > 200 ? 50 : raw > 40 ? 10 : 5;
  const max = Math.ceil(raw / step) * step;
  const y = (v: number) => BASE - (v / max) * (BASE - TOP);
  const [hover, setHover] = useState<number | null>(null);
  const wasteMax = Math.max(...story.status_quo.waste, ...story.accelerator.waste, 1);
  const label = `${MODE_LABEL[mode]}: ${units(run.lost.reduce((a, b) => a + b, 0))} units turned away and ${units(
    run.waste.reduce((a, b) => a + b, 0),
  )} thrown away over ${n} days`;
  const ticks = [0, max / 2, max];
  return (
    <div className={styles.stripWrap}>
      <svg viewBox={`0 0 ${W} ${H}`} className={styles.strip} role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={LEFT} x2={W} y1={y(t)} y2={y(t)} className={styles.grid} />
            <text x={LEFT - 6} y={y(t) + 4} textAnchor="end" className={styles.tick}>
              {t}
            </text>
          </g>
        ))}
        {story.promo.map((p, i) =>
          p ? <rect key={`p${i}`} x={LEFT + i * col} y={TOP} width={col} height={BASE - TOP} className={styles.promo} /> : null,
        )}
        {Array.from({ length: Math.ceil(n / 7) }, (_, wk) => (
          <text key={`w${wk}`} x={LEFT + (wk * 7 + 3.5) * col} y={H - 6} textAnchor="middle" className={styles.tick}>
            {`wk ${wk + 1}`}
          </text>
        ))}
        {story.demand.map((d, i) => {
          const x = LEFT + i * col + col * 0.14;
          const bw = col * 0.72;
          const sold = run.sales[i] ?? 0;
          const lost = run.lost[i] ?? 0;
          const waste = run.waste[i] ?? 0;
          const got = (run.received[i] ?? 0) > 0;
          return (
            <g key={i} onMouseEnter={() => setHover(i)}>
              <rect x={LEFT + i * col} y={TOP} width={col} height={H - TOP} fill="transparent" />
              <rect x={x} y={y(d)} width={bw} height={BASE - y(d)} className={styles.demand} />
              <motion.rect
                x={x}
                width={bw}
                className={mode === "accelerator" ? styles.soldFresh : styles.soldBuyer}
                initial={false}
                animate={{ y: y(sold), height: BASE - y(sold) }}
                transition={{ duration: 0.32, ease: [0.2, 0, 0, 1], delay: i * 0.0025 }}
              />
              <motion.rect
                x={x}
                width={bw}
                className={styles.lost}
                initial={false}
                animate={{ y: y(sold + lost), height: (lost / max) * (BASE - TOP) }}
                transition={{ duration: 0.32, ease: [0.2, 0, 0, 1], delay: i * 0.0025 }}
              />
              {waste > 0 ? <circle cx={x + bw / 2} cy={BASE + 14} r={2 + 5 * Math.sqrt(waste / wasteMax)} className={styles.waste} /> : null}
              {got ? <line x1={x + bw / 2} x2={x + bw / 2} y1={BASE + 26} y2={BASE + 32} className={styles.delivery} /> : null}
            </g>
          );
        })}
        <line x1={LEFT} x2={W} y1={BASE} y2={BASE} className={styles.base} />
        {hover !== null ? <rect x={LEFT + hover * col} y={TOP} width={col} height={BASE - TOP} className={styles.hover} /> : null}
      </svg>
      {hover !== null ? (
        <div className={styles.tip} style={{ left: `${((LEFT + (hover + 0.5) * col) / W) * 100}%` }} role="status">
          <strong>{story.dates[hover]}</strong>
          <span>Customers wanted {story.demand[hover]}</span>
          <span>Sold {run.sales[hover]}</span>
          {run.lost[hover] ? <span className={styles.tipLost}>Turned away {run.lost[hover]}</span> : null}
          {run.waste[hover] ? <span className={styles.tipWaste}>Thrown away {run.waste[hover]}</span> : null}
          <span>On shelf at close {run.closing[hover]}</span>
          {story.promo[hover] ? <span>On promotion</span> : null}
        </div>
      ) : null}
    </div>
  );
}

function total(xs: number[]) {
  return xs.reduce((a, b) => a + b, 0);
}

export function ShelfStory({ stories, clients }: { stories: Record<string, Story>; clients: Client[] }) {
  const ids = clients.map((c) => c.client).filter((c) => stories[c]);
  // open on the shelf where the two ways of ordering differ most in customers turned away
  const gap = (id: string) => total(stories[id]!.status_quo.lost) - total(stories[id]!.accelerator.lost);
  const first = [...ids].sort((a, b) => gap(b) - gap(a))[0] ?? "";
  const [active, setActive] = useState(first);
  const [mode, setMode] = useState<Mode>("accelerator");
  const tabsId = useId();
  const story = stories[active];
  const client = clients.find((c) => c.client === active);
  const figures = useMemo(() => {
    if (!story) return null;
    const f = (m: Mode) => ({ lost: total(story[m].lost), waste: total(story[m].waste), shelf: total(story[m].closing) / story[m].closing.length });
    return { status_quo: f("status_quo"), accelerator: f("accelerator") };
  }, [story]);
  if (!ids.length || !story || !client || !figures) {
    return <EmptyState title="No shelves in this snapshot">Run the held-out experiments, then `sda snapshot`.</EmptyState>;
  }
  const other: Mode = mode === "accelerator" ? "status_quo" : "accelerator";
  const now = figures[mode];
  const then = figures[other];
  return (
    <div className={styles.wrap}>
      <div className={styles.controls}>
        <div role="tablist" aria-label="Retailer" className={styles.tabs}>
          {ids.map((id) => {
            const c = clients.find((x) => x.client === id)!;
            return (
              <button
                key={id}
                role="tab"
                id={`${tabsId}-${id}`}
                aria-selected={id === active}
                aria-controls={`${tabsId}-panel`}
                className={styles.tab}
                onClick={() => setActive(id)}
              >
                {c.name}
              </button>
            );
          })}
        </div>
        <div role="radiogroup" aria-label="Who decides the orders" className={styles.toggle}>
          {(["status_quo", "accelerator"] as Mode[]).map((m) => (
            <button key={m} role="radio" aria-checked={mode === m} className={styles.option} data-mode={m} onClick={() => setMode(m)}>
              {MODE_LABEL[m]}
            </button>
          ))}
        </div>
      </div>
      <div role="tabpanel" id={`${tabsId}-panel`} aria-labelledby={`${tabsId}-${active}`} className={styles.panel}>
        <dl className={styles.figures}>
          <div>
            <dt>Customers turned away</dt>
            <dd className={styles.bigLost}>{units(now.lost)}</dd>
            <dd className={styles.vs}>
              {units(then.lost)} with the {MODE_LABEL[other].toLowerCase()}
            </dd>
          </div>
          <div>
            <dt>Units thrown away</dt>
            <dd className={styles.bigWaste}>{units(now.waste)}</dd>
            <dd className={styles.vs}>
              {units(then.waste)} with the {MODE_LABEL[other].toLowerCase()}
            </dd>
          </div>
          <div>
            <dt>Average left on the shelf at close</dt>
            <dd className={styles.big}>{units(now.shelf)}</dd>
            <dd className={styles.vs}>
              {units(then.shelf)} with the {MODE_LABEL[other].toLowerCase()}
            </dd>
          </div>
        </dl>
        <Strip story={story} mode={mode} />
        <ul className={styles.legend} aria-hidden="true">
          <li><span className={styles.kDemand} />What customers wanted</li>
          <li><span className={mode === "accelerator" ? styles.kFresh : styles.kBuyer} />Sold</li>
          <li><span className={styles.kLost} />Turned away</li>
          <li><span className={styles.kWaste} />Thrown away</li>
          <li><span className={styles.kPromo} />On promotion</li>
          <li><span className={styles.kDelivery} />Delivery</li>
        </ul>
        <p className={styles.caption}>
          {client.name}, store {story.store}, product {story.product} ({story.category}
          {story.shelf_life ? `, sells for ${story.shelf_life} days` : ""}, cases of {story.pack}, £{story.price.toFixed(2)}). Picked by rule as
          the busiest promoted product in the store that had a demand shock, not for how either side did.
        </p>
      </div>
    </div>
  );
}
