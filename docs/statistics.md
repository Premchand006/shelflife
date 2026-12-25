# How the Judge works

This note states what is guaranteed, what is only forecast, and what still needs an outside reader.

## The test

Each batch runs the new and the old circuit, 16 shots each, in random order. `D` is the difference in success rate, so it lies between -1 and 1. For nine bets `k` fixed before any data are seen, with equal weights `w`:

    W_t(m) = sum_j w_j * prod_i (1 + k_j D_i) / (1 + k_j m)^t

A large `W_t(m)` is evidence that the average gain so far is above `m`.

**Why it stays valid while the chip drifts.** Let `mu_i` be the expected gain in batch `i` given the past. "The past" includes the results of every other claim and the chip's hidden state, so `mu_i` is the true gain that claims are scored against.

1. `prod (1 + k D_i) / (1 + k mu_i)` is a non-negative martingale that starts at 1.
2. By the AM-GM inequality, `prod (1 + k mu_i) <= (1 + k * average(mu))^t`.
3. So `W_t(average(mu))` never exceeds a mixture of those martingales. Its expected value is at most 1 at any stopping time.
4. `W_t(m)` falls as `m` rises. So if the true average is at or below the tested gain `m0`, then `W_t(m0)` is no larger than `W_t(average(mu))`, and the same limit applies.

Stopping early also changes which window is judged. The argument covers this, because step 2 holds for every window length: a claim is scored on the window that was actually tested.

Step 2 needs `k` to be the same in every batch. Bets that adapt to the data break it.

**This argument is our own derivation and no expert has reviewed it.** The nearest published result is Theorem 3 of [arXiv 2110.00115](https://arxiv.org/abs/2110.00115). `tests/test_judge.py` checks it at a threshold of zero. `tests/test_drift.py` checks it at the real one-point threshold: exactly on short sequences, with drift that reacts to past results and the worst possible stopping rule, and by simulation for the full approval rule.

## Counting every try

[e-BH](https://arxiv.org/abs/2009.02824) approves the `k` largest e-values, for the largest `k` with `e >= tries / (alpha * k)`. It holds under any dependence, including a shared baseline. Every version tried counts, although fresh data would make it valid to count only the claims that reached the Judge.

The certified gain solves `W(m) = tries / (alpha * approved)`, which is the [e-BY](https://arxiv.org/abs/2203.12572) bound.

## What "90% confidence" means

Take the share of false claims among those approved in one search, counting a search that approves nothing as zero. Averaged over searches, that share is at most 10%.

This is not a 90% statement about one named certificate. Nor does it limit the false share when approvals from many searches are pooled: if real gains are rare, that share can be higher. The pooled share in our results is a measurement, not a guarantee.

"False" means that the average true gain over the test window was not above one percentage point. The gain on the issue day itself has no guarantee.

## Renewals and cancellations

Each renewal is tested on fresh data as a new claim. The error allowed for all renewals of one certificate adds up to at most 10%, on top of the 10% for the first approval. Nothing corrects for renewing several certificates at once. A daily retest cancels a promise that still holds with probability at most 5% each day, so this risk builds up over many days.

## The expiry date

The date is a forecast. It is learned from how long earlier approved claims lasted, then checked on claims it never saw. Its guarantee would need past and future claims to be exchangeable. Claims from one chip and week are not independent, and another chip may behave differently, so we report the measured accuracy instead of relying on the guarantee.

The two-day date is uncertain. Its 79 past lifetimes come from only 31 searches. Using one random claim from each search, the same rule gives 0 days in 43% of draws, 1 day in 35% and 2 days in 22%.

## Prior work

- Fresh-data checks and e-values for AI agents: [EvidenceTree](https://arxiv.org/pdf/2612.02770).
- Multiple-test correction and drift checks for quantum circuits: [quantum-verifier](https://github.com/Lokesh-2025/quantum-verifier).
- Finite validity periods for AI-proposed error-correction updates: [arXiv 2609.19090](https://arxiv.org/abs/2609.19090).
- Lucky results fading on IBM chips: [Winner's curse study](https://arxiv.org/html/2609.27704).

To our knowledge, attaching a data-driven expiry date to certified circuit and layout gains is new. That rests on a short literature search, which should be repeated before publication.
