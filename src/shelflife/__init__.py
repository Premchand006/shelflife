"""ShelfLife: keep a compiled quantum circuit, or recompile it?"""

import os

# Work is split across processes, so each process keeps to one thread. Without this,
# many workers times many BLAS threads exhausts memory and kills the pool.
for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "RAYON_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

__version__ = "0.2.0"
MAX_WORKERS = min(6, max(1, (os.cpu_count() or 2) // 2))
