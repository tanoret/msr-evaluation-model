"""Publication diagrams with explicit ports and checked orthogonal routes.

Coordinates are inches at the final document size. Every connector is validated
against every block before drawing; a bad route fails the report build.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

from matplotlib.axes import Axes
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from matplotlib.path import Path

Point = tuple[float, float]


@dataclass(frozen=True)
class Block:
    text: str
    x: float
    y: float
    width: float = 1.3
    height: float = 0.65
    accent: bool = False

    def port(self, side: str) -> Point:
        return {
            "E": (self.x + self.width / 2, self.y),
            "W": (self.x - self.width / 2, self.y),
            "N": (self.x, self.y + self.height / 2),
            "S": (self.x, self.y - self.height / 2),
        }[side]


@dataclass(frozen=True)
class Connector:
    source: int
    target: int
    departure: str = "E"
    arrival: str = "W"
    via: tuple[Point, ...] = ()
    label: str = ""
    label_at: Point | None = None
    feedback: bool = False

    def points(self, blocks: tuple[Block, ...]) -> tuple[Point, ...]:
        return (blocks[self.source].port(self.departure), *self.via, blocks[self.target].port(self.arrival))


@dataclass(frozen=True)
class Diagram:
    blocks: tuple[Block, ...]
    connectors: tuple[Connector, ...]
    height: float = 3.6

    def validate(self) -> None:
        for link in self.connectors:
            points = link.points(self.blocks)
            for start, end in itertools.pairwise(points):
                if start == end:
                    raise ValueError(f"zero-length connector in {link}")
                if abs(start[0] - end[0]) > 1e-9 and abs(start[1] - end[1]) > 1e-9:
                    raise ValueError(f"nonorthogonal connector in {link}")
                for block in self.blocks:
                    if crosses_block(start, end, block):
                        raise ValueError(f"connector {link.source} to {link.target} crosses {block.text!r}")


def crosses_block(start: Point, end: Point, block: Block) -> bool:
    """Test the interior, allowing a connector to terminate on a block boundary."""
    left, right = block.x - block.width / 2, block.x + block.width / 2
    bottom, top = block.y - block.height / 2, block.y + block.height / 2
    epsilon = 1e-8
    if abs(start[0] - end[0]) < epsilon:
        return (
            left + epsilon < start[0] < right - epsilon and max(min(start[1], end[1]), bottom) < min(max(start[1], end[1]), top) - epsilon
        )
    return bottom + epsilon < start[1] < top - epsilon and max(min(start[0], end[0]), left) < min(max(start[0], end[0]), right) - epsilon


def draw_diagram(ax: Axes, diagram: Diagram) -> None:
    diagram.validate()
    ax.set(xlim=(0, 6.4), ylim=(0, diagram.height), aspect="equal")
    ax.axis("off")
    for link in diagram.connectors:
        points = link.points(diagram.blocks)
        path = Path(points, [Path.MOVETO, *[Path.LINETO] * (len(points) - 1)])
        color = "#a55a32" if link.feedback else "#48677b"
        ax.add_patch(
            FancyArrowPatch(
                path=path, arrowstyle="-|>", mutation_scale=12, lw=1.35, color=color, joinstyle="round", capstyle="round", zorder=1
            )
        )
        if link.label and link.label_at:
            ax.text(
                *link.label_at,
                link.label,
                ha="center",
                va="center",
                fontsize=9,
                color=color,
                bbox={"facecolor": "white", "edgecolor": "none", "pad": 2},
                zorder=4,
            )
    for block in diagram.blocks:
        ax.add_patch(
            FancyBboxPatch(
                (block.x - block.width / 2, block.y - block.height / 2),
                block.width,
                block.height,
                boxstyle="round,pad=0,rounding_size=0.06",
                fc="#e5f0eb" if block.accent else "#edf2f6",
                ec="#426077",
                lw=1.1,
                zorder=2,
            )
        )
        ax.text(
            block.x,
            block.y,
            block.text,
            ha="center",
            va="center",
            fontsize=10.5,
            fontfamily="DejaVu Sans",
            color="#182d3d",
            linespacing=1.3,
            zorder=3,
        )


def _branch(labels: tuple[str, ...]) -> Diagram:
    return Diagram(
        (
            Block(labels[0], 0.75, 1.75),
            Block(labels[1], 2.38, 1.75),
            Block(labels[2], 4.02, 2.65, accent=True),
            Block(labels[3], 4.02, 0.85, accent=True),
            Block(labels[4], 5.65, 1.75),
        ),
        (
            Connector(0, 1),
            Connector(1, 2, via=((3.2, 1.75), (3.2, 2.65))),
            Connector(1, 3, via=((3.2, 1.75), (3.2, 0.85))),
            Connector(2, 4, via=((4.83, 2.65), (4.83, 1.75))),
            Connector(3, 4, via=((4.83, 0.85), (4.83, 1.75))),
        ),
    )


DIAGRAMS = {
    "report_map": _branch(("Scope", "Plant\npackage", "Physics", "CAD and\ndiagrams", "Evidence\nand report")),
    "ch04_architecture": _branch(("Scope\nschema", "Design\nsynthesis", "Analysis\nengines", "CAD and\ndiagrams", "Exports")),
    "ch05_pipeline": _branch(("Validated\nscope", "Synthesized\nplant", "Physics\ncases", "Geometry\nand diagrams", "Report")),
    "ch11_node_derivation": _branch(("Plant\ntopology", "Component\ngroups", "Flow\nnodes", "Utility\nnodes", "HAZOP\ndeviations")),
    "ch02_taxonomy": Diagram(
        (
            Block("MSR\nconcepts", 0.9, 1.8, width=1.5),
            Block("Liquid fuel", 3.05, 2.45, width=1.5),
            Block("Static fuel", 3.05, 0.9, width=1.5),
            Block("Thermal\nspectrum", 5.35, 2.85, width=1.7),
            Block("Fast\nspectrum", 5.35, 1.9, width=1.7),
            Block("Salt cooled", 5.35, 0.9, width=1.7),
        ),
        (
            Connector(0, 1, via=((1.95, 1.8), (1.95, 2.45))),
            Connector(0, 2, via=((1.95, 1.8), (1.95, 0.9))),
            Connector(1, 3, via=((4.15, 2.45), (4.15, 2.85))),
            Connector(1, 4, via=((4.15, 2.45), (4.15, 1.9))),
            Connector(2, 5),
        ),
    ),
    "ch02_msre_flowsheet": Diagram(
        (
            Block("Core", 0.9, 2.6),
            Block("Fuel pump", 3.2, 2.6),
            Block("Primary HX", 5.5, 2.6),
            Block("Coolant\nloop", 5.5, 1.0),
            Block("Heat\nrejection", 3.2, 1.0),
            Block("Drain\ntanks", 0.9, 1.0),
        ),
        (
            Connector(0, 1),
            Connector(1, 2),
            Connector(2, 0, "N", "N", via=((5.5, 3.35), (0.9, 3.35)), label="Fuel return", label_at=(3.2, 3.35), feedback=True),
            Connector(2, 3, "S", "N", label="Heat", label_at=(5.5, 1.8)),
            Connector(3, 4, "W", "E"),
            Connector(0, 5, "S", "N", label="Drain", label_at=(0.9, 1.8)),
        ),
        height=3.8,
    ),
    "ch03_coupling": Diagram(
        (
            Block("Neutron\nflux", 0.9, 2.6),
            Block("Heat\nsource", 3.2, 2.6),
            Block("Temperature", 5.5, 2.6),
            Block("Salt\nproperties", 5.5, 0.9),
            Block("Flow", 3.2, 0.9),
            Block("Precursors", 0.9, 0.9),
        ),
        (
            Connector(0, 1),
            Connector(1, 2),
            Connector(2, 3, "S", "N"),
            Connector(3, 4, "W", "E"),
            Connector(4, 5, "W", "E"),
            Connector(5, 0, "N", "S"),
            Connector(2, 0, "N", "N", via=((5.5, 3.35), (0.9, 3.35)), label="Reactivity feedback", label_at=(3.2, 3.35), feedback=True),
        ),
        height=3.8,
    ),
    "ch08_node_network": Diagram(
        (
            Block("Core salt", 0.9, 3.6, accent=True),
            Block("Intermediate\nsalt", 3.2, 3.6),
            Block("Balance of\nplant salt", 5.5, 3.6),
            Block("Graphite", 0.9, 2.05),
            Block("Vessel", 3.2, 2.05),
            Block("Drain tank", 0.9, 0.55),
            Block("Ambient", 3.2, 0.55, accent=True),
            Block("Ultimate\nsink", 5.5, 2.05, accent=True),
        ),
        (
            Connector(0, 1),
            Connector(1, 2),
            Connector(0, 3, "S", "N"),
            Connector(3, 4),
            Connector(0, 4, "E", "N", via=((2.15, 3.6), (2.15, 2.7), (3.2, 2.7))),
            Connector(4, 6, "S", "N"),
            Connector(5, 6),
            Connector(2, 7, "S", "N"),
            Connector(0, 5, "W", "W", via=((0.12, 3.6), (0.12, 0.55)), feedback=True),
        ),
        height=4.3,
    ),
}


DIAGRAMS["ch06_cad_pipeline"] = Diagram(
    (
        Block("Validated scope\nand inventory", 1.0, 2.0, width=1.65),
        Block("Dimensions\nand their basis", 3.2, 2.0, width=1.65),
        Block("Local solids\nand nozzle ports", 5.4, 2.0, width=1.65),
        Block("Plant areas\nand hierarchy", 5.4, 0.8, width=1.65),
        Block("Physical routes\nand checks", 3.2, 0.8, width=1.65),
        Block("Views and\nSTEP STL files", 1.0, 0.8, width=1.65),
    ),
    (Connector(0, 1), Connector(1, 2), Connector(2, 3, "S", "N"), Connector(3, 4, "W", "E"), Connector(4, 5, "W", "E")),
    height=2.7,
)
