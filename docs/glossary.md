# Glossary

One line per term used in this project.

| Term | Meaning |
| --- | --- |
| Arena | The leaderboard in `arena/`, where small programs compete to make the best keep-or-recompile choices. |
| Bundle, or `.shelf` file | A zip with your original circuit, the compiled version and the day it was compiled. |
| Calibration data | The error rates that IBM publishes for each part of a chip, usually refreshed daily. |
| Certificate | v1's record that a better circuit was found, with a promised gain and an expiry date. |
| Circuit | A list of operations on qubits, ending with measurements. |
| Compile, or transpile | Turn a circuit into the operations one chip supports, and choose which of its qubits to use. |
| CZ gate | The two-qubit gate on these chips. It usually causes the most errors. |
| Drift | The day-to-day change in a chip's error rates. |
| Gain | The new circuit's score minus the old one's, in percentage points. |
| History window | The 14 days of calibration data that the rule looks at. |
| Judge | v1's plain-code test that approves or rejects a claimed gain. |
| KEEP | The answer when recompiling does not raise the 14-day score. |
| Layout | Which physical qubits a compiled circuit uses. |
| Link, or edge | A pair of qubits that can share a CZ gate. |
| Locked test | A test whose rule and pass mark were fixed before its data was opened. |
| NOT SURE | The answer when the gain is too small to call, or a check could not finish. Treat it as keep. |
| Point | One percentage point: one more correct result in every 100 runs. |
| Proof of the same job | A mathematical check by MQT QCEC that two circuits do the same thing. |
| QPY | Qiskit's own file format. It keeps the layout, which OpenQASM loses. |
| Readout error | The chance of reading a qubit's value wrongly. |
| RECOMPILE | The answer when recompiling raises the 14-day score by more than half a point, or a used part is broken. |
| Replayed | Computed from real, past IBM calibration data. Nothing here ran on a quantum computer. |
| ShelfBench | v1's simulated chip, driven by real calibration history with hidden faults added. |
| Shot | One run of a circuit, giving one result. |
| Success probability | The chance that one shot gives a correct answer. |
| Tuning chips | `ibm_kingston` and `ibm_marrakesh`, the chips used while designing the rules. |
