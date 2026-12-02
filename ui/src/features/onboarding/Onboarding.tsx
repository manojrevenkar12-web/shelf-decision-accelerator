import { EmptyState } from "../../components/States";
import { gbp, units, weekOf } from "../../lib/format";
import type { Client, Incident } from "../../lib/types";
import styles from "./Onboarding.module.css";

const CHECKS: { key: keyof Client["onboarding"]; label: string; what: string }[] = [
  { key: "duplicate_rows", label: "Resent rows dropped", what: "the same day's file arrived twice" },
  { key: "refund_rows", label: "Refund rows kept out of demand", what: "refunds of earlier purchases as negative rows" },
  { key: "case_rows_converted", label: "Case rows converted to units", what: "one supplier reports in cases" },
  { key: "outage_cells", label: "Outage days marked unknown", what: "rows missing because the feed failed, not because nothing sold" },
];

export function Onboarding({ clients, incidents }: { clients: Client[]; incidents: Incident[] }) {
  if (!clients.length) return <EmptyState title="No retailers onboarded">The snapshot has no onboarding reports.</EmptyState>;
  const inc = incidents[0];
  const grocer = inc ? clients.find((c) => c.client === inc.client) : undefined;
  const withC = inc ? incidents.reduce((a, i) => a + i.cost_with_contract, 0) : 0;
  const without = inc ? incidents.reduce((a, i) => a + i.cost_without_contract, 0) : 0;
  return (
    <div className={styles.wrap}>
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <caption>What each retailer's two-year export got wrong, found by its contract (first held-out seed)</caption>
          <thead>
            <tr>
              <th scope="col">Check</th>
              {clients.map((c) => (
                <th key={c.client} scope="col" className="num">
                  {c.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Rows received</th>
              {clients.map((c) => (
                <td key={c.client} className="num">{units(c.onboarding.rows_in)}</td>
              ))}
            </tr>
            {CHECKS.map((k) => (
              <tr key={k.key}>
                <th scope="row">
                  {k.label}
                  <span className={styles.what}>{k.what}</span>
                </th>
                {clients.map((c) => (
                  <td key={c.client} className={c.onboarding[k.key] ? "num" : `num ${styles.zero}`}>
                    {units(c.onboarding[k.key])}
                  </td>
                ))}
              </tr>
            ))}
            <tr>
              <th scope="row">
                Lines of client-specific configuration
                <span className={styles.what}>everything else is shared code</span>
              </th>
              {clients.map((c) => (
                <td key={c.client} className="num">{c.onboarding.config_lines}</td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      {inc && grocer ? (
        <aside className={styles.incident} aria-label="Live data incident">
          <h3>Week {weekOf(inc.first_day)}: the bakery export silently switches to cases</h3>
          <p>
            {grocer.name}'s file keeps labelling bakery as single items but starts sending case quantities, like 0.83 of a loaf. The contract
            quarantines every quantity that cannot be a whole item ({units(inc.quarantined_cells)} store-product-days in the first seed), and the
            accelerator keeps ordering from its own forecast for those days.
          </p>
          <p className={styles.cost}>
            Across the held-out seeds, {grocer.name}'s twelve weeks cost {gbp(withC)} with the contract and {gbp(without)} reading the same file
            without it.
          </p>
        </aside>
      ) : null}
    </div>
  );
}
