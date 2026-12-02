import { motion } from "framer-motion";
import { ErrorState, Section, Skeleton } from "./components/States";
import { Decisions } from "./features/decisions/Decisions";
import { Onboarding } from "./features/onboarding/Onboarding";
import { Results } from "./features/results/Results";
import { ShelfStory } from "./features/shelf/ShelfStory";
import { Trust } from "./features/trust/Trust";
import { Weekly } from "./features/weekly/Weekly";
import { gbp, signedPct, units, weekOf } from "./lib/format";
import { useSnapshot } from "./lib/useSnapshot";
import styles from "./App.module.css";

export function App() {
  const load = useSnapshot();
  const acc = load.state === "ready" ? load.data.designs.find((d) => d.design === "accelerator") : undefined;
  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: [0.2, 0, 0, 1] }}>
          <p className={styles.kicker}>shelf-decision-accelerator</p>
          <h1 className={styles.h1}>Fewer empty shelves, less in the bin, one kit for every retailer</h1>
          <p className={styles.lede}>
            A retailer hands over its sales export. The accelerator checks it against a data contract, learns demand rather than sales, chooses
            how much to order by replaying the retailer's own weeks, and watches every store once it is live.
          </p>
        </motion.div>
        {load.state === "ready" && acc ? (
          <p className={styles.meta}>
            Held-out seeds {load.data.seeds.join(", ")}, run once: {load.data.retailers} simulated retailers, {units(load.data.series)} store-product
            series, {units(load.data.store_weeks)} store-weeks. Cost per store per week {gbp(acc.cost_per_store_week)}, {signedPct(acc.vs_status_quo ?? 0)}{" "}
            against the buyer's rule. Config {load.data.config_hash}.
          </p>
        ) : null}
      </header>
      <main>
        {load.state === "loading" ? (
          <>
            <Skeleton lines={2} />
            <Skeleton tall />
            <Skeleton lines={5} />
          </>
        ) : load.state === "error" ? (
          <ErrorState message={load.message} onRetry={load.retry} />
        ) : (
          <>
            <Section id="shelf" title="Twelve weeks on one shelf" lede="Same customers, same starting stock. Switch who decides the orders.">
              <ShelfStory stories={load.data.stories} clients={load.data.clients} />
            </Section>
            <Section id="results" title="What the decisions cost" lede="Every design runs the same twelve live weeks for all three retailers.">
              <Results designs={load.data.designs} clients={load.data.clients} />
            </Section>
            <Section id="weeks" title="Week by week">
              <Weekly
                rows={load.data.weekly}
                marks={[
                  ...load.data.shocks.filter((s) => s.seed === load.data.seeds[0]).map((s) => ({ week: weekOf(s.day), label: s.factor < 1 ? "competitor opens" : "new centre opens" })),
                  ...load.data.incidents.slice(0, 1).map((i) => ({ week: weekOf(i.first_day), label: "bakery unit change" })),
                ]}
              />
            </Section>
            <Section id="onboarding" title="Onboarding a retailer is one config file" lede="Each export had problems nobody mentioned. The contract finds them before anything learns.">
              <Onboarding clients={load.data.clients} incidents={load.data.incidents} />
            </Section>
            <Section id="decisions" title="What if" lede="The same forecasts with different decision rules, and the cost of a supplier taking a day longer.">
              <Decisions clients={load.data.clients} />
            </Section>
            <Section id="trust" title="Once it is live" lede="Stores change and models change. Both are watched.">
              <Trust shocks={load.data.shocks} gates={load.data.gates} accuracy={load.data.gate_accuracy} clients={load.data.clients} />
            </Section>
          </>
        )}
      </main>
      <footer className={styles.footer}>
        <p>Every number here comes from a simulation with its own ground truth. The README says what is simulated and what is not.</p>
      </footer>
    </div>
  );
}
