# ShelfLife: expiry dates for machine-found quantum circuit improvements

*Draft, 25 December 2026. Not peer reviewed.*

## Abstract

Automated search finds quantum circuit layouts that look better on current calibration data, but many of these gains are selection effects or fade as the device drifts. We present ShelfBench, a simulator that replays public IBM calibration history with hidden faults, and ShelfLife, an agent that approves a gain only on fresh paired data, corrects for every version tried, and attaches an expiry date learned from earlier gains. On a held-back device, 0 of 43 approved gains were false (95% interval 0–18% by search, 0–31% by two-week block), 52% of real gains were kept (32–65%), and 95% still held at a two-day expiry date (87–100%). A simple rule of daily retests with equal shots was close: 6% false and 60% kept. All results are simulated.

## 1. How often are found improvements false?

We ranked every connected line of ten qubits on `ibm_marrakesh` and `ibm_kingston` each day, using published readout, coherence, single-qubit and two-qubit errors. A claim is a top-ten line that beats the best line of the week before. Of these claims, 55% (50–60%) did not hold on average 5 to 10 days later. Requiring three further daily wins cut this to 38% but kept only 35% of real gains. The false rate stayed between 53% and 57% across circuit depths and overlap limits.

## 2. ShelfBench

The agent sees calibration published up to the current day. Tests sample from a hidden truth: smoothed next-day calibration, per-edge error factors that persist and drift, coherent over-rotation, and spectator crosstalk. Two-qubit errors are scaled by 2.5, which gives a mean gap between predicted and true success of 0.095 on the qbench circuit mix. qbench reports 0.100 on two IBM devices. Its fidelity measure may differ from our per-shot success rate, so the match is approximate. Idle decoherence is not modelled separately.

## 3. ShelfLife

Each search compiles 200 versions from Qiskit warm starts and mutations. MQT QCEC must prove each one equal to the original. The baseline is the best of four Qiskit level-3 compilations with published error rates. A sceptic spends part of a 300,000-shot budget on informative tests, and up to six claims go to the Judge.

The Judge tests the average gain with an e-process whose bets are fixed in advance, then applies e-BH and e-BY counting all 200 versions. Details, and the unreviewed argument for validity under drift, are in [statistics.md](statistics.md). The promise is a quarter of the proven bound, which leaves room for drift. The expiry date is the 10th percentile of 79 earlier lifetimes on the tuning devices: two days.

## 4. Results

Measures, seeds and thresholds were committed before `ibm_fez` was opened. A first attempt stopped on a compiler crash before any result was saved or shown. Only crash handling was added. One of 150 searches had no baseline that compiled and was skipped. `ibm_fez` history had been used in earlier, separate tests by this project.

| Method | Approved | False claims | Real gains kept |
| --- | --- | --- | --- |
| Published data | 30 | 93% (84–100%) | 2% (0–7%) |
| Published data, three rechecks | 9 | 78% (50–100%) | 2% (0–7%) |
| Daily retests, equal shots | 54 | 6% (0–17%) | 60% (36–75%) |
| ShelfLife | 43 | 0% (0–18%) | 52% (32–65%) |

**Self-checks.** In 200 worlds with no real gain, ShelfLife issued no certificate, and the retest rule approved something in 3. That difference could be chance (exact paired test, p = 0.25). Both circuits drift together in these worlds, so the gain itself stays at zero; a separate unit test covers gains that drift around the one-point threshold. With planted four-point gains it found 87% and overstated none.

**Lifetimes.** On `ibm_fez`, 74% of approved gains kept their promise for 14 days. On the tuning devices 46% did. Expiry accuracy may therefore not transfer to every device. The 95% still true at expiry counts claims; if each search counts equally it is 89%, just under the 90% target.

**Shot budget.** With 60,000 shots ShelfLife kept 27% of real gains, still with none false in 22 approvals.

**Does the sceptic help?** Over 210 tuning searches it led to 14 more proven gains than random test choice (4 to 25). It led to none more than sending all shots to the Judge (−22 to 19).

**Does the language model help?** Unknown. In six searches the best true gain averaged 0.8 points with Claude Haiku 5.5, 0.5 with evolution alone and −0.9 with random proposals. 98.8% of its 662 ideas were valid circuits.

## 5. Limitations

- Results depend on the fault model. No circuit was run on hardware.
- Only 18 of 149 final searches gave a certificate, so the intervals are wide. These 18 fall in only 10 two-week blocks.
- The locked plan specified block-bootstrap intervals. A bootstrap of zero events always gives zero width, so the interval for ShelfLife's false claims uses an exact formula instead. After the final run we changed it from counting claims to counting searches, which made it wider. Counting two-week blocks gives 0–31%.
- The error limit applies to the false share per search, averaged over searches. It does not limit the pooled share in the table.
- The promise is much smaller than the measured gain.
- Early gains learned from the same weeks are dependent, so the expiry forecast has no formal guarantee. The 79 lifetimes come from 31 searches. Using one random claim per search, the same rule gives 0 days in 43% of draws, 1 in 35% and 2 in 22%.

## 6. Related work

EvidenceTree ([2612.02770](https://arxiv.org/pdf/2612.02770)) confirms agent claims on fresh data with e-values. quantum-verifier ([code](https://github.com/Lokesh-2025/quantum-verifier)) corrects for multiple tests and checks drift. A September 2026 paper ([2609.19090](https://arxiv.org/abs/2609.19090)) gives AI-proposed error-correction updates finite validity periods. AlchemQ ([2609.19160](https://arxiv.org/html/2609.19160)) proves compiled circuits equal but leaves noise and drift outside its certificate. The winner's curse study ([2609.27704](https://arxiv.org/html/2609.27704)) shows selected gains fading on IBM devices. RealQ-Bench ([2612.34082](https://arxiv.org/abs/2612.34082)) tests agents on laboratory workflows. To our knowledge, data-driven expiry dates for certified circuit and layout gains are new. This rests on a short search.
