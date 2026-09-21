"""Professional plotting configuration for MSR EM Platform."""

from __future__ import annotations

from typing import Any

import numpy as np
import plotly.graph_objects as go

# Professional color palette - Enhanced
COLORS = {
    "primary": "#1d4ed8",
    "primary_hover": "#1e40af",
    "secondary": "#0891b2",
    "secondary_hover": "#0e7490",
    "accent": "#7c3aed",
    "accent_hover": "#6d28d9",
    "success": "#047857",
    "success_hover": "#059669",
    "warning": "#b45309",
    "warning_hover": "#d97706",
    "danger": "#b91c1c",
    "danger_hover": "#dc2626",
    "neutral": "#64748b",
    "neutral_dark": "#475569",
    "light": "#cbd5e1",
    "background": "#f8fafc",
    "text_primary": "#0f172a",
    "text_secondary": "#475569",
}

# Enhanced categorical color scales for multiple series
COLOR_SCALE_CATEGORICAL = [
    "#1d4ed8",  # primary blue
    "#0891b2",  # cyan
    "#7c3aed",  # purple
    "#047857",  # emerald green
    "#d97706",  # amber
    "#e11d48",  # rose
    "#0d9488",  # teal
    "#8b5cf6",  # violet
]

# Sequential color scale for heatmaps
COLOR_SCALE_SEQUENTIAL = "Blues"
COLOR_SCALE_DIVERGING = "RdBu"

# Professional Plotly configuration - Enhanced
PLOTLY_CONFIG = {
    "displaylogo": False,
    "responsive": True,
    "toImageButtonOptions": {
        "format": "png",
        "filename": "msr_plot",
        "height": 1200,
        "width": 1800,
        "scale": 3,  # Higher resolution for exports
    },
    "modeBarButtonsToAdd": ["hoverclosest", "hovercompare"],
    "displayModeBar": True,
    "modeBarButtonsToRemove": ["lasso2d", "select2d"],
    "doubleClick": "reset+autosize",
}


def get_professional_layout(
    title: str | None = None,
    xaxis_title: str | None = None,
    yaxis_title: str | None = None,
    height: int = 600,
    show_legend: bool = True,
) -> dict:
    """
    Get enhanced professional layout configuration for Plotly figures.

    Args:
        title: Figure title
        xaxis_title: X-axis label
        yaxis_title: Y-axis label
        height: Figure height in pixels
        show_legend: Whether to show legend

    Returns:
        Layout configuration dictionary
    """
    layout = {
        "template": "plotly_white",
        "height": height,
        "font": {
            "family": "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
            "size": 13,
            "color": "#1e293b",
        },
        "title": {
            "text": title,
            "font": {
                "size": 20,
                "family": "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
                "color": "#0f172a",
            },
            "x": 0.02,
            "xanchor": "left",
            "y": 0.98,
            "yanchor": "top",
        }
        if title
        else None,
        "xaxis": {
            "title": {
                "text": xaxis_title,
                "font": {"size": 14, "color": "#334155"},
                "standoff": 15,
            },
            "gridcolor": "#f1f5f9",
            "gridwidth": 1,
            "linecolor": "#cbd5e1",
            "linewidth": 2,
            "zerolinecolor": "#cbd5e1",
            "zerolinewidth": 2,
            "tickfont": {"size": 12, "color": "#64748b"},
            "showgrid": True,
            "showline": True,
        },
        "yaxis": {
            "title": {
                "text": yaxis_title,
                "font": {"size": 14, "color": "#334155"},
                "standoff": 15,
            },
            "gridcolor": "#f1f5f9",
            "gridwidth": 1,
            "linecolor": "#cbd5e1",
            "linewidth": 2,
            "zerolinecolor": "#cbd5e1",
            "zerolinewidth": 2,
            "tickfont": {"size": 12, "color": "#64748b"},
            "showgrid": True,
            "showline": True,
        },
        "legend": {
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "left",
            "x": 0,
            "bgcolor": "rgba(255,255,255,0.95)",
            "bordercolor": "#e2e8f0",
            "borderwidth": 1.5,
            "font": {"size": 12, "color": "#334155"},
            "itemsizing": "constant",
        }
        if show_legend
        else {"visible": False},
        "margin": {"l": 70, "r": 40, "t": 90, "b": 70},
        "hovermode": "x unified",
        "hoverlabel": {
            "bgcolor": "rgba(255,255,255,0.95)",
            "bordercolor": "#cbd5e1",
            "font": {"size": 13, "family": "'Inter', sans-serif", "color": "#1e293b"},
        },
        "plot_bgcolor": "#ffffff",
        "paper_bgcolor": "#fafbfc",
    }
    return layout


def style_trace(trace: go.Scatter, color_index: int = 0, line_width: int = 3) -> go.Scatter:
    """
    Apply enhanced professional styling to a trace.

    Args:
        trace: Plotly trace object
        color_index: Index into the categorical color palette
        line_width: Line width in pixels

    Returns:
        Styled trace
    """
    color = COLOR_SCALE_CATEGORICAL[color_index % len(COLOR_SCALE_CATEGORICAL)]
    trace.line = {
        "color": color,
        "width": line_width,
        "shape": "spline",  # Smooth curves
    }
    trace.marker = {
        "size": 8,
        "color": color,
        "line": {"width": 2, "color": "white"},
        "opacity": 0.9,
    }
    trace.hovertemplate = "<b>%{fullData.name}</b><br>" + "Value: %{y:.2f}<br>" + "<extra></extra>"
    return trace


def add_event_markers(
    fig: go.Figure,
    event_times: list[float],
    label: str = "Event",
    color: str = COLORS["neutral"],
) -> None:
    """
    Add vertical event markers to a figure.

    Args:
        fig: Plotly figure
        event_times: List of time values for events
        label: Label for events
        color: Color for event lines
    """
    for i, time in enumerate(event_times):
        fig.add_vline(
            x=time,
            line_dash="dash",
            line_color=color,
            opacity=0.6,
            annotation_text=label if i == 0 else None,
            annotation_position="top",
        )


def _hex_to_rgba(hex_color: str, alpha: float) -> str:
    """Convert hex color to CSS rgba string."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def add_uncertainty_envelope(
    fig: go.Figure,
    x: Any,
    y_hi: Any,
    y_lo: Any,
    color_hex: str,
    opacity: float = 0.15,
    row: int | None = None,
    col: int | None = None,
) -> None:
    """
    Add a semi-transparent fill envelope between y_lo and y_hi.

    Must be called BEFORE the main data trace so the line renders on top of the fill.
    Uses Plotly's tonexty fill: upper bound trace first, then lower bound with fill.
    """
    rgba_fill = _hex_to_rgba(color_hex, opacity)
    x_list = list(np.asarray(x).flat)
    upper = go.Scatter(
        x=x_list,
        y=list(np.asarray(y_hi).flat),
        mode="lines",
        line={"width": 0},
        showlegend=False,
        hoverinfo="skip",
    )
    lower = go.Scatter(
        x=x_list,
        y=list(np.asarray(y_lo).flat),
        mode="lines",
        line={"width": 0},
        fill="tonexty",
        fillcolor=rgba_fill,
        showlegend=False,
        hoverinfo="skip",
    )
    if row is not None:
        fig.add_trace(upper, row=row, col=col)
        fig.add_trace(lower, row=row, col=col)
    else:
        fig.add_trace(upper)
        fig.add_trace(lower)


def create_professional_subplot_layout(
    rows: int = 2,
    cols: int = 1,
    subplot_titles: list[str] | None = None,
    shared_xaxes: bool = True,
    vertical_spacing: float = 0.08,
    horizontal_spacing: float = 0.1,
) -> dict:
    """
    Create layout configuration for subplots.

    Args:
        rows: Number of subplot rows
        cols: Number of subplot columns
        subplot_titles: Titles for each subplot
        shared_xaxes: Whether to share x-axes
        vertical_spacing: Vertical spacing between subplots
        horizontal_spacing: Horizontal spacing between subplots

    Returns:
        Subplot configuration dictionary
    """
    return {
        "rows": rows,
        "cols": cols,
        "subplot_titles": subplot_titles,
        "shared_xaxes": shared_xaxes,
        "vertical_spacing": vertical_spacing,
        "horizontal_spacing": horizontal_spacing,
        "specs": [[{"type": "scatter"}] * cols] * rows,
    }
