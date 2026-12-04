"""Minimal inline-SVG charts for the self-contained report (no external resources).

x and y are plain floats; dates are passed as day ordinals with ``x_dates=True`` so the axis
prints ISO dates. Every element is escaped text or numbers, so the output is safe to inline.
"""

from __future__ import annotations

import datetime as dt
import html
import itertools
import math
from collections.abc import Sequence

PALETTE = {
    "hier": "#2b6cb0",
    "last_spread": "#dd6b20",
    "last_price": "#805ad5",
    "matrix": "#718096",
    "fair": "#2f855a",
    "trade": "#1a202c",
    "nominal": "#a0aec0",
}


def nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    """About n round tick values covering [lo, hi]."""
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
        return [lo] if math.isfinite(lo) else []
    raw = (hi - lo) / max(n, 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.ceil(lo / step) * step
    out = []
    x = start
    while x <= hi + 1e-9 * step:
        out.append(round(x, 10))
        x += step
    return out


def _fmt(v: float) -> str:
    return f"{v:.1f}"


def tick_decimals(ticks: list[float]) -> int:
    """Decimals needed so that consecutive tick labels differ (0 to 4)."""
    if len(ticks) < 2:
        return 2
    step = min(abs(b - a) for a, b in itertools.pairwise(ticks))
    for d in range(5):
        if abs(round(step, d) - step) < 1e-9 * max(1.0, abs(step)):
            return d
    return 4


class Chart:
    """One x-y chart with bands, lines, points, error bars, bars and a legend."""

    def __init__(
        self,
        x_range: tuple[float, float],
        y_range: tuple[float, float],
        title: str = "",
        x_label: str = "",
        y_label: str = "",
        x_dates: bool = False,
        width: int = 720,
        height: int = 300,
        x_ticks: list[tuple[float, str]] | None = None,
    ) -> None:
        self.w, self.h = width, height
        self.ml, self.mr, self.mt, self.mb = 64, 16, 46, 46
        x0, x1 = x_range
        y0, y1 = y_range
        if x1 <= x0:
            x0, x1 = x0 - 1, x1 + 1
        if y1 <= y0:
            y0, y1 = y0 - 1, y1 + 1
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
        self.title, self.x_label, self.y_label, self.x_dates = title, x_label, y_label, x_dates
        self.custom_ticks = x_ticks
        self.items: list[str] = []
        self.legend_items: list[tuple[str, str, str]] = []

    def px(self, x: float) -> float:
        return self.ml + (x - self.x0) / (self.x1 - self.x0) * (self.w - self.ml - self.mr)

    def py(self, y: float) -> float:
        return self.mt + (self.y1 - y) / (self.y1 - self.y0) * (self.h - self.mt - self.mb)

    def _ok(self, *v: float) -> bool:
        return all(isinstance(a, int | float) and math.isfinite(a) for a in v)

    def band(
        self,
        xs: Sequence[float],
        lo: Sequence[float],
        hi: Sequence[float],
        color: str,
        opacity: float = 0.2,
        label: str | None = None,
    ) -> None:
        pts = [(x, a, b) for x, a, b in zip(xs, lo, hi, strict=True) if self._ok(x, a, b)]
        if len(pts) < 2:
            return
        upper = " ".join(f"{_fmt(self.px(x))},{_fmt(self.py(b))}" for x, _, b in pts)
        lower = " ".join(f"{_fmt(self.px(x))},{_fmt(self.py(a))}" for x, a, _ in reversed(pts))
        self.items.append(
            f'<polygon points="{upper} {lower}" fill="{color}" fill-opacity="{opacity}" '
            'stroke="none"/>'
        )
        if label:
            self.legend_items.append(("band", color, label))

    def line(
        self,
        xs: Sequence[float],
        ys: Sequence[float],
        color: str,
        width: float = 1.8,
        dash: str | None = None,
        label: str | None = None,
    ) -> None:
        segs: list[list[tuple[float, float]]] = [[]]
        for x, y in zip(xs, ys, strict=True):
            if self._ok(x, y):
                segs[-1].append((x, y))
            elif segs[-1]:
                segs.append([])
        d = ' stroke-dasharray="' + dash + '"' if dash else ""
        for seg in segs:
            if len(seg) >= 2:
                pts = " ".join(f"{_fmt(self.px(x))},{_fmt(self.py(y))}" for x, y in seg)
                self.items.append(
                    f'<polyline points="{pts}" fill="none" stroke="{color}" '
                    f'stroke-width="{width}"{d}/>'
                )
        if label:
            self.legend_items.append(("line", color, label))

    def points(
        self,
        xs: Sequence[float],
        ys: Sequence[float],
        color: str,
        r: float = 3.0,
        label: str | None = None,
        hollow: bool = False,
    ) -> None:
        fill = "none" if hollow else color
        for x, y in zip(xs, ys, strict=True):
            if self._ok(x, y):
                self.items.append(
                    f'<circle cx="{_fmt(self.px(x))}" cy="{_fmt(self.py(y))}" r="{r}" '
                    f'fill="{fill}" stroke="{color}" stroke-width="1.2"/>'
                )
        if label:
            self.legend_items.append(("point", color, label))

    def errorbars(
        self,
        xs: Sequence[float],
        lo: Sequence[float],
        hi: Sequence[float],
        color: str,
        cap: float = 3.0,
    ) -> None:
        for x, a, b in zip(xs, lo, hi, strict=True):
            if self._ok(x, a, b):
                xp, ya, yb = self.px(x), self.py(a), self.py(b)
                self.items.append(
                    f'<path d="M{_fmt(xp)},{_fmt(ya)}V{_fmt(yb)}M{_fmt(xp - cap)},{_fmt(ya)}'
                    f'H{_fmt(xp + cap)}M{_fmt(xp - cap)},{_fmt(yb)}H{_fmt(xp + cap)}" '
                    f'stroke="{color}" stroke-width="1.2" fill="none"/>'
                )

    def bar(self, x: float, width: float, y: float, color: str, base: float = 0.0) -> None:
        if not self._ok(x, y):
            return
        x0, x1 = self.px(x - width / 2), self.px(x + width / 2)
        top, bottom = self.py(max(y, base)), self.py(min(y, base))
        self.items.append(
            f'<rect x="{_fmt(x0)}" y="{_fmt(top)}" width="{_fmt(x1 - x0)}" '
            f'height="{_fmt(max(bottom - top, 0.5))}" fill="{color}"/>'
        )

    def vline(self, x: float, color: str = "#a0aec0", dash: str = "4 3", label: str = "") -> None:
        if not self._ok(x):
            return
        xp = self.px(x)
        self.items.append(
            f'<line x1="{_fmt(xp)}" x2="{_fmt(xp)}" y1="{self.mt}" y2="{self.h - self.mb}" '
            f'stroke="{color}" stroke-dasharray="{dash}"/>'
        )
        if label:
            self.items.append(
                f'<text x="{_fmt(xp + 3)}" y="{self.mt + 11}" class="ann">'
                f"{html.escape(label)}</text>"
            )

    def hline(self, y: float, color: str = "#a0aec0", dash: str = "4 3") -> None:
        if self._ok(y):
            yp = self.py(y)
            self.items.append(
                f'<line x1="{self.ml}" x2="{self.w - self.mr}" y1="{_fmt(yp)}" y2="{_fmt(yp)}" '
                f'stroke="{color}" stroke-dasharray="{dash}"/>'
            )

    def legend(self, item: tuple[str, str, str]) -> None:
        self.legend_items.append(item)

    def _x_ticks(self) -> list[tuple[float, str]]:
        if self.custom_ticks is not None:
            return self.custom_ticks
        if not self.x_dates:
            ticks = nice_ticks(self.x0, self.x1, 6)
            dec = tick_decimals(ticks)
            return [(t, f"{t:.{dec}f}") for t in ticks]
        span = self.x1 - self.x0
        step = max(1, round(span / 5))
        dated: list[tuple[float, str]] = []
        t = self.x0
        while t <= self.x1 + 0.5:
            dated.append((t, dt.date.fromordinal(round(t)).isoformat()))
            t += step
        return dated

    def svg(self) -> str:
        w, h, ml, mr, mt, mb = self.w, self.h, self.ml, self.mr, self.mt, self.mb
        parts = [
            f'<svg viewBox="0 0 {w} {h}" '
            f'width="100%" role="img" aria-label="{html.escape(self.title)}">'
        ]
        parts.append(
            f'<rect x="{ml}" y="{mt}" width="{w - ml - mr}" height="{h - mt - mb}" '
            'fill="#ffffff" stroke="#cbd5e0"/>'
        )
        y_ticks = nice_ticks(self.y0, self.y1, 5)
        y_dec = tick_decimals(y_ticks)
        for t in y_ticks:
            yp = self.py(t)
            parts.append(
                f'<line x1="{ml}" x2="{w - mr}" y1="{_fmt(yp)}" y2="{_fmt(yp)}" stroke="#edf2f7"/>'
            )
            parts.append(
                f'<text x="{ml - 6}" y="{_fmt(yp + 4)}" class="tick" '
                f'text-anchor="end">{t:.{y_dec}f}</text>'
            )
        for t, lab in self._x_ticks():
            xp = self.px(t)
            parts.append(
                f'<line x1="{_fmt(xp)}" x2="{_fmt(xp)}" y1="{h - mb}" y2="{h - mb + 4}" '
                'stroke="#718096"/>'
            )
            parts.append(
                f'<text x="{_fmt(xp)}" y="{h - mb + 16}" class="tick" '
                f'text-anchor="middle">{html.escape(lab)}</text>'
            )
        parts += self.items
        if self.title:
            parts.append(f'<text x="{ml}" y="18" class="ctitle">{html.escape(self.title)}</text>')
        if self.x_label:
            parts.append(
                f'<text x="{(ml + w - mr) / 2:.1f}" y="{h - 8}" class="axis" '
                f'text-anchor="middle">{html.escape(self.x_label)}</text>'
            )
        if self.y_label:
            parts.append(
                f'<text transform="translate(14,{(mt + h - mb) / 2:.1f}) rotate(-90)" '
                f'class="axis" text-anchor="middle">{html.escape(self.y_label)}</text>'
            )
        # Legend: one row in the top margin, right-aligned, so it never covers the data.
        x = w - mr
        for kind, color, label in reversed(self.legend_items):
            y = 34
            x -= 7 * len(label)
            parts.append(f'<text x="{x:.0f}" y="{y + 4}" class="leg">{html.escape(label)}</text>')
            x -= 22
            if kind == "band":
                parts.append(
                    f'<rect x="{x:.0f}" y="{y - 5}" width="16" height="10" '
                    f'fill="{color}" fill-opacity="0.3"/>'
                )
            elif kind == "bar":
                parts.append(
                    f'<rect x="{x:.0f}" y="{y - 5}" width="16" height="10" fill="{color}"/>'
                )
            elif kind == "point":
                parts.append(f'<circle cx="{x + 8:.0f}" cy="{y}" r="3.5" fill="{color}"/>')
            else:
                parts.append(
                    f'<line x1="{x:.0f}" x2="{x + 16:.0f}" y1="{y}" y2="{y}" '
                    f'stroke="{color}" stroke-width="2"/>'
                )
            x -= 14
        parts.append("</svg>")
        return "".join(parts)
