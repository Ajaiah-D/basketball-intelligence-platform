"""Plotly chart constructors, styled to the app theme.

House chart rules: one axis per chart, 2px lines, recessive hairline grid,
categorical hues in fixed slot order, emphasis = accent + de-emphasis gray,
diverging = blue/red around a zero baseline, hover tooltips on every mark.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from core.fmt import ordinal

from . import payroll
from . import theme as T
from .stats import ShootingRank

PLOTLY_CONFIG = {"displayModeBar": False}


def _layout(**overrides) -> dict:
    base = {
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"family": T.FONT, "color": T.CHART.INK_2, "size": 13},
        "margin": {"l": 8, "r": 8, "t": 28, "b": 8},
        # the modebar is hidden, so a drag/pinch zoom would be unrecoverable -
        # every chart is a fixed view (overriding axes must keep fixedrange)
        "dragmode": False,
        # automargin lets plotly reserve room for tick labels and titles. The
        # explicit margin above otherwise wins and clips them: without this a
        # y axis reading 10..50 renders as a column of "0"s. Any chart that
        # replaces these axis dicts wholesale has to set it again.
        "xaxis": {
            "gridcolor": T.CHART.GRID,
            "zerolinecolor": T.CHART.BASELINE,
            "linecolor": T.CHART.BASELINE,
            "tickfont": {"color": T.CHART.MUTED, "size": 12},
            "fixedrange": True,
            "automargin": True,
        },
        "yaxis": {
            "gridcolor": T.CHART.GRID,
            "zerolinecolor": T.CHART.BASELINE,
            "linecolor": T.CHART.BASELINE,
            "tickfont": {"color": T.CHART.MUTED, "size": 12},
            "fixedrange": True,
            "automargin": True,
        },
        "hoverlabel": {
            "bgcolor": T.CHART.SURFACE,
            "bordercolor": T.CHART.BORDER,
            "font": {"family": T.FONT, "color": T.CHART.INK},
        },
        "legend": {
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "x": 0,
            "font": {"color": T.CHART.INK_2},
        },
        "height": 320,
    }
    base.update(overrides)
    return base


def hot_cold_colors(values: pd.Series, average: float) -> list[str]:
    """Each value's bar colour: T.HOT at or above `average`, T.COLD below.
    With no average (NaN) the values' own mean stands in. A missing value
    gets COLD; it draws no bar, so the colour is never seen."""
    if average != average:
        average = float(values.mean())
    return [T.HOT if v == v and v >= average else T.COLD for v in values]


def legend_key(fig: go.Figure, name: str, color: str) -> None:
    """A legend entry for a colour the bars wear, from a trace with no
    points of its own."""
    fig.add_bar(x=[None], y=[None], name=name, marker={"color": color}, hoverinfo="skip")


def career_trend(
    seasons_df: pd.DataFrame, stat: str, label: str, weight: str = "gp", as_rate: bool = False
) -> go.Figure:
    """Per-season values (bars, or dots for a rate: red for a season at or
    above his career average, blue below it) + weighted career average to
    date (the near-white line). seasons_df comes from data.players.player_season_breakdown.

    `weight` is what the running average is weighted by. Games played is
    right for per-game stats; a percentage like TS% has to be weighted by
    the attempts behind it, or a 20-game season counts the same as an
    80-game one. Seasons where the stat is missing (the source has no field
    goal attempts before 1985-86) are dropped rather than shown as zero,
    which would draw a career-long collapse that never happened.

    `as_rate` switches the season values from bars to dots. A percentage
    lives in a narrow band (a career of true shooting might run 51 to 64),
    and a bar has to start at zero or it misstates the magnitude, which
    leaves the whole story squeezed into the top of the panel. Dots carry no
    length to misread, so the axis can close in on the range instead."""
    df = seasons_df.copy()
    df = df[df[stat].notna()]
    if df.empty:
        return _empty(f"No {label} data for these seasons")
    w = df[weight] if weight in df else df["gp"]
    df["cum"] = (df[stat] * w).cumsum() / w.cumsum()
    # Hot and cold seasons against the whole career's weighted average (the
    # line's last point), not the average to date: an early season would
    # otherwise be judged against itself.
    colors = hot_cold_colors(df[stat], float(df["cum"].iloc[-1]))
    fig = go.Figure()
    hover = "%{x} (%{customdata[0]}, %{customdata[1]} GP)<br>%{y:.1f} " + label + "<extra></extra>"
    if as_rate:
        fig.add_scatter(
            x=df["season"],
            y=df[stat],
            name=label,
            mode="markers",
            showlegend=False,
            marker={"color": colors, "size": 10, "line": {"color": T.CHART.SURFACE, "width": 2}},
            customdata=df[["team", "gp"]],
            hovertemplate=hover,
        )
    else:
        fig.add_bar(
            x=df["season"],
            y=df[stat],
            name=label,
            showlegend=False,
            marker={"color": colors},
            customdata=df[["team", "gp"]],
            hovertemplate=hover,
        )
    fig.add_scatter(
        x=df["season"],
        y=df["cum"],
        name="Career avg to date",
        mode="lines",
        line={"color": T.CHART.INK, "width": 2},
        hovertemplate="Career avg: %{y:.1f}<extra></extra>",
    )
    last = df.iloc[-1]
    fig.add_annotation(
        x=last["season"],
        y=last["cum"],
        text=f"{last['cum']:.1f}",
        showarrow=False,
        xshift=26,
        font={"color": T.CHART.INK, "size": 12},
    )
    # season labels like "1984-85" parse as dates unless forced categorical
    xaxis: dict = {
        "type": "category",
        "gridcolor": T.CHART.GRID,
        "linecolor": T.CHART.BASELINE,
        "tickfont": {"color": T.CHART.MUTED},
        "fixedrange": True,
        "automargin": True,
    }
    # A long career always turns its labels. A shorter one leaves the angle
    # unset, which plotly takes as "turn them only if they would collide":
    # nine seasons do on a phone but not on a laptop.
    if len(df) > 14:
        xaxis["tickangle"] = -45
    if as_rate:
        for name, color in (("Above career avg", T.HOT), ("Below career avg", T.COLD)):
            fig.add_scatter(
                x=[None],
                y=[None],
                name=name,
                mode="markers",
                marker={"color": color, "size": 10},
                hoverinfo="skip",
            )
    else:
        legend_key(fig, "Above career avg", T.HOT)
        legend_key(fig, "Below career avg", T.COLD)
    layout = {"hovermode": "x unified", "bargap": 0.45, "barmode": "overlay", "xaxis": xaxis}
    if as_rate:
        lo = min(df[stat].min(), df["cum"].min())
        hi = max(df[stat].max(), df["cum"].max())
        pad = max(2.0, (hi - lo) * 0.25)
        layout["yaxis"] = {
            "range": [lo - pad, hi + pad],
            "gridcolor": T.CHART.GRID,
            "tickfont": {"color": T.CHART.MUTED},
            "fixedrange": True,
            "automargin": True,
            "ticksuffix": "%",
        }
    fig.update_layout(**_layout(**layout))
    return fig


def _percentile_meters(
    names: list[str], pcts: list[float], texts: list[str], hovers: list[str], axis_title: str
) -> go.Figure:
    """One row per stat: the stat's name and `texts` label written above a
    bar on a 0-100 track, with a mark at the 50th percentile.

    The label sits above the bar, not past its end: a label like "47.6 on
    22.8/g · league 47.0 · 61st" past a 90th-percentile bar needs more room
    than a phone-width chart has, and plotly would cut it off. Above the bar
    it always has the chart's full width. The rows are plotted at numeric y
    positions (0 at the top) so the labels and marks can be placed in the
    same units as the bars."""
    rows = list(range(len(names)))
    bar = 0.32  # bar thickness, in rows
    fig = go.Figure()
    # The track shows where 100 is, so a short bar reads as short.
    fig.add_bar(
        y=rows,
        x=[100] * len(rows),
        orientation="h",
        width=bar,
        marker={"color": T.CHART.GRID},
        hoverinfo="skip",
        showlegend=False,
    )
    fig.add_bar(
        y=rows,
        x=pcts,
        orientation="h",
        width=bar,
        marker={"color": T.ACCENT},
        # Carried on the bar for the hover; drawn by the annotations below.
        text=texts,
        textposition="none",
        hovertext=hovers,
        hovertemplate="%{hovertext}<extra></extra>",
        showlegend=False,
    )
    for y, name, text in zip(rows, names, texts, strict=True):
        fig.add_annotation(
            x=0,
            y=y - bar / 2,
            xanchor="left",
            yanchor="bottom",
            yshift=3,
            showarrow=False,
            text=f'<b><span style="color:{T.CHART.INK}">{name}</span></b>&nbsp;&nbsp;{text}',
            font={"color": T.CHART.INK_2, "size": 13},
        )
        fig.add_shape(
            type="line",
            x0=50,
            x1=50,
            y0=y - bar * 0.8,
            y1=y + bar * 0.8,
            line={"color": T.CHART.MUTED, "width": 2},
        )
    fig.update_layout(
        **_layout(
            barmode="overlay",
            height=56 * len(rows) + 70,
            margin={"l": 8, "r": 8, "t": 8, "b": 8},
            xaxis={
                # A hair past 100, or plotly drops the 100 tick at the edge.
                "range": [0, 101],
                "showgrid": False,
                "zeroline": False,
                "tickvals": [0, 25, 50, 75, 100],
                "tickfont": {"color": T.CHART.MUTED, "size": 12},
                "title": {"text": axis_title, "font": {"color": T.CHART.MUTED, "size": 12}},
                "fixedrange": True,
                "automargin": True,
            },
            yaxis={
                # Reversed, so the first row is on top; the extra room above
                # it is for its label.
                "range": [len(rows) - 0.5, -0.95],
                "visible": False,
                "fixedrange": True,
            },
        )
    )
    return fig


def shooting_percentiles_chart(rows: list[ShootingRank]) -> go.Figure:
    """Where a player's shooting ranks among qualified shooters, one row per
    percentage. Each label carries what the percentile alone leaves out: the
    percentage itself, the attempts behind it (a hot % on tiny volume shows
    as such) and the league's figure."""
    if not rows:
        return _empty("Too few attempts to rank against qualified shooters")

    def label(r: ShootingRank) -> str:
        value = f"{r.value:.1f}"
        if r.attempts_pg is not None:
            value += f" on {r.attempts_pg:.1f}/g"
        parts = [value]
        if r.league is not None:
            parts.append(f"league {r.league:.1f}")
        parts.append(ordinal(round(r.percentile)))
        return " · ".join(parts)

    return _percentile_meters(
        [r.label for r in rows],
        [r.percentile for r in rows],
        [label(r) for r in rows],
        [
            f"{r.label}: {r.value:.1f}, better than {r.percentile:.0f}% of qualified shooters"
            for r in rows
        ],
        "Percentile among qualified shooters",
    )


def team_margins(games: pd.DataFrame) -> go.Figure:
    """Per-game scoring margin, diverging around zero (blue win / red loss)."""
    df = games.copy()
    df["margin"] = df["points"] - df["opp_points"]
    colors = [T.DIVERGE_POS if m > 0 else T.DIVERGE_NEG for m in df["margin"]]
    fig = go.Figure()
    fig.add_bar(
        x=df["game_date"],
        y=df["margin"],
        marker={"color": colors},
        customdata=df[["opponent", "points", "opp_points"]],
        hovertemplate=(
            "%{x|%b %d} vs %{customdata[0]}<br>"
            "%{customdata[1]}-%{customdata[2]} (%{y:+})<extra></extra>"
        ),
    )
    fig.add_hline(y=0, line_color=T.CHART.BASELINE, line_width=1)
    fig.update_layout(**_layout(bargap=0.35, showlegend=False))
    return fig


def game_worm(pbp: pd.DataFrame, home: str, away: str) -> go.Figure:
    """Game flow: score margin (home - away) over game time. Diverging fill."""
    df = pbp.copy()
    clk = df["game_clock"].str.extract(r"PT(\d+)M([\d.]+)S")
    remaining = clk[0].astype(float) * 60 + clk[1].astype(float)
    # Elapsed = seconds in completed periods (12-min quarters, 5-min OTs)
    # plus time used in the current period.
    period = df["period"]
    prior_secs = ((period.clip(upper=4) - 1) * 720).where(period <= 4, 2880 + (period - 5) * 300)
    period_len = period.map(lambda p: 720 if p <= 4 else 300)
    df["elapsed_min"] = (prior_secs + (period_len - remaining)) / 60

    df = df.dropna(subset=["elapsed_min"]).copy()
    df["margin"] = (df["score_home"] - df["score_away"]).ffill().fillna(0)
    df = df.drop_duplicates(subset="elapsed_min", keep="last")

    fig = go.Figure()
    fig.add_scatter(
        x=df["elapsed_min"],
        y=df["margin"].clip(lower=0),
        name=f"{home} lead",
        mode="lines",
        line={"width": 0},
        fill="tozeroy",
        fillcolor=T.rgba(T.DIVERGE_POS, 0.45),
        hoverinfo="skip",
    )
    fig.add_scatter(
        x=df["elapsed_min"],
        y=df["margin"].clip(upper=0),
        name=f"{away} lead",
        mode="lines",
        line={"width": 0},
        fill="tozeroy",
        fillcolor=T.rgba(T.DIVERGE_NEG, 0.45),
        hoverinfo="skip",
    )
    fig.add_scatter(
        x=df["elapsed_min"],
        y=df["margin"],
        name="Margin",
        mode="lines",
        line={"color": T.CHART.INK_2, "width": 2},
        showlegend=False,
        customdata=df[["score_home", "score_away"]],
        hovertemplate=(
            "Q%{text} · %{x:.0f} min<br>"
            f"{home} %{{customdata[0]}} - {away} %{{customdata[1]}}"
            "<extra></extra>"
        ),
        text=df["period"],
    )
    for qend in (12, 24, 36, 48):
        if df["elapsed_min"].max() >= qend - 1:
            fig.add_vline(x=qend, line_color=T.CHART.GRID, line_width=1)
    fig.add_hline(y=0, line_color=T.CHART.BASELINE, line_width=1)
    fig.update_layout(
        **_layout(
            hovermode="x unified",
            height=300,
            xaxis={
                "title": {"text": "Game time (min)", "font": {"color": T.CHART.MUTED}},
                "gridcolor": "rgba(0,0,0,0)",
                "zerolinecolor": T.CHART.BASELINE,
                "tickfont": {"color": T.CHART.MUTED},
                "fixedrange": True,
                "automargin": True,
            },
            yaxis={
                "title": {
                    "text": f"← {away}   margin   {home} →",
                    "font": {"color": T.CHART.MUTED},
                },
                "gridcolor": T.CHART.GRID,
                "tickfont": {"color": T.CHART.MUTED},
                "fixedrange": True,
                "automargin": True,
            },
        )
    )
    return fig


def _court_shapes() -> list[dict]:
    """Half-court in PBP legacy coordinates: tenths of feet, hoop at (0,0),
    baseline at y=-47.5, halfcourt at y=422.5."""
    line = {"color": T.CHART.BASELINE, "width": 1.5}
    shapes: list[dict] = [
        # boundary
        {"type": "rect", "x0": -250, "y0": -47.5, "x1": 250, "y1": 422.5, "line": line},
        # paint (outer and inner)
        {"type": "rect", "x0": -80, "y0": -47.5, "x1": 80, "y1": 142.5, "line": line},
        {"type": "rect", "x0": -60, "y0": -47.5, "x1": 60, "y1": 142.5, "line": line},
        # backboard + hoop
        {
            "type": "line",
            "x0": -30,
            "y0": -7.5,
            "x1": 30,
            "y1": -7.5,
            "line": {"color": T.CHART.INK_2, "width": 2},
        },
        {
            "type": "circle",
            "x0": -7.5,
            "y0": -7.5,
            "x1": 7.5,
            "y1": 7.5,
            "line": {"color": T.CHART.INK_2, "width": 1.5},
        },
        # free-throw circle
        {"type": "circle", "x0": -60, "y0": 82.5, "x1": 60, "y1": 202.5, "line": line},
        # restricted area arc
        {
            "type": "path",
            "path": "M -40 0 C -40 22, -22 40, 0 40 C 22 40, 40 22, 40 0",
            "line": line,
        },
        # 3pt: corner lines + arc (r=237.5, corners at x=+/-220, y<=89.5)
        {"type": "line", "x0": -220, "y0": -47.5, "x1": -220, "y1": 89.5, "line": line},
        {"type": "line", "x0": 220, "y0": -47.5, "x1": 220, "y1": 89.5, "line": line},
        {"type": "path", "path": "M -220 89.5 C -135 235, 135 235, 220 89.5", "line": line},
        # center circle
        {
            "type": "path",
            "path": "M -60 422.5 C -60 389, -33 362.5, 0 362.5 C 33 362.5, 60 389, 60 422.5",
            "line": line,
        },
    ]
    return shapes


def shot_chart(pbp: pd.DataFrame, home: str, away: str) -> go.Figure:
    """All field-goal attempts for one game on a half court, colored by
    team (team identity colors); made = filled dot, missed = open cross."""
    shots = pbp[pbp["is_field_goal"] & pbp["shot_x"].notna()].copy()
    shots["shot_y"] = shots["shot_y"].clip(upper=420)
    fig = go.Figure()
    for team, color in zip((away, home), T.team_mark_pair(away, home), strict=True):
        tshots = shots[shots["team_tricode"] == team]
        for result, symbol, filled in (("Made", "circle", True), ("Missed", "x-thin", False)):
            sub = tshots[tshots["shot_result"] == result]
            fig.add_scatter(
                x=sub["shot_x"],
                y=sub["shot_y"],
                mode="markers",
                name=f"{team} {result.lower()}",
                marker={
                    "symbol": symbol,
                    "size": 9 if filled else 8,
                    "color": color if filled else "rgba(0,0,0,0)",
                    "line": {"color": color, "width": 1.5},
                    "opacity": 0.9 if filled else 0.5,
                },
                customdata=sub[["player_name", "shot_distance_ft", "period"]],
                hovertemplate=(
                    "%{customdata[0]} - %{customdata[1]} ft (Q%{customdata[2]})"
                    "<extra>" + f"{team} {result.lower()}" + "</extra>"
                ),
            )
    fig.update_layout(
        **_layout(
            height=520,
            shapes=_court_shapes(),
            xaxis={"range": [-260, 260], "visible": False, "fixedrange": True},
            yaxis={
                "range": [-60, 440],
                "visible": False,
                "fixedrange": True,
                "scaleanchor": "x",
                "scaleratio": 1,
            },
            legend={
                "orientation": "h",
                "yanchor": "top",
                "y": -0.02,
                "x": 0.5,
                "xanchor": "center",
                "font": {"color": T.CHART.INK_2},
            },
            margin={"l": 8, "r": 8, "t": 8, "b": 8},
        )
    )
    return fig


def percentile_bars(
    rows: list[tuple[str, float, float]], axis_title: str = "Percentile among qualified players"
) -> go.Figure:
    """Where a player ranks among qualified peers, one row per metric.
    Each bar is a percentile (0-100), so metrics on different scales share
    one axis honestly. The raw value rides along as the label, because a
    percentile alone hides whether 90th means 38% or 44%. `axis_title` says
    who "qualified" is."""
    if not rows:
        return _empty("Not enough qualified players to rank against")
    return _percentile_meters(
        [r[0] for r in rows],
        [r[1] for r in rows],
        [f"{v:.1f} · {ordinal(round(p))}" for _, p, v in rows],
        [f"{m}: {v:.1f}, better than {p:.0f}% of qualified players" for m, p, v in rows],
        axis_title,
    )


# Background shading for team_finances_trend: which cap bracket a season
# falls in reads from color instead of cross-referencing the table's boolean
# columns. Bottom-to-top order - each fills up to the one before it via
# tonexty, which chains to whatever trace immediately precedes it in
# fig.data, not by name, so this order is load-bearing.
_ZONE_COLS = ["salary_cap", "luxury_tax", "first_apron", "second_apron"]
# Each band is tinted like the bracket it represents (payroll.LINES): under
# the cap green, cap-to-tax neutral (over the cap is normal), then tax,
# first apron and second apron in their line colors.
_ZONE_COLORS = [
    T.rgba(T.GOOD, 0.10),
    T.rgba(T.CHART.INK_2, 0.06),
    T.rgba(T.SERIES[3], 0.14),
    T.rgba(T.SERIES[1], 0.16),
]
_ZONE_CEILING_COLOR = T.rgba(T.CRITICAL, 0.20)


def team_finances_trend(
    team_df: pd.DataFrame, cap_df: pd.DataFrame, eras: list[tuple[str, str, str]] | None = None
) -> go.Figure:
    """One team's payroll (solid line) against league cap/tax/apron thresholds
    (dashed reference lines) across every season in team_df, with the cap/
    tax/apron brackets shaded so which one a season fell into reads at a
    glance.

    Seasons flagged payroll_likely_incomplete (a payroll figure the data
    does not support publishing - usually a real Basketball-Reference source
    gap, occasionally just an implausibly low total; mart_team_finances's
    payroll_incomplete_reason says which, and views/finances.py captions the
    two differently) are plotted as a gap in the payroll line, not a
    misleadingly low point: a season where the source simply doesn't have
    most of a team's salaries should never render as "this team spent almost
    nothing that year."

    `eras` is franchises.era_spans() output; with more than one era, each
    gets a label at its first season and a dotted line marks every change.
    """
    payroll_y = team_df["team_payroll"].where(~team_df["payroll_likely_incomplete"])
    if payroll_y.notna().sum() == 0:
        # A short-lived franchise whose only season(s) on record are all
        # flagged incomplete (e.g. KCK, one real season, that season
        # flagged) - an empty axis box would look broken; say why instead.
        return _empty(
            "No reliable payroll data for this team - every "
            "season on record has an incomplete source figure."
        )

    fig = go.Figure()
    fig.add_scatter(
        x=team_df["season"],
        y=payroll_y,
        name="Team payroll",
        mode="lines+markers",
        line={"color": T.ACCENT, "width": 2},
        connectgaps=False,
        hovertemplate="%{x}<br>$%{y:,.0f}<extra>Team payroll</extra>",
    )

    merged = cap_df.merge(team_df[["season"]], on="season", how="inner")
    x = merged["season"]

    # A threshold that doesn't exist yet for a season (aprons before
    # 2023-24, tax before 2002-03/in 2004-05) is NaN, which breaks the fill
    # for that stretch same as a gapped line does - correct, since that
    # bracket genuinely didn't exist yet.
    fig.add_scatter(
        x=x,
        y=merged[_ZONE_COLS[0]],
        mode="lines",
        line={"width": 0},
        fill="tozeroy",
        fillcolor=_ZONE_COLORS[0],
        showlegend=False,
        hoverinfo="skip",
    )
    for col, color in zip(_ZONE_COLS[1:], _ZONE_COLORS[1:], strict=True):
        fig.add_scatter(
            x=x,
            y=merged[col],
            mode="lines",
            line={"width": 0},
            fill="tonexty",
            fillcolor=color,
            showlegend=False,
            hoverinfo="skip",
        )

    # A flat cap above the highest real number in view, so "above the
    # second apron" also reads as a shaded band instead of blank space. Its
    # own y has to go NaN wherever second_apron is NaN (pre-2023-24) - a
    # constant value has no gap of its own to break the fill, so without
    # this the band would wash across the whole chart instead of starting
    # where the second apron actually does.
    ceiling_inputs = pd.concat([merged[c] for c in _ZONE_COLS] + [payroll_y])
    if ceiling_inputs.notna().any():
        ceiling = ceiling_inputs.max() * 1.12
        ceiling_y = pd.Series(ceiling, index=merged.index).where(merged["second_apron"].notna())
        fig.add_scatter(
            x=x,
            y=ceiling_y,
            mode="lines",
            line={"width": 0},
            fill="tonexty",
            fillcolor=_ZONE_CEILING_COLOR,
            showlegend=False,
            hoverinfo="skip",
        )

    for col, label, color in payroll.LINES:
        if merged[col].notna().any():
            fig.add_scatter(
                x=x,
                y=merged[col],
                name=label,
                mode="lines",
                line={"color": color, "width": 1.5, "dash": "dash"},
                hovertemplate="%{x}<br>$%{y:,.0f}<extra>" + label + "</extra>",
            )
    if eras and len(eras) > 1:
        for i, (first, _last, name) in enumerate(eras):
            if i:
                fig.add_vline(x=first, line={"color": T.CHART.MUTED, "width": 1, "dash": "dot"})
            # Alternating heights: short eras (New Orleans renames three
            # times in 2002-13) would otherwise print on top of each other.
            fig.add_annotation(
                x=first,
                y=0.98 if i % 2 == 0 else 0.91,
                xref="x",
                yref="paper",
                text=name,
                showarrow=False,
                xanchor="left",
                yanchor="top",
                font={"color": T.CHART.MUTED, "size": 11},
            )
    fig.update_layout(**_layout(height=420, showlegend=True))
    # Season labels like "1984-85" parse as dates unless forced categorical -
    # same trap career_trend's own comment documents. Without this, Plotly
    # silently resolves the axis to type="date" and season order/spacing
    # goes wrong.
    fig.update_xaxes(
        title={"text": "Season", "font": {"color": T.CHART.MUTED}}, type="category", automargin=True
    )
    fig.update_yaxes(title={"text": "$", "font": {"color": T.CHART.MUTED}}, automargin=True)
    return fig


def league_payroll_snapshot(df: pd.DataFrame, highlight: str | None = None) -> go.Figure:
    """Every team's payroll for one season as a horizontal bar, highest at the
    top, against that season's cap/tax/apron lines.

    df: team_name, team_payroll, bar_color (payroll.bracket's color), and the
    season's salary_cap/luxury_tax/first_apron/second_apron, the same on every
    row. Rows without a reliable payroll should already be dropped -
    plotting them would show a source gap as a cheap team. `highlight` is a
    team_name to outline.
    """
    if df.empty:
        return _empty("No reliable payroll figures for this season.")
    d = df.sort_values("team_payroll")  # Plotly draws the last row at the top
    fig = go.Figure()
    fig.add_bar(
        x=d["team_payroll"],
        y=d["team_name"],
        orientation="h",
        marker={
            "color": d["bar_color"].tolist(),
            "line": {
                "color": T.CHART.INK,
                "width": [2 if n == highlight else 0 for n in d["team_name"]],
            },
        },
        hovertemplate="%{y}<br>$%{x:,.0f}<extra></extra>",
        showlegend=False,
    )
    first = d.iloc[0]
    ends = [d["team_name"].iloc[0], d["team_name"].iloc[-1]]
    for col, label, color in payroll.LINES:
        value = first[col]
        if pd.notna(value):
            # A two-point line from the bottom bar to the top bar: a real
            # legend entry, which add_vline can't have.
            fig.add_scatter(
                x=[value, value],
                y=ends,
                mode="lines",
                name=label,
                line={"color": color, "width": 1.5, "dash": "dash"},
                hovertemplate=f"{label}<br>$%{{x:,.0f}}<extra></extra>",
            )
    fig.update_layout(**_layout(height=max(320, 19 * len(d) + 80), showlegend=True, bargap=0.25))
    fig.update_xaxes(tickprefix="$", automargin=True)
    fig.update_yaxes(type="category", automargin=True)
    return fig


def calibration_chart(df: pd.DataFrame) -> go.Figure:
    """Predicted home-win chance against how often the home team really won,
    one dot per probability bin (stats.calibration_bins). A well-calibrated model
    sits on the dashed y = x line; dot area carries the number of games behind
    the bin, so a lonely extreme bin does not read as loudly as a crowded one."""
    if df.empty:
        return _empty("Not enough settled games to chart yet")

    fig = go.Figure()
    fig.add_scatter(
        x=[0, 1],
        y=[0, 1],
        mode="lines",
        line={"color": T.CHART.MUTED, "width": 1, "dash": "dash"},
        hoverinfo="skip",
        showlegend=False,
    )
    fig.add_scatter(
        x=df["predicted_mean"],
        y=df["actual_rate"],
        mode="lines+markers",
        line={"color": T.ACCENT, "width": 2},
        marker={
            "color": T.ACCENT,
            "size": df["n"],
            "sizemode": "area",
            "sizeref": 2.0 * float(df["n"].max()) / (26**2),
            "sizemin": 6,
            "line": {"color": T.CHART.SURFACE, "width": 2},
        },
        customdata=df[["n"]],
        hovertemplate=(
            "Model said %{x:.0%}<br>Home team won %{y:.0%}<br>%{customdata[0]} games<extra></extra>"
        ),
        showlegend=False,
    )
    fig.update_layout(
        **_layout(
            height=360,
            xaxis={
                "title": {
                    "text": "Chance the model gave the home team",
                    "font": {"color": T.CHART.MUTED},
                },
                "range": [0, 1],
                "tickformat": ".0%",
                "gridcolor": T.CHART.GRID,
                "tickfont": {"color": T.CHART.MUTED},
                "fixedrange": True,
                "automargin": True,
            },
            yaxis={
                "title": {"text": "How often the home team won", "font": {"color": T.CHART.MUTED}},
                "range": [0, 1],
                "tickformat": ".0%",
                "gridcolor": T.CHART.GRID,
                "tickfont": {"color": T.CHART.MUTED},
                "fixedrange": True,
                "automargin": True,
            },
        )
    )
    return fig


def _empty(message: str) -> go.Figure:
    """Placeholder so a view with no data renders a sentence instead of an
    empty axis box."""
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        showarrow=False,
        font={"color": T.CHART.MUTED, "size": 13},
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
    )
    fig.update_layout(
        **_layout(
            height=200,
            xaxis={"visible": False, "fixedrange": True},
            yaxis={"visible": False, "fixedrange": True},
        )
    )
    return fig


def quick_chart(df: pd.DataFrame, kind: str, x: str, y: str, color: str | None = None) -> go.Figure:
    """Dev Lab chart builder. Categorical hues follow slot order."""
    fig = go.Figure()
    groups = [(None, df)] if not color else list(df.groupby(color, sort=True))
    if color and len(groups) > 8:
        raise ValueError(
            f"'{color}' has {len(groups)} distinct values - max 8 series. "
            "Aggregate or filter first."
        )
    for i, (name, g) in enumerate(groups):
        c = T.SERIES[i % len(T.SERIES)] if color else T.ACCENT
        label = str(name) if name is not None else y
        if kind == "bar":
            fig.add_bar(x=g[x], y=g[y], name=label, marker={"color": c})
        elif kind == "line":
            fig.add_scatter(x=g[x], y=g[y], name=label, mode="lines", line={"color": c, "width": 2})
        elif kind == "area":
            fig.add_scatter(
                x=g[x],
                y=g[y],
                name=label,
                mode="lines",
                line={"color": c, "width": 2},
                fill="tozeroy",
            )
        else:  # scatter
            fig.add_scatter(
                x=g[x], y=g[y], name=label, mode="markers", marker={"color": c, "size": 9}
            )
    fig.update_layout(
        **_layout(height=420, showlegend=bool(color), bargap=0.3 if kind == "bar" else 0)
    )
    fig.update_xaxes(title={"text": x, "font": {"color": T.CHART.MUTED}}, automargin=True)
    fig.update_yaxes(title={"text": y, "font": {"color": T.CHART.MUTED}}, automargin=True)
    return fig
