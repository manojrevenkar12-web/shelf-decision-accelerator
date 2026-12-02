import { AnimatePresence, motion } from "framer-motion";
import { useState } from "react";
import { EmptyState } from "../../components/States";
import { COLOR, DESIGN, gbp, pct, signedPct } from "../../lib/format";
import type { Client, DesignRow } from "../../lib/types";
import styles from "./Results.module.css";

const MAIN = ["status_quo", "naive_ml", "accelerator"];

function Row({ d, sub = false }: { d: DesignRow; sub?: boolean }) {
  return (
    <motion.tr
      className={d.design === "accelerator" ? styles.ours : sub ? styles.sub : undefined}
      initial={sub ? { opacity: 0 } : false}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.2 }}
    >
      <th scope="row">{sub ? `Accelerator ${DESIGN[d.design]}` : DESIGN[d.design]}</th>
      <td className="num">{gbp(d.cost_per_store_week)}</td>
      <td className="num">{d.vs_status_quo === undefined || d.design === "status_quo" ? "" : signedPct(d.vs_status_quo)}</td>
      <td className="num">{gbp(d.lost_per_store_week)}</td>
      <td className="num">{gbp(d.waste_per_store_week)}</td>
      <td className="num">{gbp(d.holding_per_store_week)}</td>
      <td className="num">{pct(d.fill_rate, 1)}</td>
      <td className="num">{gbp(d.stock_value_per_store)}</td>
    </motion.tr>
  );
}

function ByRetailer({ clients }: { clients: Client[] }) {
  const max = Math.max(...clients.flatMap((c) => MAIN.map((m) => c.designs[m]?.cost_per_store_week ?? 0)), 1);
  return (
    <figure className={styles.bars}>
      <figcaption>Cost per store per week, by retailer</figcaption>
      <ul className={styles.legend} aria-hidden="true">
        {MAIN.map((m) => (
          <li key={m}>
            <span style={{ background: COLOR[m] }} />
            {DESIGN[m]}
          </li>
        ))}
      </ul>
      {clients.map((c) => (
        <div key={c.client} className={styles.group} role="group" aria-label={c.name}>
          <p className={styles.groupName}>
            {c.name} <span>{c.stores} stores, {c.products} products, {c.lead_time_days}-day lead time</span>
          </p>
          {MAIN.map((m) => {
            const v = c.designs[m]?.cost_per_store_week ?? 0;
            return (
              <div key={m} className={styles.bar}>
                <span className={styles.track}>
                  <motion.span
                    className={styles.fill}
                    style={{ background: COLOR[m] }}
                    initial={{ width: 0 }}
                    animate={{ width: `${(v / max) * 100}%` }}
                    transition={{ duration: 0.5, ease: [0.2, 0, 0, 1] }}
                  />
                </span>
                <span className="num">{gbp(v)}</span>
              </div>
            );
          })}
        </div>
      ))}
    </figure>
  );
}

export function Results({ designs, clients }: { designs: DesignRow[]; clients: Client[] }) {
  const [open, setOpen] = useState(false);
  if (!designs.length) return <EmptyState title="No results yet">Run `sda heldout`, then `sda snapshot`.</EmptyState>;
  return (
    <div className={styles.wrap}>
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <caption>All three retailers, held-out seeds. Cost = lost sales at 1.5x margin + waste at cost + stock held at 25% a year.</caption>
          <thead>
            <tr>
              <th scope="col">Who decides the orders</th>
              <th scope="col" className="num">Cost / store / week</th>
              <th scope="col" className="num">vs today</th>
              <th scope="col" className="num">Lost sales</th>
              <th scope="col" className="num">Waste</th>
              <th scope="col" className="num">Holding</th>
              <th scope="col" className="num">Fill rate</th>
              <th scope="col" className="num">Stock at cost / store</th>
            </tr>
          </thead>
          <tbody>
            {designs.filter((d) => MAIN.includes(d.design)).map((d) => (
              <Row key={d.design} d={d} />
            ))}
            <AnimatePresence>{open ? designs.filter((d) => !MAIN.includes(d.design)).map((d) => <Row key={d.design} d={d} sub />) : null}</AnimatePresence>
          </tbody>
        </table>
        <button type="button" className={styles.toggle} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? "Hide the ablations" : "Show the ablations: what each part is worth"}
        </button>
      </div>
      <ByRetailer clients={clients} />
    </div>
  );
}
