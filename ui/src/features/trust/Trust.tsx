import { EmptyState } from "../../components/States";
import { gbp, weekOf } from "../../lib/format";
import type { Client, Gate, Shock } from "../../lib/types";
import styles from "./Trust.module.css";

export function Trust({ shocks, gates, accuracy, clients }: { shocks: Shock[]; gates: Gate[]; accuracy: { right: number; total: number }; clients: Client[] }) {
  const name = (id: string) => clients.find((c) => c.client === id)?.name ?? id;
  const firstSeed = gates.length ? Math.min(...gates.map((g) => g.seed)) : 0;
  return (
    <div className={styles.wrap}>
      <div className={styles.block}>
        <h3>Store monitor</h3>
        <p className={styles.note}>
          A store whose sales drift from forecast by more than 3.5 standard errors over 14 days gets an alert and a correction until the next retrain.
        </p>
        {shocks.length ? (
          <ul className={styles.shocks}>
            {shocks.map((s, i) => (
              <li key={i}>
                <span className={styles.when}>
                  Seed {s.seed}, week {weekOf(s.day)}
                </span>
                <span>
                  {name(s.client)}: {s.what} ({s.factor < 1 ? "−" : "+"}
                  {Math.round(Math.abs(1 - s.factor) * 100)}% demand)
                </span>
                <strong className={s.detected_after_days === null ? styles.miss : styles.hit}>
                  {s.detected_after_days === null ? "Not found" : `Found after ${s.detected_after_days} ${s.detected_after_days === 1 ? "day" : "days"}`}
                </strong>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title="No shocks in these runs">Nothing to detect.</EmptyState>
        )}
        <p className={styles.note}>
          Alerts on stores without a shock: {shocks.reduce((a, s) => a + s.other_alerts, 0)} across {shocks.length} runs. These correct real
          store-level forecast bias as well as noise; the README reports what monitoring is worth in cost.
        </p>
      </div>
      <div className={styles.block}>
        <h3>Release gate for model changes</h3>
        <p className={styles.note}>
          A change ships only if it is not worse on eight held-back weeks (paired test on per-series error) and its forecasts stay within 5% of
          demand. Right call in {accuracy.right} of {accuracy.total}; truth measured on the live weeks.
        </p>
        {gates.length ? (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th scope="col">Change (seed {firstSeed})</th>
                  <th scope="col">Retailer</th>
                  <th scope="col">Verdict</th>
                  <th scope="col" className="num">Live cost before → after</th>
                </tr>
              </thead>
              <tbody>
                {gates
                  .filter((g) => g.seed === firstSeed)
                  .map((g) => (
                    <tr key={`${g.client}-${g.id}`}>
                      <th scope="row">
                        {g.title}
                        {g.reasons.length ? <span className={styles.why}>{g.reasons.join("; ")}</span> : null}
                      </th>
                      <td>{name(g.client)}</td>
                      <td className={g.verdict === "ship" ? styles.ship : styles.blocked}>{g.verdict === "ship" ? "Ships" : "Blocked"}</td>
                      <td className="num">
                        {gbp(g.live_cost_before)} → {gbp(g.live_cost_after)}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No release candidates">Add one under release_candidates in config/engine.yaml.</EmptyState>
        )}
      </div>
    </div>
  );
}
