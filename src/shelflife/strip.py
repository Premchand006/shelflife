"""The freshness strip: one certificate's life drawn as SVG. Shared by both pages."""

from __future__ import annotations

from html import escape

BLUE, ORANGE, INK, MUTED, GRID = "#0b7fab", "#c2571a", "#16202c", "#55636f", "#cfd8e0"
LOOK = {  # status or event: (symbol, plain word)
    "active": ("●", "Active"), "expired": ("■", "Expired"), "cancelled": ("✕", "Cancelled")}


def strip(c: dict, width: int = 720, height: int = 190) -> str:
    """True gain per day against the promise, with each event marked on the day it happened."""
    truth, start = c["truth"], c["issued_day"]
    end = c["events"][-1]["day"]
    promise = 100 * c["gain_lower_bound"]
    ys = [100 * y for y in truth] + [0, promise]
    lo, hi = min(ys) - 1, max(ys) + 1
    left, right, top, bottom = 44, 14, 14, 34
    n = max(len(truth) - 1, 1)
    X = lambda d: left + (width - left - right) * d / n
    Y = lambda v: top + (height - top - bottom) * (hi - v) / (hi - lo)
    live = min(end - start, n)
    pts = lambda a, b: " ".join(f"{X(i):.1f},{Y(100 * truth[i]):.1f}" for i in range(a, b + 1))
    ticks = [d for d in range(0, n + 1) if d % 7 == 0]
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" width="100%" '
           f'aria-label="{escape(alt(c))}" xmlns="http://www.w3.org/2000/svg" '
           f'font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="12" fill="{MUTED}">',
           f'<rect x="{X(0):.1f}" y="{top}" width="{X(live) - X(0):.1f}" '
           f'height="{height - top - bottom}" fill="#dcecf4"/>']
    for d in ticks:
        out.append(f'<text x="{X(d):.1f}" y="{height - 12}" text-anchor="middle">day {d}</text>')
    step = 5 if hi - lo > 8 else 2
    v = int(lo // step) * step
    while v <= hi:
        if v >= lo:
            out.append(f'<line x1="{left}" x2="{width - right}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" '
                       f'stroke="{INK if v == 0 else GRID}" stroke-width="{1 if v == 0 else .7}"/>'
                       f'<text x="{left - 6}" y="{Y(v) + 4:.1f}" text-anchor="end">{f"{v:+d}" if v else "0"}</text>')
        v += step
    out.append(f'<line x1="{left}" x2="{width - right}" y1="{Y(promise):.1f}" y2="{Y(promise):.1f}" '
               f'stroke="{ORANGE}" stroke-width="2" stroke-dasharray="6 4"/>')
    if live < n:
        out.append(f'<polyline points="{pts(live, n)}" fill="none" stroke="{MUTED}" stroke-width="1.5" '
                   'stroke-dasharray="2 4"/>')
    out.append(f'<polyline points="{pts(0, live)}" fill="none" stroke="{BLUE}" stroke-width="2"/>')
    for e in c["events"]:
        d = e["day"] - start
        if not 0 <= d <= n:
            continue
        x, y = X(d), Y(100 * truth[d])
        title = f'<title>Day {d}, {e["kind"]}: {escape(e["reason"])}</title>'
        if e["kind"] == "retested":
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{BLUE}" stroke="#fff" stroke-width="2">{title}</circle>')
        elif e["kind"] == "renewed":
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="#fff" stroke="{BLUE}" stroke-width="3">{title}</circle>')
        elif e["kind"] in ("cancelled", "expired"):
            mark = (f'<path d="M{x - 6:.1f} {y - 6:.1f}l12 12m0-12l-12 12" stroke="{ORANGE}" stroke-width="4"/>'
                    if e["kind"] == "cancelled" else
                    f'<rect x="{x - 6:.1f}" y="{y - 6:.1f}" width="12" height="12" fill="{INK}" stroke="#fff" stroke-width="2"/>')
            out.append(f"<g>{mark}{title}</g>")
    return "".join(out) + "</svg>"


def alt(c: dict) -> str:
    last = c["events"][-1]
    return (f"Certificate {c['id']}: promised {100 * c['gain_lower_bound']:.1f} points; "
            f"{LOOK[c['status']][1].lower()} after {last['day'] - c['issued_day']} days")


def story(c: dict) -> str:
    """The certificate in plain sentences."""
    days, last = c["events"][-1]["day"] - c["issued_day"], c["events"][-1]
    renewed = sum(e["kind"] == "renewed" for e in c["events"])
    text = (f"ShelfLife tried {c['versions_tried']} versions of {c['task_name']} on {c['chip']}. "
            f"This one beat Qiskit's best in testing. ShelfLife promised at least "
            f"{100 * c['gain_lower_bound']:.1f} percentage points more correct answers, and forecast that this "
            f"would last {c['shelf_life']} days. ")
    if renewed:
        text += f"It passed a fresh proof and was renewed {renewed} time{'s' * (renewed > 1)}. "
    if c["status"] == "cancelled":
        text += f"On day {days} it was cancelled: {last['reason']}."
    elif c["status"] == "expired":
        text += f"On day {days} it reached its expiry date without a new proof, so it is no longer trusted."
    else:
        text += f"It is still active after {days} days of checks."
    return text
