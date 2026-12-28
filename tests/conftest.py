import sys
from pathlib import Path

# the experiments are scripts, not part of the package
sys.path.insert(0, str(Path(__file__).parents[1] / "experiments"))
