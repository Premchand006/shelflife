# How the Judge works

This note states what is guaranteed, what is only forecast, and what still needs an outside reader.

## The test

Each batch runs the new and the old circuit, 16 shots each, in random order. `D` is the difference in success rate, so it lies between -1 and 1. For nine bets `k` fixed before any data are seen, with equal weights `w`:

    W_t(m) = sum_j w_j * prod_i (1 + k_j D_i) / (1 + k_j m)^t

A large `W_t(m)` is evidence that the average gain so far is above `m`.

**Why it stays valid while the chip drifts.** Let `mu_i` be the expected gain in batch `i` given the past.

1. `prod (1 + k D_i) / (1 + k mu_i)` is a non-negative martingale that starts at 1.
2. By the AM-GM inequality, `prod (1 + k mu_i) <= (1 + k * average(mu))^t`.
3. So `W_t(average(mu))` never exceeds a mixture of those martingales. Its expected value is at most 1 at any stopping time.

Step 2 needs `k` to be the same in every batch. Bets that adapt to the data break it.

**This argument is our own derivation and no expert has reviewed it.** The nearest published result is Theorem 3 of [arXiv 2110.00115](https://arxiv.org/abs/2110.00115). The tests in `tests/test_judge.py` check it exactly for the expected value and by simulation for early stopping.

## Counting every try

[e-BH](https://arxiv.org/abs/2009.02824) approves the `k` largest e-values, for the largest `k` with `e >= tries / (alpha * k)`. It holds under any dependence, including a shared baseline. Every version tried counts, although fresh data would make it valid to count only the claims that reached the Judge.

The certified gain solves `W(m) = tries / (alpha * approved)`, which is the [e-BY](https://arxiv.org/abs/2203.12572) bound.

## What "90% confidence" means

On average, at most 10% of the claims approved by this rule are false. It is not a 90% statement about one named certificate. "False" means that the average true gain over the test window was not above one percentage point. The gain on the issue day itself has no guarantee.

## The expiry date

The date is a forecast. It is learned from how long earlier approved claims lasted, then checked on claims it never saw. Its guarantee would need past and future claims to be exchangeable. Claims from one chip and week are not independent, and another chip may behave differently, so we report the measured accuracy instead of relying on the guarantee.

## Prior work

- Fresh-data checks and e-values for AI agents: [EvidenceTree](https://arxiv.org/pdf/2612.02770).
- Multiple-test correction and drift checks for quantum circuits: [quantum-verifier](https://github.com/Lokesh-2025/quantum-verifier).
- Finite validity periods for AI-proposed error-correction updates: [arXiv 2609.19090](https://arxiv.org/abs/2609.19090).
- Lucky results fading on IBM chips: [Winner's curse study](https://arxiv.org/html/2609.27704).

To our knowledge, attaching a data-driven expiry date to certified circuit and layout gains is new. That rests on a short literature search, which should be repeated before publication.
