"""PLC lab test bench configurator (PySide6).

Wire the bench from the screen instead of re-cabling it: connect LISNs, insert
programmable attenuators to build PLC levels, plug the DC phases and the meter rows,
inject noise, then check the configuration, see the relays to close, ping the meters,
run an attenuation scenario and plot PER against SNR.

Run:  python -m benchgui
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGraphicsItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QVBoxLayout,
    QWidget,
)

from .bench import (
    ATT_RANGE_DB, METERS_PER_ROW, NOISE_KINDS, PHASES, PRESETS, BenchConfig, Noise,
    ScenarioStep, attenuators, lisns, meter_rows, per_vs_snr, ping_campaign, preset, run_scenario,
)

# colours (status = reserved for good / warning / bad; series = categorical, fixed order)
LISN_C = QColor("#3f8f3a")
ATT_C = QColor("#6b7280")
DC_C = QColor("#ea7317")
ROW_C = QColor("#3b82c4")
OK_C, WARN_C, BAD_C = QColor("#15803d"), QColor("#b45309"), QColor("#b91c1c")
INK, INK_2, GRID = QColor("#1f2937"), QColor("#6b7280"), QColor("#e5e7eb")
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]
NONE = "—"


def per_color(per: float) -> QColor:
    return OK_C if per < 0.02 else WARN_C if per < 0.2 else BAD_C


def pct(x: float) -> str:
    return f"{x * 100:.1f} %"


# ====================================================================== charts
class LineChart(QWidget):
    """Small line chart: 2 px lines, recessive grid, one y axis in %, legend on top."""

    def __init__(self, x_label: str):
        super().__init__()
        self.x_label = x_label
        self.series: dict[str, list[tuple[float, float]]] = {}
        self.marker: tuple[float, float] | None = None
        self.setMinimumHeight(220)

    def set_data(self, series: dict[str, list[tuple[float, float]]], marker=None) -> None:
        self.series, self.marker = series, marker
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#ffffff"))
        left, right, top, bottom = 46, 12, 30, 34
        w, h = self.width() - left - right, self.height() - top - bottom
        pts = [pt for s in self.series.values() for pt in s]
        if not pts or w < 40 or h < 40:
            p.setPen(INK_2)
            p.drawText(self.rect(), Qt.AlignCenter, "No data yet")
            return
        x0, x1 = min(x for x, _ in pts), max(x for x, _ in pts)
        if x1 == x0:
            x1 = x0 + 1
        sx = lambda x: left + (x - x0) / (x1 - x0) * w          # noqa: E731
        sy = lambda y: top + (1 - y) * h                         # noqa: E731
        p.setFont(QFont("Segoe UI", 8))
        for i in range(5):                                       # grid + y ticks 0..100 %
            y = i / 4
            p.setPen(QPen(GRID, 1))
            p.drawLine(QPointF(left, sy(y)), QPointF(left + w, sy(y)))
            p.setPen(INK_2)
            p.drawText(QRectF(0, sy(y) - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{int(y * 100)} %")
        for i in range(6):                                       # x ticks
            x = x0 + (x1 - x0) * i / 5
            p.drawText(QRectF(sx(x) - 30, top + h + 4, 60, 14), Qt.AlignCenter, f"{x:.0f}")
        p.drawText(QRectF(left, top + h + 18, w, 14), Qt.AlignCenter, self.x_label)
        p.setPen(QPen(QColor("#9ca3af"), 1))
        p.drawLine(QPointF(left, top + h), QPointF(left + w, top + h))
        lx = left
        for i, (name, s) in enumerate(self.series.items()):
            color = QColor(SERIES[i % len(SERIES)])
            path = QPainterPath()
            for j, (x, y) in enumerate(s):
                (path.moveTo if j == 0 else path.lineTo)(QPointF(sx(x), sy(y)))
            p.setPen(QPen(color, 2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.drawLine(QPointF(lx, 12), QPointF(lx + 14, 12))   # legend swatch
            p.setPen(INK)
            p.drawText(QPointF(lx + 18, 16), name)
            lx += 26 + p.fontMetrics().horizontalAdvance(name)
        if self.marker:
            mx, my = self.marker
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.setBrush(QColor(SERIES[0]))
            p.drawEllipse(QPointF(sx(mx), sy(my)), 5, 5)
            p.setPen(INK)
            label = f"now: SNR {mx:.1f} dB, PER {my * 100:.1f} %"
            tx = sx(mx) + 8
            if tx + p.fontMetrics().horizontalAdvance(label) > left + w:
                tx = sx(mx) - 8 - p.fontMetrics().horizontalAdvance(label)
            p.drawText(QPointF(tx, sy(my) - 8), label)


# ====================================================================== canvas
class Box(QGraphicsRectItem):
    """A labelled block of the diagram (LISN, attenuator, DC, meter row)."""

    def __init__(self, rect: QRectF, fill: QColor, text: str, key: str | None = None, on_click=None):
        super().__init__(rect)
        self.key, self.text, self._on_click = key, text, on_click
        self.setBrush(QBrush(fill))
        self.setPen(QPen(fill.darker(130), 1.5))
        self.setZValue(3)
        if on_click:
            self.setCursor(Qt.PointingHandCursor)

    def paint(self, painter, option, widget=None):
        painter.setBrush(self.brush())
        painter.setPen(self.pen())
        painter.drawRoundedRect(self.rect(), 4, 4)
        painter.setPen(QColor("#ffffff"))
        painter.setFont(QFont("Segoe UI", 8, QFont.Bold))
        painter.drawText(self.rect(), Qt.AlignCenter, self.text)

    def mousePressEvent(self, event):
        if self._on_click:
            self._on_click(self.key)
        super().mousePressEvent(event)


class BenchCanvas(QGraphicsView):
    """Draws the bench like a wiring diagram: mains bar, isolation transformers, LISNs,
    attenuators on the branches, the DC under its LISN, meter rows grouped by PLC level."""
    lisn_clicked = Signal(str)

    COL, ROW, LISN_W, LISN_H = 175, 250, 74, 30

    def __init__(self):
        super().__init__()
        self.setRenderHint(QPainter.Antialiasing)
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QBrush(QColor("#fbfbf9")))
        self.setMinimumSize(620, 420)

    def _text(self, x, y, s, color=INK_2, size=8, bold=False, center=True):
        t = self.scene().addSimpleText(s, QFont("Segoe UI", size, QFont.Bold if bold else QFont.Normal))
        t.setBrush(QBrush(color))
        r = t.boundingRect()
        t.setPos(x - (r.width() / 2 if center else 0), y - r.height() / 2)
        t.setZValue(6)
        return t

    def layout_positions(self, cfg: BenchConfig) -> dict[str, tuple[float, float]]:
        """Each DC phase gets a band; LISNs are placed by distance from the DC (BFS)."""
        pos: dict[str, tuple[float, float]] = {}
        band_y = 0.0
        for ph in PHASES:
            root = cfg.phases.get(ph)
            if not root or root in pos:
                continue
            depth, order = {root: 0}, [root]
            for node in order:
                for nxt, _ in sorted(cfg.neighbours(node), key=lambda t: t[0]):
                    if nxt not in depth:
                        depth[nxt] = depth[node] + 1
                        order.append(nxt)
            per_col: dict[int, int] = {}
            for node in order:
                d = depth[node]
                k = per_col.get(d, 0)
                per_col[d] = k + 1
                pos[node] = (d * self.COL, band_y + k * self.ROW)
            band_y += max(per_col.values()) * self.ROW + 40
        # LISNs not fed by a DC phase: a column on the right (wired groups first)
        spare = sorted(l for l in lisns() if l not in pos)
        spare.sort(key=lambda l: not cfg.neighbours(l))
        col = (max((x for x, _ in pos.values()), default=-self.COL) // self.COL + 1) * self.COL
        for i, l in enumerate(spare):
            pos[l] = (col + (i // 3) * self.COL, (i % 3) * 120.0)
        return pos

    def draw(self, cfg: BenchConfig, selected=frozenset()) -> None:
        sc = self.scene()
        sc.clear()
        pos = self.layout_positions(cfg)
        lw, lh = self.LISN_W, self.LISN_H
        mains_y = min(y for _, y in pos.values()) - 78
        xs = [x for x, _ in pos.values()]
        sc.addLine(min(xs) - 30, mains_y, max(xs) + lw + 30, mains_y, QPen(INK, 2))
        self._text(min(xs) - 30, mains_y - 10, "230 V mains", center=False)

        for br in cfg.branches:                                    # branches + attenuators
            (xa, ya), (xb, yb) = pos[br.a], pos[br.b]
            a, b = QPointF(xa + lw / 2, ya + lh / 2), QPointF(xb + lw / 2, yb + lh / 2)
            sc.addLine(a.x(), a.y(), b.x(), b.y(), QPen(INK_2, 2)).setZValue(1)
            mid = (a + b) / 2
            if br.attenuator:
                sc.addItem(Box(QRectF(mid.x() - 22, mid.y() - 10, 44, 20), ATT_C, br.attenuator))
                tag = sc.addRect(QRectF(mid.x() - 28, mid.y() - 36, 56, 18), QPen(BAD_C, 1), QBrush(QColor("#ffffff")))
                tag.setZValue(3)
                self._text(mid.x(), mid.y() - 27, f"{cfg.att_db[br.attenuator]:g} dB", BAD_C, bold=True)
            else:
                self._text(mid.x(), mid.y() - 10, "direct", size=7)

        for l, (x, y) in pos.items():                              # LISN + isolation transformer
            cx = x + lw / 2
            sc.addLine(cx, mains_y, cx, y - 35, QPen(INK, 1.5))
            for dy in (-28, -19):
                sc.addEllipse(cx - 7, y + dy - 7, 14, 14, QPen(INK, 1.5)).setZValue(2)
            sc.addLine(cx, y - 12, cx, y, QPen(INK, 1.5))
            used = bool(cfg.neighbours(l)) or l in cfg.phases.values() or l in cfg.rows.values()
            box = Box(QRectF(x, y, lw, lh), LISN_C if used else QColor("#b8bfb7"), l, key=l,
                      on_click=self.lisn_clicked.emit)
            if l in selected:
                box.setPen(QPen(QColor("#ca8a04"), 3))
            sc.addItem(box)
            if l in cfg.noise:                                     # noise generator symbol
                nz = cfg.noise[l]
                wave = QPainterPath(QPointF(x + lw + 6, y + 8))
                for i in range(6):
                    wave.quadTo(QPointF(x + lw + 9 + i * 6, y + (0 if i % 2 else 16)),
                                QPointF(x + lw + 12 + i * 6, y + 8))
                sc.addPath(wave, QPen(BAD_C, 2)).setZValue(4)
                self._text(x + lw + 28, y + 26, f"{nz.kind} {nz.level_dbm:g} dBm", BAD_C, size=7)

        stack: dict[str, float] = {}
        level_boxes: dict[tuple[str, int], QRectF] = {}
        for ph, l in cfg.phases.items():                           # DC under its LISN
            if not l:
                continue
            x, y = pos[l]
            yy = y + lh + 18 + stack.get(l, 0)
            sc.addLine(x + lw / 2, y + lh, x + lw / 2, yy, QPen(INK_2, 1.5))
            sc.addItem(Box(QRectF(x, yy, lw, 28), DC_C, f"DC · {ph}"))
            stack[l] = stack.get(l, 0) + 40
        for row in meter_rows():                                   # meter rows
            link = cfg.row_link(row)
            if link is None:
                continue
            x, y = pos[link.lisn]
            yy = y + lh + 18 + stack.get(link.lisn, 0)
            sc.addLine(x + lw / 2, y + lh, x + lw / 2, yy, QPen(INK_2, 1.5))
            r = QRectF(x - 6, yy, lw + 12, 36)
            sc.addItem(Box(r, ROW_C, f"{row}\n{METERS_PER_ROW} meters"))
            sc.addEllipse(r.right() - 8, r.top() - 6, 14, 14, QPen(QColor("#ffffff"), 2),
                          QBrush(per_color(link.per))).setZValue(5)
            self._text(r.center().x(), r.bottom() + 9, f"PER {pct(link.per)}", per_color(link.per), 7, True)
            stack[link.lisn] = stack.get(link.lisn, 0) + 62
            if link.level is not None:
                key = (link.phase, link.level)
                level_boxes[key] = level_boxes[key].united(r) if key in level_boxes else r

        for (ph, level), r in level_boxes.items():                 # dashed PLC-level frames
            sc.addRect(r.adjusted(-10, -10, 10, 22), QPen(QColor("#ef4444"), 1, Qt.DashLine)).setZValue(0)
            self._text(r.center().x(), r.bottom() + 31, f"Level {level}" + (f" · {ph}" if ph != "L1" else ""),
                       BAD_C, 8, True)

        sc.setSceneRect(sc.itemsBoundingRect().adjusted(-30, -30, 30, 30))
        self.fit()

    def fit(self):
        rect = self.scene().sceneRect()
        if rect.isEmpty():
            return
        self.resetTransform()
        k = min(self.viewport().width() / rect.width(), self.viewport().height() / rect.height(), 1.6)
        self.scale(k, k)
        self.centerOn(rect.center())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()


# ====================================================================== window
class BenchWindow(QMainWindow):
    def __init__(self, cfg: BenchConfig | None = None):
        super().__init__()
        self.cfg = cfg or preset(PRESETS[0])
        self.locked = False
        self.setWindowTitle("PLC lab bench configurator")
        self.canvas = BenchCanvas()
        self.canvas.lisn_clicked.connect(self._lisn_clicked)
        self.messages = QListWidget()
        self.messages.setMaximumHeight(110)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._wiring_tab(), "Wiring")
        self.tabs.addTab(self._att_tab(), "Attenuators")
        self.tabs.addTab(self._plug_tab(), "Plugs")
        self.tabs.addTab(self._noise_tab(), "Noise")
        self.tabs.addTab(self._scenario_tab(), "Scenario")
        self.tabs.addTab(self._measure_tab(), "Measure")
        self.tabs.addTab(self._relay_tab(), "Relays")
        self.tabs.setMinimumWidth(470)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel()
        self.title.setStyleSheet("font-weight:600; font-size:13px")
        lv.addWidget(self.title)
        lv.addWidget(self.canvas, 1)
        lv.addWidget(QLabel("Checks"))
        lv.addWidget(self.messages)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        self.setCentralWidget(split)
        self._toolbar()
        self.refresh()

    # ---------------- toolbar: presets, file, verify mode
    def _toolbar(self):
        tb = QToolBar("File")
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addWidget(QLabel(" Preset "))
        self.preset = QComboBox()
        self.preset.addItems(PRESETS)
        tb.addWidget(self.preset)
        load = QAction("Load preset", self)
        load.triggered.connect(lambda: self.set_config(preset(self.preset.currentText())))
        tb.addAction(load)
        tb.addSeparator()
        for text, slot in (("Open…", self.open_file), ("Save…", self.save_file)):
            a = QAction(text, self)
            a.triggered.connect(lambda _=False, s=slot: s())
            tb.addAction(a)
        tb.addSeparator()
        self.lock_action = QAction("Verify mode (read-only)", self)
        self.lock_action.setCheckable(True)
        self.lock_action.toggled.connect(self.set_locked)
        tb.addAction(self.lock_action)

    # ---------------- tabs
    def _wiring_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Connect two LISNs (click them on the diagram, or pick them here)")
        f = QFormLayout(g)
        self.lisn_a, self.lisn_b, self.branch_att = QComboBox(), QComboBox(), QComboBox()
        self.lisn_a.addItems(lisns())
        self.lisn_b.addItems(lisns())
        self.lisn_b.setCurrentIndex(1)
        self.lisn_a.currentTextChanged.connect(lambda _: self.refresh())
        self.lisn_b.currentTextChanged.connect(lambda _: self.refresh())
        f.addRow("LISN A", self.lisn_a)
        f.addRow("LISN B", self.lisn_b)
        f.addRow("Attenuator", self.branch_att)
        h = QHBoxLayout()
        self.connect_btn, self.disconnect_btn = QPushButton("Connect"), QPushButton("Disconnect")
        self.connect_btn.clicked.connect(self._connect)
        self.disconnect_btn.clicked.connect(self._disconnect)
        h.addWidget(self.connect_btn)
        h.addWidget(self.disconnect_btn)
        f.addRow(h)
        v.addWidget(g)
        v.addWidget(QLabel("Branches (each one = relays closed on the bench)"))
        self.branch_list = QListWidget()
        v.addWidget(self.branch_list)
        return w

    def _att_tab(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.addRow(QLabel("Programmable attenuators: each one crossed = one more PLC level."))
        self.att_spins: dict[str, QDoubleSpinBox] = {}
        self.att_where: dict[str, QLabel] = {}
        for att in attenuators():
            s = QDoubleSpinBox()
            s.setRange(*ATT_RANGE_DB)
            s.setDecimals(1)
            s.setSuffix(" dB")
            s.valueChanged.connect(lambda val, a=att: self._att_changed(a, val))
            where = QLabel()
            where.setStyleSheet("color:#6b7280")
            row = QHBoxLayout()
            row.addWidget(s)
            row.addWidget(where, 1)
            f.addRow(att, row)
            self.att_spins[att], self.att_where[att] = s, where
        return w

    def _plug_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        g1 = QGroupBox("Data concentrator phases (one LISN group per phase)")
        f1 = QFormLayout(g1)
        self.phase_combos: dict[str, QComboBox] = {}
        for ph in PHASES:
            c = QComboBox()
            c.addItems([NONE] + lisns())
            c.currentTextChanged.connect(lambda t, p=ph: self._phase_changed(p, t))
            f1.addRow(f"Phase {ph}", c)
            self.phase_combos[ph] = c
        v.addWidget(g1)
        g2 = QGroupBox(f"Meter panels (rows of {METERS_PER_ROW} meters)")
        f2 = QFormLayout(g2)
        self.row_combos: dict[str, QComboBox] = {}
        for row in meter_rows():
            c = QComboBox()
            c.addItems([NONE] + lisns())
            c.currentTextChanged.connect(lambda t, r=row: self._row_changed(r, t))
            f2.addRow(f"Panel {row[1]} · row {row[-1]}", c)
            self.row_combos[row] = c
        v.addWidget(g2)
        v.addStretch(1)
        return w

    def _noise_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Inject noise on a LISN (function generator)")
        f = QFormLayout(g)
        self.noise_lisn, self.noise_kind = QComboBox(), QComboBox()
        self.noise_lisn.addItems(lisns())
        self.noise_kind.addItems(NOISE_KINDS)
        self.noise_level = QDoubleSpinBox()
        self.noise_level.setRange(-30, 10)
        self.noise_level.setValue(-10)
        self.noise_level.setSuffix(" dBm")
        f.addRow("LISN", self.noise_lisn)
        f.addRow("Type", self.noise_kind)
        f.addRow("Amplitude", self.noise_level)
        h = QHBoxLayout()
        self.inject_btn, self.stop_noise_btn = QPushButton("Inject"), QPushButton("Stop")
        self.inject_btn.clicked.connect(self._inject)
        self.stop_noise_btn.clicked.connect(self._stop_noise)
        h.addWidget(self.inject_btn)
        h.addWidget(self.stop_noise_btn)
        f.addRow(h)
        v.addWidget(g)
        hint = QLabel("White noise hits the whole PLC band, narrowband only part of it, impulsive "
                      "bursts hit a share of the frames whatever the SNR. Noise is attenuated like "
                      "the signal on its way through the bench.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#6b7280")
        v.addWidget(hint)
        self.noise_list = QListWidget()
        v.addWidget(self.noise_list)
        return w

    def _scenario_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        lab = QLabel("Attenuation scenario: each step holds a value for a duration, like sudden "
                     "loss changes in the field.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        self.steps = QTableWidget(0, 3)
        self.steps.setHorizontalHeaderLabels(["Attenuator", "dB", "Minutes"])
        self.steps.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.steps.verticalHeader().setVisible(False)
        v.addWidget(self.steps)
        h = QHBoxLayout()
        add, rem = QPushButton("Add step"), QPushButton("Remove step")
        self.run_scenario_btn = QPushButton("Run scenario")
        add.clicked.connect(lambda: self.add_step())
        rem.clicked.connect(lambda: self.steps.removeRow(self.steps.rowCount() - 1))
        self.run_scenario_btn.clicked.connect(self.run_scenario)
        for b in (add, rem, self.run_scenario_btn):
            h.addWidget(b)
        v.addLayout(h)
        self.scenario_chart = LineChart("minutes")
        v.addWidget(self.scenario_chart, 1)
        for att, db, mins in (("ATT1", 6, 10), ("ATT1", 12, 10), ("ATT1", 18, 10), ("ATT1", 6, 10)):
            self.add_step(att, db, mins)
        return w

    def _measure_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        h = QHBoxLayout()
        self.ping_btn = QPushButton("Run ping campaign")
        self.ping_btn.clicked.connect(self.run_pings)
        self.pings = QSpinBox()
        self.pings.setRange(10, 500)
        self.pings.setValue(50)
        h.addWidget(self.ping_btn)
        h.addWidget(QLabel("pings / meter"))
        h.addWidget(self.pings)
        h.addStretch(1)
        v.addLayout(h)
        self.results = QTableWidget(0, 7)
        self.results.setHorizontalHeaderLabels(["Row", "LISN", "Level", "Loss", "SNR", "PER exp.", "PER meas."])
        self.results.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.results.verticalHeader().setVisible(False)
        self.results.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.results.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.results.itemSelectionChanged.connect(self._plot_per_snr)
        v.addWidget(self.results)
        v.addWidget(QLabel("PER vs SNR for the selected row (attenuation in front of it swept)"))
        self.per_chart = LineChart("SNR (dB)")
        v.addWidget(self.per_chart, 1)
        return w

    def _relay_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Relays to close on the relay boards for this configuration:"))
        self.relay_list = QListWidget()
        v.addWidget(self.relay_list)
        self.apply_btn = QPushButton("Apply to the bench (simulated)")
        self.apply_btn.clicked.connect(self.apply_to_bench)
        v.addWidget(self.apply_btn)
        return w

    # ---------------- refresh everything from the config
    def refresh(self):
        cfg = self.cfg
        self.title.setText(cfg.name + ("   ·   verify mode (read-only)" if self.locked else ""))
        self.canvas.draw(cfg, {self.lisn_a.currentText(), self.lisn_b.currentText()})
        self._fill_branch_att()
        self.branch_list.clear()
        for br in cfg.branches:
            att = f"{br.attenuator} ({cfg.att_db[br.attenuator]:g} dB)" if br.attenuator else "direct"
            self.branch_list.addItem(f"{br.a} – {br.b}   ·   {att}")
        where = {br.attenuator: f"on {br.a} – {br.b}" for br in cfg.branches if br.attenuator}
        for att, s in self.att_spins.items():
            s.blockSignals(True)
            s.setValue(cfg.att_db[att])
            s.blockSignals(False)
            self.att_where[att].setText(where.get(att, "not inserted"))
        for combos, values in ((self.phase_combos, cfg.phases), (self.row_combos, cfg.rows)):
            for key, c in combos.items():
                c.blockSignals(True)
                c.setCurrentText(values[key] or NONE)
                c.blockSignals(False)
        self.noise_list.clear()
        for l, nz in sorted(cfg.noise.items()):
            self.noise_list.addItem(f"{l}: {nz.kind}, {nz.level_dbm:g} dBm")
        self.relay_list.clear()
        self.relay_list.addItems(cfg.relays())
        self._fill_results()
        self._show_checks()

    def _show_checks(self):
        errors, warnings = self.cfg.check()
        self.messages.clear()
        if not errors:
            it = QListWidgetItem("✓  Configuration valid: ready to apply to the bench")
            it.setForeground(OK_C)
            self.messages.addItem(it)
        for text, color, mark in [(e, BAD_C, "✕") for e in errors] + [(w, WARN_C, "!") for w in warnings]:
            it = QListWidgetItem(f"{mark}  {text}")
            it.setForeground(color)
            self.messages.addItem(it)
        self.apply_btn.setEnabled(not errors)

    def _fill_branch_att(self):
        current = self.cfg.branch(self.lisn_a.currentText(), self.lisn_b.currentText())
        keep = current.attenuator if current and current.attenuator else None
        self.branch_att.blockSignals(True)
        self.branch_att.clear()
        self.branch_att.addItem("direct (no attenuator)")
        self.branch_att.addItems(sorted(set(self.cfg.free_attenuators()) | ({keep} if keep else set())))
        if keep:
            self.branch_att.setCurrentText(keep)
        self.branch_att.blockSignals(False)

    def _fill_results(self, pings=None):
        links = [l for l in (self.cfg.row_link(r) for r in meter_rows()) if l]
        measured = {p.row: p.measured_per for p in (pings or [])}
        self.results.setRowCount(len(links))
        for i, link in enumerate(links):
            vals = [link.row, link.lisn, NONE if link.level is None else str(link.level),
                    NONE if link.loss_db is None else f"{link.loss_db:g} dB",
                    NONE if link.snr_db is None else f"{link.snr_db:.1f} dB", pct(link.per),
                    pct(measured[link.row]) if link.row in measured else ""]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if j == 5:
                    it.setForeground(per_color(link.per))
                if j == 6 and val:
                    it.setForeground(per_color(measured[link.row]))
                self.results.setItem(i, j, it)

    # ---------------- edits (blocked in verify mode)
    def _edit(self, fn):
        if self.locked:
            self.refresh()
            return
        try:
            fn()
        except ValueError as e:
            QMessageBox.warning(self, "Not possible", str(e))
        self.refresh()

    def _lisn_clicked(self, lisn: str):
        """First click = LISN A, second click = LISN B, like picking the two ends of a cable."""
        self.lisn_a.blockSignals(True)
        self.lisn_b.blockSignals(True)
        self.lisn_b.setCurrentText(self.lisn_a.currentText())
        self.lisn_a.setCurrentText(lisn)
        self.lisn_a.blockSignals(False)
        self.lisn_b.blockSignals(False)
        self.noise_lisn.setCurrentText(lisn)
        self.refresh()

    def _connect(self):
        att = self.branch_att.currentText()
        self._edit(lambda: self.cfg.connect(self.lisn_a.currentText(), self.lisn_b.currentText(),
                                            None if att.startswith("direct") else att))

    def _disconnect(self):
        self._edit(lambda: self.cfg.disconnect(self.lisn_a.currentText(), self.lisn_b.currentText()))

    def _att_changed(self, att, val):
        self._edit(lambda: self.cfg.att_db.__setitem__(att, float(val)))

    def _phase_changed(self, ph, text):
        self._edit(lambda: self.cfg.phases.__setitem__(ph, None if text == NONE else text))

    def _row_changed(self, row, text):
        self._edit(lambda: self.cfg.rows.__setitem__(row, None if text == NONE else text))

    def _inject(self):
        self._edit(lambda: self.cfg.noise.__setitem__(
            self.noise_lisn.currentText(), Noise(self.noise_kind.currentText(), self.noise_level.value())))

    def _stop_noise(self):
        self._edit(lambda: self.cfg.noise.pop(self.noise_lisn.currentText(), None))

    def add_step(self, att="ATT1", db=10.0, minutes=10):
        r = self.steps.rowCount()
        self.steps.insertRow(r)
        c = QComboBox()
        c.addItems(attenuators())
        c.setCurrentText(att)
        self.steps.setCellWidget(r, 0, c)
        self.steps.setItem(r, 1, QTableWidgetItem(f"{db:g}"))
        self.steps.setItem(r, 2, QTableWidgetItem(str(minutes)))

    def scenario_steps(self) -> list[ScenarioStep]:
        return [ScenarioStep(self.steps.cellWidget(r, 0).currentText(), float(self.steps.item(r, 1).text()),
                             int(self.steps.item(r, 2).text())) for r in range(self.steps.rowCount())]

    # ---------------- runs
    def run_scenario(self):
        try:
            series = run_scenario(self.cfg, self.scenario_steps())
        except (ValueError, AttributeError) as e:
            QMessageBox.warning(self, "Scenario", f"Check the steps: {e}")
            return {}
        self.scenario_chart.set_data(series)
        return series

    def run_pings(self):
        res = ping_campaign(self.cfg, self.pings.value())
        self._fill_results(res)
        return res

    def _plot_per_snr(self):
        items = self.results.selectedItems()
        if not items:
            return
        row = self.results.item(items[0].row(), 0).text()
        link = self.cfg.row_link(row)
        pts = sorted(per_vs_snr(self.cfg, row))
        self.per_chart.set_data({row: pts}, (link.snr_db, link.per) if pts else None)

    def apply_to_bench(self):
        used = [a for a in attenuators() if any(b.attenuator == a for b in self.cfg.branches)]
        QMessageBox.information(self, "Applied (simulated)",
                                f"{len(self.cfg.relays())} relays closed, all others open.\n"
                                "Attenuators programmed: "
                                + (", ".join(f"{a} = {self.cfg.att_db[a]:g} dB" for a in used) or "none"))

    # ---------------- file + verify mode
    def set_config(self, cfg: BenchConfig):
        self.cfg = cfg
        self.lock_action.setChecked(False)
        self.scenario_chart.set_data({})
        self.per_chart.set_data({})
        self.refresh()

    def set_locked(self, on: bool):
        self.locked = on
        for wdg in (self.connect_btn, self.disconnect_btn, self.inject_btn, self.stop_noise_btn,
                    *self.att_spins.values(), *self.phase_combos.values(), *self.row_combos.values()):
            wdg.setEnabled(not on)
        self.refresh()

    def save_file(self, path: str | None = None):
        path = path or QFileDialog.getSaveFileName(self, "Save configuration", f"{self.cfg.name}.json",
                                                   "Bench config (*.json)")[0]
        if path:
            self.cfg.name = Path(path).stem
            Path(path).write_text(self.cfg.to_json(), encoding="utf-8")
            self.refresh()
        return path

    def open_file(self, path: str | None = None):
        path = path or QFileDialog.getOpenFileName(self, "Open configuration", "", "Bench config (*.json)")[0]
        if path:
            self.set_config(BenchConfig.from_json(Path(path).read_text(encoding="utf-8")))
            self.lock_action.setChecked(True)          # check before you touch: opens in verify mode
        return path


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 9))
    win = BenchWindow()
    win.resize(1320, 800)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
