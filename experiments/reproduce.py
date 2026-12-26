"""One command that rebuilds every table and checks it against the saved copy.

Default: tables from saved rows and saved LLM replies, about 5 minutes.
--full: also repeats the final simulations, about 15 more minutes.
"""
import json
import subprocess
import sys

from shelflife.chip import ROOT

EXP, RES = ROOT / "experiments", ROOT / "results"
# demo.py writes its fresh copy to runs/; the others rebuild their table in place
steps = [("phase2.json", ["phase2_false_claims.py"]), ("fault_calibration.json", ["calibrate_faults.py"]),
         ("llm_arm.json", ["llm_arm.py", "--offline", "6"]), ("final.json", ["report.py"]),
         ("demo.json", ["demo.py"])]
failed = []
for name, cmd in steps:
    before = json.loads((RES / name).read_text(encoding="utf-8"))
    path = ROOT / "runs" / name if name == "demo.json" else RES / name
    print(f"Rebuilding {name} ...", flush=True)
    code = subprocess.call([sys.executable, str(EXP / cmd[0]), *cmd[1:]], stdout=subprocess.DEVNULL)
    same = code == 0 and json.loads(path.read_text(encoding="utf-8")) == before
    print("  matches the saved table" if same else f"  DOES NOT MATCH (exit code {code})")
    if not same:
        failed.append(name)
if "--full" in sys.argv and subprocess.call([sys.executable, str(EXP / "final.py"), "--reproduce"]):
    failed.append("final_rows.json")
sys.exit(f"Not reproduced: {', '.join(failed)}" if failed else 0)
