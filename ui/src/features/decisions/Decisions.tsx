import { EmptyState } from "../../components/States";
import { WHAT_IF, gbp, pct } from "../../lib/format";
import type { Client } from "../../lib/types";
import styles from "./Decisions.module.css";

function Levels({ c }: { c: Client }) {
  const entries = Object.entries(c.service_levels);
  const x = (v: number) => ((v - 0.5) / 0.5) * 100;
  return (
    <div className={styles.levels} role="group" aria-label={`Service levels for ${c.name}`}>
      <p className={styles.levelsName}>{c.name}</p>
      {entries.map(([cat, v]) => (
        <div key={cat} className={styles.level}>
          <span>{cat}</span>
          <span className={styles.axis}>
            <span className={styles.dot} style={{ left: `${x(v)}%` }} />
          </span>
          <span className="num">{pct(v)}</span>
        </div>
      ))}
    </div>
  );
}

export function Decisions({ clients }: { clients: Client[] }) {
  if (!clients.length) return <EmptyState title="No scenarios">The snapshot has no what-if runs.</EmptyState>;
  const keys = Object.keys(WHAT_IF).filter((k) => clients.every((c) => c.what_if[k]));
  return (
    <div className={styles.wrap}>
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <caption>Same forecasts, different decisions: cost per store per week</caption>
          <thead>
            <tr>
              <th scope="col">Scenario</th>
              {clients.map((c) => (
                <th key={c.client} scope="col" className="num">
                  {c.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {keys.map((k) => {
              const best = (c: Client) => Math.min(...keys.map((kk) => c.what_if[kk]!.cost_per_store_week));
              return (
                <tr key={k} className={k === "accelerator" ? styles.ours : undefined}>
                  <th scope="row">{WHAT_IF[k]}</th>
                  {clients.map((c) => {
                    const v = c.what_if[k]!.cost_per_store_week;
                    return (
                      <td key={c.client} className={v === best(c) ? `num ${styles.best}` : "num"}>
                        {gbp(v)}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className={styles.note}>Bold marks the cheapest scenario per retailer.</p>
      </div>
      <div className={styles.side}>
        <h3>Service levels the replay chose</h3>
        <p className={styles.note}>Probability of not running out before the next delivery, per category. Scale runs from 50% to 100%.</p>
        {clients.map((c) => (
          <Levels key={c.client} c={c} />
        ))}
      </div>
    </div>
  );
}
