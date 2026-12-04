"""Self-contained HTML report: one offline file, inline CSS, inline JS, inline SVG charts.

Sections that need a backtest or the simulator's fair values are left out when those inputs are
absent (a ``value`` run on real data), and the table of contents lists only what is present.
"""

from __future__ import annotations

import datetime as dt
import html
import json
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ivengine.report.outputs import num, sequential_total
from ivengine.report.svg import PALETTE, Chart
from ivengine.uncertainty.conformal import GROUPS

SECTION_TITLES: dict[str, str] = {
    "summary": "1. Run summary",
    "valuations": "2. Valuations",
    "fans": "3. Fan charts for illiquid bonds",
    "calibration": "4. Calibration curve",
    "coverage_groups": "5. Coverage by staleness group",
    "error_groups": "6. Error by staleness group",
    "events": "7. Rolling 90% coverage around simulator events",
    "data_quality": "8. Data quality",
    "quote": "9. Quote check example",
}


@dataclass
class FanSeries:
    """One bond's valuation history: point price, 50% and 90% price bands, prints, fair price."""

    isin: str
    info: str
    dates: list[dt.date]
    point: list[float]
    lo50: list[float]
    hi50: list[float]
    lo90: list[float]
    hi90: list[float]
    trade_dates: list[dt.date] = field(default_factory=list)
    trade_prices: list[float] = field(default_factory=list)
    fair_dates: list[dt.date] = field(default_factory=list)
    fair_prices: list[float] = field(default_factory=list)


@dataclass
class ReportContext:
    title: str
    run: dict[str, Any]
    stages: list[tuple[str, float]]
    environment: dict[str, Any]
    valuations: pd.DataFrame
    data_quality: dict[str, Any]
    fans: list[FanSeries] = field(default_factory=list)
    backtest: dict[str, pd.DataFrame] | None = None
    stress_events: pd.DataFrame | None = None
    quote: dict[str, Any] | None = None
    headline: dict[str, Any] | None = None


CSS = """
body{font-family:system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif;margin:0;
color:#1a202c;background:#f7fafc;line-height:1.45}
header{background:#1a365d;color:#fff;padding:18px 28px}header h1{margin:0;font-size:22px}
header p{margin:4px 0 0;color:#cbd5e0;font-size:14px}
main{max-width:1240px;margin:0 auto;padding:12px 24px 48px}
nav{background:#fff;border:1px solid #e2e8f0;border-radius:6px;padding:10px 16px;margin:16px 0;
display:flex;flex-wrap:wrap;gap:6px 16px}
nav a{font-size:14px;color:#2b6cb0;text-decoration:none;white-space:nowrap}
section{background:#fff;border:1px solid #e2e8f0;border-radius:6px;padding:14px 18px;margin:16px 0}
h2{font-size:18px;margin:4px 0 10px;color:#1a365d}h3{font-size:15px;margin:14px 0 6px}
p.note{color:#4a5568;font-size:13px;margin:4px 0 10px}
table{border-collapse:collapse;font-size:13px;width:100%}
th,td{border-bottom:1px solid #edf2f7;padding:4px 8px;text-align:right;white-space:nowrap}
th{background:#f7fafc;color:#2d3748;position:sticky;top:0}
td.l,th.l{text-align:left}table.kv td:first-child{text-align:left;color:#4a5568;width:40%}
table.kv td{text-align:left}
.scroll{max-height:520px;overflow:auto;border:1px solid #e2e8f0;border-radius:4px}
#vt th{cursor:pointer;user-select:none}#vt th.asc::after{content:' \\25B2'}
#vt th.desc::after{content:' \\25BC'}
.controls{display:flex;gap:12px;align-items:center;margin:8px 0;font-size:13px}
.controls input,.controls select{padding:4px 6px;border:1px solid #cbd5e0;border-radius:4px}
.grade{display:inline-block;min-width:16px;text-align:center;border-radius:3px;
padding:0 4px;color:#fff}.gA{background:#2f855a}.gB{background:#3182ce}.gC{background:#dd6b20}
.gD{background:#c53030}.flags{color:#4a5568;font-size:12px}
td.wrap{white-space:normal;min-width:230px;text-align:left}
svg text.tick{font-size:11px;fill:#4a5568}svg text.axis{font-size:12px;fill:#2d3748}
svg text.ctitle{font-size:13px;font-weight:600;fill:#1a202c}
svg text.leg{font-size:11px;fill:#2d3748}
svg text.ann{font-size:10px;fill:#718096}
.grid2{display:grid;grid-template-columns:1fr;gap:8px}
.verdict-consistent{color:#2f855a;font-weight:600}.verdict-suspicious{color:#c53030;font-weight:600}
"""

JS = """
(function(){
  var t=document.getElementById('vt'); if(!t) return;
  var body=t.tBodies[0], rows=Array.prototype.slice.call(body.rows);
  var q=document.getElementById('vq'), g=document.getElementById('vg');
  var c=document.getElementById('vc');
  function apply(){
    var s=(q.value||'').toLowerCase(), gr=g.value, n=0;
    rows.forEach(function(r){
      var ok=(!s||r.textContent.toLowerCase().indexOf(s)>=0)&&
        (!gr||r.getAttribute('data-grade')===gr);
      r.style.display=ok?'':'none'; if(ok) n++;
    });
    c.textContent=n+' of '+rows.length+' bonds';
  }
  q.addEventListener('input',apply); g.addEventListener('change',apply);
  Array.prototype.forEach.call(t.tHead.rows[0].cells,function(th,i){
    th.addEventListener('click',function(){
      var asc=!th.classList.contains('asc');
      Array.prototype.forEach.call(t.tHead.rows[0].cells,function(o){o.classList.remove('asc','desc');});
      th.classList.add(asc?'asc':'desc');
      var num=th.getAttribute('data-num')==='1';
      rows.sort(function(a,b){
        var x=a.cells[i].getAttribute('data-v'), y=b.cells[i].getAttribute('data-v');
        if(num){x=parseFloat(x);y=parseFloat(y);
          if(isNaN(x)) return 1; if(isNaN(y)) return -1; return asc?x-y:y-x;}
        return asc?String(x).localeCompare(String(y)):String(y).localeCompare(String(x));
      });
      rows.forEach(function(r){body.appendChild(r);});
    });
  });
  apply();
})();
"""


def _e(x: Any) -> str:
    return html.escape("" if x is None else str(x))


def _num(x: Any, d: int = 2, scale: float = 1.0) -> str:
    try:
        v = float(x) * scale
    except (TypeError, ValueError):
        return ""
    return "" if not np.isfinite(v) else f"{v:.{d}f}"


def _kv(rows: list[tuple[str, Any]]) -> str:
    return (
        '<table class="kv">'
        + "".join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in rows)
        + "</table>"
    )


def _table(df: pd.DataFrame, left: tuple[str, ...] = ()) -> str:
    head = "".join(f'<th class="{"l" if c in left else ""}">{_e(c)}</th>' for c in df.columns)
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="{"l" if c in left else ""}">{_e(v)}</td>'
            for c, v in zip(df.columns, r, strict=True)
        )
        + "</tr>"
        for r in df.itertuples(index=False)
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


ILLIQUID_LABEL = "illiquid (>60 and never)"


def _short(group: str) -> str:
    return "illiquid" if group == ILLIQUID_LABEL else group


def _section(key: str, inner: str) -> str:
    return f'<section id="{key}"><h2>{_e(SECTION_TITLES[key])}</h2>{inner}</section>'


# --- sections ------------------------------------------------------------------------------------


def _summary(ctx: ReportContext) -> str:
    stages = pd.DataFrame(
        [(name, f"{sec:.1f}") for name, sec in ctx.stages]
        + [("total (parallel stages not added)", f"{sequential_total(ctx.stages):.1f}")],
        columns=["stage", "seconds"],
    )
    env_keys = ("cpu_model", "logical_cores", "ram_gb", "os", "python", "numpy", "blas")
    env = [(k, ctx.environment.get(k)) for k in env_keys if k in ctx.environment]
    head = ""
    if ctx.headline:
        head = "<h3>Headline</h3>" + _kv([(k, v) for k, v in ctx.headline.items()])
    return (
        _kv(list(ctx.run.items()))
        + "<h3>Stages</h3>"
        + _table(stages, left=("stage",))
        + head
        + "<h3>Environment</h3>"
        + _kv(env)
    )


def _valuations(v: pd.DataFrame) -> str:
    cols = [
        ("isin", "ISIN", False),
        ("issuer_id", "Issuer", False),
        ("rating", "Rating", False),
        ("sector", "Sector", False),
        ("staleness_bd", "Staleness (bd)", True),
        ("yield", "Yield %", True),
        ("spread_bp", "Spread bp", True),
        ("clean_price", "Clean price", True),
        ("range90", "90% price range", True),
        ("grade", "Grade", False),
        ("flags", "Flags", False),
    ]
    head = "".join(
        f'<th class="{"" if num else "l"}" data-num="{1 if num else 0}">{_e(lab)}</th>'
        for _, lab, num in cols
    )
    rows = []
    for r in v.to_dict(orient="records"):
        lo, hi = r.get("price_lo_90"), r.get("price_hi_90")
        rng = f"{_num(lo)} to {_num(hi)}" if _num(lo) and _num(hi) else ""
        grade = str(r.get("grade") or "")
        stale = r.get("staleness_bd")
        cells = [
            ("l", _e(r["isin"]), r["isin"]),
            ("l", _e(r["issuer_id"]), r["issuer_id"]),
            ("l", _e(r.get("rating")), r.get("rating") or ""),
            ("l", _e(r["sector"]), r["sector"]),
            ("", _num(stale, 0) or "never", _num(stale, 0) or "1e9"),
            ("", _num(r.get("yield"), 3, 100), _num(r.get("yield"), 6)),
            ("", _num(r.get("spread_bp"), 1), _num(r.get("spread_bp"), 3)),
            ("", _num(r.get("clean_price"), 3), _num(r.get("clean_price"), 4)),
            ("", rng, _num(num(hi) - num(lo), 4) if rng else ""),
            ("l", f'<span class="grade g{_e(grade)}">{_e(grade)}</span>' if grade else "", grade),
            (
                "l wrap",
                f'<span class="flags">{_e(str(r.get("flags") or "").replace("|", " "))}</span>',
                r.get("flags") or "",
            ),
        ]
        rows.append(
            f'<tr data-grade="{_e(grade)}">'
            + "".join(f'<td class="{c}" data-v="{_e(sv)}">{txt}</td>' for c, txt, sv in cells)
            + "</tr>"
        )
    grades = "".join(f'<option value="{g}">{g}</option>' for g in "ABCD")
    return (
        '<p class="note">Click a column header to sort. Yield is on the bond\'s own compounding; '
        "spread is over the risk-free curve on an effective-annual basis; the range is the 90% "
        "clean-price interval.</p>"
        '<div class="controls">'
        '<input id="vq" type="search" placeholder="Filter (any text)" size="28">'
        f'<select id="vg"><option value="">All grades</option>{grades}</select>'
        '<span id="vc"></span></div>'
        f'<div class="scroll"><table id="vt"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _fan_chart(f: FanSeries) -> str:
    xs = [d.toordinal() for d in f.dates]
    values = [*f.lo90, *f.hi90, *f.trade_prices, *f.fair_prices, *f.point]
    finite = [v for v in values if v is not None and np.isfinite(v)]
    if not xs or not finite:
        return f"<p class='note'>{_e(f.isin)}: no finite valuation in the window.</p>"
    lo, hi = min(finite), max(finite)
    pad = (hi - lo) * 0.08 or 0.5
    c = Chart(
        (min(xs), max(xs)),
        (lo - pad, hi + pad),
        title=f"{f.isin}: {f.info}",
        y_label="clean price",
        x_dates=True,
        height=280,
    )
    col = PALETTE["hier"]
    c.band(xs, f.lo90, f.hi90, col, 0.15, "90% band")
    c.band(xs, f.lo50, f.hi50, col, 0.30, "50% band")
    c.line(xs, f.point, col, 2.0, label="point estimate")
    if f.fair_dates:
        c.line(
            [d.toordinal() for d in f.fair_dates],
            f.fair_prices,
            PALETTE["fair"],
            1.4,
            "5 3",
            label="fair value (simulator)",
        )
    if f.trade_dates:
        c.points(
            [d.toordinal() for d in f.trade_dates],
            f.trade_prices,
            PALETTE["trade"],
            3.2,
            label="trade prints",
        )
    return c.svg()


def _calibration(bt: dict[str, pd.DataFrame]) -> str:
    cc = bt["calibration_curve"]
    c = Chart(
        (0, 1),
        (0, 1),
        title="Nominal vs empirical hold-out coverage",
        x_label="nominal coverage",
        y_label="empirical coverage",
        height=360,
    )
    c.line([0, 1], [0, 1], PALETTE["nominal"], 1.0, "4 3", label="ideal")
    for m in [m for m in ("matrix", "last_spread", "last_price", "hier") if m in set(cc["method"])]:
        sub = cc[cc["method"] == m].sort_values("level")
        if m == "hier":
            c.errorbars(
                sub["level"].tolist(),
                sub["holdout_boot_lo"].tolist(),
                sub["holdout_boot_hi"].tolist(),
                PALETTE["hier"],
            )
        c.line(
            sub["level"].tolist(),
            sub["holdout_coverage"].tolist(),
            PALETTE[m],
            1.6 if m == "hier" else 1.0,
            label=m + (" (day-bootstrap 95%)" if m == "hier" else ""),
        )
        c.points(
            sub["level"].tolist(),
            sub["holdout_coverage"].tolist(),
            PALETTE[m],
            2.4 if m == "hier" else 1.8,
        )
    h = cc[cc["method"] == "hier"].sort_values("level")
    # Deviation panel: the same curve as empirical minus nominal, in percentage points.
    lv = h["level"].to_numpy(dtype=float)
    dev = (h["holdout_coverage"].to_numpy(dtype=float) - lv) * 100
    dlo = (h["holdout_boot_lo"].to_numpy(dtype=float) - lv) * 100
    dhi = (h["holdout_boot_hi"].to_numpy(dtype=float) - lv) * 100
    span = max(2.0, float(np.nanmax(np.abs(np.r_[dlo, dhi]))) * 1.15) if len(lv) else 2.0
    d = Chart(
        (0, 1),
        (-span, span),
        title="hier: empirical minus nominal coverage, with day-bootstrap 95% intervals",
        x_label="nominal coverage",
        y_label="percentage points",
        height=260,
    )
    d.hline(0.0, "#c53030")
    d.errorbars(lv.tolist(), dlo.tolist(), dhi.tolist(), PALETTE["hier"])
    d.points(lv.tolist(), dev.tolist(), PALETTE["hier"], 2.6, label="hier")
    for m in [m for m in ("last_spread", "matrix", "last_price") if m in set(cc["method"])]:
        sub = cc[cc["method"] == m].sort_values("level")
        x = sub["level"].to_numpy(dtype=float)
        d.line(
            x.tolist(),
            ((sub["holdout_coverage"].to_numpy(dtype=float) - x) * 100).tolist(),
            PALETTE[m],
            1.0,
            label=m,
        )
    tab = pd.DataFrame(
        {
            "nominal": [f"{x:.2f}" for x in h["level"]],
            "hier": [f"{x:.3f}" for x in h["holdout_coverage"]],
            "Wilson 95%": [
                f"[{a:.3f}, {b:.3f}]"
                for a, b in zip(h["holdout_wilson_lo"], h["holdout_wilson_hi"], strict=True)
            ],
            "day-bootstrap 95%": [
                f"[{a:.3f}, {b:.3f}]"
                for a, b in zip(h["holdout_boot_lo"], h["holdout_boot_hi"], strict=True)
            ],
            "n": h["holdout_n"].astype(int),
        }
    )
    return (
        '<p class="note">Hold-out coverage of the observed trade spread over the walk-forward '
        "window. Error bars: day-block bootstrap 95% intervals (days are resampled, so same-day "
        "correlated misses are not counted as independent).</p>"
        + c.svg()
        + d.svg()
        + '<div class="scroll" style="max-height:300px">'
        + _table(tab)
        + "</div>"
    )


def _coverage_groups(bt: dict[str, pd.DataFrame]) -> str:
    hc = bt["coverage_holdout"]
    h = hc[(hc["method"] == "hier") & (hc["dimension"] == "staleness")]
    groups = [g for g in (*GROUPS, ILLIQUID_LABEL) if g in set(h["group"])]
    c = Chart(
        (-0.6, len(groups) - 0.4),
        (0.5, 1.0),
        title="hier: 90% hold-out coverage by staleness group",
        x_label="business days since the previous trade",
        y_label="coverage",
        height=280,
        x_ticks=[(i, _short(g)) for i, g in enumerate(groups)],
    )
    c.hline(0.9, "#c53030")
    h90 = h[h["level"] == 0.9].set_index("group")
    for i, g in enumerate(groups):
        rg = h90.loc[g]
        c.bar(i, 0.55, num(rg["coverage"]), "#90cdf4", base=0.5)
        c.errorbars([i], [num(rg["boot_lo"])], [num(rg["boot_hi"])], "#1a365d", 6)
    c.legend(("line", "#c53030", "nominal 0.90"))
    c.legend(("line", "#1a365d", "day-bootstrap 95%"))
    rows = []
    for g in groups:
        for r in h[h["group"] == g].sort_values("level").itertuples():
            rows.append(
                {
                    "group": g,
                    "level": f"{r.level:.2f}",
                    "n": int(num(r.n)),
                    "coverage": f"{r.coverage:.3f}",
                    "Wilson 95%": f"[{r.wilson_lo:.3f}, {r.wilson_hi:.3f}]",
                    "day-bootstrap 95%": f"[{r.boot_lo:.3f}, {r.boot_hi:.3f}]",
                    "spread width bp, mean / median": (
                        f"{r.width_spread_bp_mean:.1f} / {r.width_spread_bp_median:.1f}"
                    ),
                }
            )
    return (
        c.svg()
        + '<div class="scroll" style="max-height:300px">'
        + _table(pd.DataFrame(rows), left=("group",))
        + "</div>"
    )


def _error_groups(bt: dict[str, pd.DataFrame]) -> str:
    acc = bt["accuracy_holdout"]
    a = acc[acc["dimension"].isin(["all", "staleness"])]
    groups = ["all", *[g for g in (*GROUPS, ILLIQUID_LABEL) if g in set(a["group"])]]
    methods = [m for m in ("hier", "last_spread", "last_price", "matrix") if m in set(a["method"])]
    top = float(a["mae_bp"].max()) * 1.1 if len(a) else 1.0
    c = Chart(
        (-0.6, len(groups) - 0.4),
        (0, top),
        title="Hold-out MAE by staleness group",
        x_label="business days since the previous trade",
        y_label="MAE (bp)",
        height=300,
        x_ticks=[(i, _short(g)) for i, g in enumerate(groups)],
    )
    width = 0.8 / max(len(methods), 1)
    for j, m in enumerate(methods):
        sub = a[a["method"] == m].set_index("group")
        for i, g in enumerate(groups):
            if g in sub.index:
                c.bar(
                    i - 0.4 + width * (j + 0.5),
                    width * 0.9,
                    num(sub.loc[g, "mae_bp"]),
                    PALETTE[m],
                )
        c.legend(("bar", PALETTE[m], m))
    piv = a.pivot_table(index="group", columns="method", values="mae_bp").reindex(groups)
    n = a[a["method"] == methods[0]].set_index("group")["n"].reindex(groups)
    tab = pd.DataFrame(
        {
            "group": groups,
            "n": n.astype("Int64").to_list(),
            **{f"{m} MAE bp": [f"{x:.2f}" for x in piv[m]] for m in methods},
        }
    )
    return c.svg() + _table(tab, left=("group",))


def _events(bt: dict[str, pd.DataFrame], stress: pd.DataFrame | None) -> str:
    series = []
    ew = bt.get("event_windows")
    if ew is not None and len(ew):
        for et in pd.unique(ew["event_type"]):
            s = ew[(ew["event_type"] == et) & (ew["method"] == "hier")].sort_values("offset")
            series.append((f"baseline: {et}", s))
    if stress is not None and len(stress):
        s = stress[
            (stress["event_type"] == "credit_stress") & (stress["method"] == "hier")
        ].sort_values("offset")
        series.append(("credit_stress scenario (3x jump)", s))
    if not series:
        return "<p class='note'>No market-wide simulator events in the evaluation window.</p>"
    lo = min(float(s["roll_cov_90"].min()) for _, s in series)
    offs = pd.concat([s["offset"] for _, s in series])
    c = Chart(
        (float(offs.min()), float(offs.max())),
        (min(lo, 0.8) - 0.02, 1.01),
        title="hier: rolling 10-day 90% coverage by business days from the event",
        x_label="business days from the event",
        y_label="rolling coverage",
        height=300,
    )
    c.hline(0.9, "#c53030")
    c.vline(0, label="event day")
    colors = ["#2b6cb0", "#dd6b20", "#805ad5", "#2f855a"]
    for (name, s), col in zip(series, colors, strict=False):
        c.line(s["offset"].tolist(), s["roll_cov_90"].tolist(), col, 1.8, label=name)
    rows = []
    for name, s in series:
        d0 = s[s["offset"] == 0]
        post = s[(s["offset"] >= 1) & (s["offset"] <= 5)]
        rows.append(
            {
                "event": name,
                "day-0 coverage": f"{float(d0['cov_90'].iloc[0]):.3f}" if len(d0) else "",
                "days +1 to +5 coverage": (
                    f"{post['hits_90'].sum() / max(post['n_90'].sum(), 1):.3f}"
                ),
                "day-0 MAE bp": f"{float(d0['mae_bp'].iloc[0]):.1f}" if len(d0) else "",
                "minimum rolling coverage": f"{float(s['roll_cov_90'].min()):.3f}",
            }
        )
    return (
        '<p class="note">The market-wide events of the simulator: a risk-free rate shock (the '
        "engine refits the curve daily, so spreads are unaffected) and a one-day credit factor "
        "jump. The daily level index absorbs most of a jump on the day; the stress factor widens "
        "intervals afterwards.</p>" + c.svg() + _table(pd.DataFrame(rows), left=("event",))
    )


def _data_quality(dq: dict[str, Any]) -> str:
    rows: list[tuple[str, Any]] = [
        ("structural errors", dq.get("structural_error_count", 0)),
        ("quarantined rows", dq.get("quarantined_count", 0)),
        ("exact duplicates removed", sum(dq.get("duplicates_removed", {}).values())),
    ]
    rows += [(f"  quarantined: {k}", v) for k, v in dq.get("quarantined_by_reason", {}).items()]
    rows += [(f"  duplicates in {k}", v) for k, v in dq.get("duplicates_removed", {}).items() if v]
    out = _kv(rows)
    q = dq.get("quarantined", [])
    if q:
        out += "<h3>Quarantined rows (first 50)</h3>" + _table(
            pd.DataFrame(q[:50]), left=("file", "key", "reason")
        )
    return out


def _quote(q: dict[str, Any]) -> str:
    verdict = str(q.get("verdict", ""))
    rows = [
        ("bond", q.get("isin")),
        ("as of", q.get("asof")),
        ("quoted clean price", _num(q.get("clean_price"), 4)),
        ("model clean price", _num(q.get("model_clean_price"), 4)),
        (
            "90% clean-price range",
            f"{_num(q.get('price_lo_90'), 4)} to {_num(q.get('price_hi_90'), 4)}",
        ),
        ("quote spread bp", _num(q.get("quote_spread"), 1, 1e4)),
        ("model spread bp", _num(q.get("model_spread"), 1, 1e4)),
        ("conformal p-value", _num(q.get("p_value"), 4)),
        ("calibration group / n", f"{q.get('calib_group')} / {q.get('calib_n')}"),
    ]
    return (
        f'<p class="note">{_e(q.get("description", ""))}</p>'
        + _kv(rows)
        + f'<p>Verdict: <span class="verdict-{_e(verdict)}">{_e(verdict)}</span> '
        "(suspicious when p &lt;= 0.05).</p>"
    )


def build_report(ctx: ReportContext) -> str:
    """The complete HTML document."""
    parts: list[tuple[str, str]] = [
        ("summary", _summary(ctx)),
        ("valuations", _valuations(ctx.valuations)),
    ]
    if ctx.fans:
        parts.append(
            (
                "fans",
                '<p class="note">The three most stale bonds whose last trade falls inside the '
                "120-day window: point estimate with 50% and 90% clean-price bands, trade "
                "prints as dots and, for simulated data, the fair value. The bands widen "
                "with the time since the last print.</p>"
                + '<div class="grid2">'
                + "".join(_fan_chart(f) for f in ctx.fans)
                + "</div>",
            )
        )
    if ctx.backtest is not None:
        parts += [
            ("calibration", _calibration(ctx.backtest)),
            ("coverage_groups", _coverage_groups(ctx.backtest)),
            ("error_groups", _error_groups(ctx.backtest)),
            ("events", _events(ctx.backtest, ctx.stress_events)),
        ]
    parts.append(("data_quality", _data_quality(ctx.data_quality)))
    if ctx.quote is not None:
        parts.append(("quote", _quote(ctx.quote)))
    nav = "".join(f'<a href="#{k}">{_e(SECTION_TITLES[k])}</a>' for k, _ in parts)
    body = "".join(_section(k, inner) for k, inner in parts)
    meta = json.dumps({"sections": [k for k, _ in parts]})
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_e(ctx.title)}</title><style>{CSS}</style></head><body>"
        f"<header><h1>{_e(ctx.title)}</h1><p>{_e(ctx.run.get('as of', ''))} | "
        f"{_e(ctx.run.get('data', ''))}</p></header><main><nav>{nav}</nav>{body}</main>"
        f'<script type="application/json" id="report-meta">{meta}</script>'
        f"<script>{JS}</script></body></html>"
    )
