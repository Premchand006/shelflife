"""One-page ShelfLife dashboard. Start it with: uv run shelflife dashboard"""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from shelflife.strip import LOOK, alt, story, strip

HERE = Path(__file__).parent
st.set_page_config(page_title="ShelfLife certificates", page_icon="🗓", layout="centered")


@st.cache_data
def load(name: str, stamp: float):
    return json.loads((HERE / "results" / name).read_text(encoding="utf-8"))


def read(name: str):
    path = HERE / "results" / name
    return load(name, path.stat().st_mtime) if path.exists() else None


st.title("Is this circuit still better?")
st.write("ShelfLife finds improved quantum circuits, tests each claim on fresh data, and gives the "
         "survivors an expiry date. The chip here is simulated from real IBM calibration history.")

certs = read("demo.json")
if not certs:
    st.info("There are no certificates yet. Run `uv run shelflife demo`, then reload this page.")
    st.stop()

wanted = st.segmented_control("Show", ["All", *(v[1] for v in LOOK.values())], default="All") or "All"
shown = [c for c in certs if wanted in ("All", LOOK[c["status"]][1])]
if not shown:
    st.info(f"No certificate is {wanted.lower()}. Choose another status.")
    st.stop()

label = lambda c: (f"{LOOK[c['status']][0]} {LOOK[c['status']][1]}: {c['task_name']} on {c['chip']}, "
                   f"at least {100 * c['gain_lower_bound']:.1f} points better")
c = st.selectbox("Certificate", shown, format_func=label)

st.subheader(f"{LOOK[c['status']][0]} {LOOK[c['status']][1]}")
st.write(story(c))
a, b, d = st.columns(3)
a.metric("Promised gain", f"{100 * c['gain_lower_bound']:.1f} points",
         help="Extra correct answers per 100 shots, compared with Qiskit's best circuit.")
b.metric("Shelf life", f"{c['shelf_life']} days", help="Forecast from how long earlier claims lasted.")
d.metric("Versions tried", c["versions_tried"], help="More tries demand stronger proof.")

st.image(strip(c), width="stretch", alt=alt(c))
st.caption("Blue line: the true gain, in percentage points, which the agent never sees. Dashed orange line: "
           "the promise. Shaded: days the certificate was valid. Dots are retests, rings are renewals, "
           "a cross is a cancellation and a square is an expiry. The reasons are listed below.")

with st.expander("Everything that happened, with reasons"):
    st.dataframe(pd.DataFrame([{"Day": e["day"] - c["issued_day"], "Event": e["kind"], "Reason": e["reason"]}
                               for e in c["events"]]), hide_index=True, width="stretch")
with st.expander("What the certificate contains"):
    st.write(f"Chip data from {c['calibration_date']}. Same-job proof: {c['equivalence'].replace('_', ' ')}. "
             f"Averaged over searches, the approval rule keeps the false share of each "
             f"search's approvals at or below {100 * (1 - c['confidence']):.0f}%.")
    st.write(f"New circuit uses qubits {', '.join(map(str, c['candidate_layout']))}. "
             f"Qiskit's best uses {', '.join(map(str, c['baseline_layout']))}.")
    st.download_button("Download certificate", json.dumps(c, indent=1), f"certificate-{c['id']}.json",
                       "application/json")

final = read("final.json")
if final:
    st.subheader("How often is ShelfLife right?")
    st.write(final["headline"])
    st.dataframe(pd.DataFrame(final["table"]), hide_index=True, width="stretch")
