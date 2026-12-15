# Technical interview practice

**1. Why use a language model if the rules already work?**

A small grammar gives a dependable path for common requests. A local model can interpret variations the grammar misses. The eight-case benchmark covers the grammar, so it cannot demonstrate an improvement on unseen paraphrases. I would evaluate those separately before claiming a benefit.

**2. How does text become SQL?**

The planner produces a JSON object with a metric, group, country, period and constraints. Python checks acceptable values and combinations, selects SQL expressions from constants and binds filter values. Read-only SQLite connections add another boundary. I inspect the interpreted scope because a query can execute correctly and still answer the wrong question.

**3. What makes the workflow agentic?**

A supervisor routes a bounded list of tasks based on the requested breakdown. An optional model helps choose the scope and the first finding. Python specialists handle numeric work. The critic withholds the report when groups fail to reconcile. This is a constrained workflow with deterministic components.

**4. What did the sales investigation reveal?**

Gross sales equal invoice count times average invoice value. At October's average value, the higher November order count contributed £412,735.25. The change in average value at November volume offset £58,218.22. The decomposition is order-dependent and describes the observed change. It does not identify the business cause.

**5. How do you handle incomplete data?**

The raw audit counts 135,080 missing customer IDs. I retain those lines for sales and exclude them from customer scoring. I preserve repeated rows because there is no reliable line identifier. I omit December 2011 from full-month comparisons because coverage ends on the ninth.

**6. How do you avoid leakage?**

Weekly forecasting uses 26 initial weeks, 13 validation weeks and 13 test weeks. The five product codes come from training data. Inactivity features look back 90 days. Labels cover the next 30 days. Returning customers can appear in multiple windows, so this measures future scoring of active buyers rather than performance on entirely new customers.

**7. Why did a baseline win, and why did it still miss?**

The four-week mean had the lowest validation MAE. It cannot anticipate the late-year sales rise. One annual cycle is insufficient for reliable seasonal learning. I would gather more years, compare rolling origins and add known promotions only when available before the forecast date.

**8. What does the risk score mean?**

It is an estimate of no qualifying purchase in the next 30 days. It is not a confirmed permanent loss. I chose the random forest using the validation Brier score. Logistic regression narrowly outperformed it on the subsequent test period. I would evaluate calibration and business cost before outreach.

**9. How do you measure model reliability?**

I compare the first structured plan to explicit expected fields and compare every final ordered result to an independent aggregation. I preserve failed runs, report latency and track corrections. A successful SQL statement alone says nothing about business correctness.

**10. Why run one model at a time?**

A larger model costs more memory and time. During overlapping tests on a 9.7 GB Linux host, the larger runner was killed twice. Both completed sequentially. On a 16 GB laptop I would start with 1.5B and measure the workload before choosing 7B.

**11. What would you change for multiple users?**

Replace the single-user server with an authenticated application service, isolate per-user state and data permissions, enforce request limits, separate background workloads and use a managed secrets store. Current browser-local memory and unauthenticated endpoints are suitable only for a trusted local demo.

**12. How does this connect to industrial computer vision?**

I would replace invoice lines with inspection events keyed by station, model version, shift and part ID. I would define a rejection rate with explicit denominators, count re-inspections separately, compare the output against quality logs and ask an engineer to review suspected causes. This is a proposed extension.
