#!/usr/bin/python3
import sys, time, copy, threading, os, traceback
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *
from engine import *
import jobs
import album_tools
from stem_dialog import StemSeparationDialog
from ui_design import TOKENS, icon
from transport import Playback, Output
from job_ui import JobsDialog


colors = TOKENS["track_colors"]


LAYOUTS = {
    "Studio": (True, True, 96, 136, 342),
    "Timeline Focus": (False, False, 96, 136, 342),
    "Library": (True, False, 96, 300, 342),
    "Automation": (False, True, 140, 136, 342),
    "Compact": (True, True, 64, 100, 334),
    "Touchscreen": (True, True, 140, 136, 350),
}


def binding_map(defaults, overrides):
    if not isinstance(overrides, dict) or set(overrides) - set(defaults):
        raise ValueError("Shortcut file contains unknown commands.")
    result, used = {}, {}
    for name, default in defaults.items():
        value = overrides.get(name, default)
        if not isinstance(value, str):
            raise ValueError("Shortcut values must be text.")
        seq = QKeySequence.fromString(value, QKeySequence.PortableText)
        key = seq.toString(QKeySequence.PortableText)
        if value and (
            not key or seq.count() != 1 or (seq[0] & 0x01FFFFFF) == Qt.Key_unknown
        ):
            raise ValueError(f"{name}: enter a single key or chord.")
        if key in used:
            raise ValueError(f"{key} is shared by {used[key]} and {name}.")
        if key:
            used[key] = name
        result[name] = key
    return result


def project_color(value, fallback):
    color = QColor(value) if isinstance(value, str) else QColor()
    return color if color.isValid() else QColor(fallback)


def button(label, fn, tip=None):
    b = QPushButton(label)
    b.setToolTip(tip or label)
    b.setFocusPolicy(Qt.TabFocus)
    b.setAccessibleName(tip or label)
    b.clicked.connect(lambda: fn())
    return b


def row(*items):
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    l.setSpacing(4)
    for item in items:
        l.addWidget(item if isinstance(item, QWidget) else QLabel(item))
    return w


def spin(a, b, v, fn=None, dec=2):
    w = QDoubleSpinBox()
    w.setObjectName("numericReadout")
    w.setDecimals(dec)
    w.setRange(a, b)
    w.setValue(v)
    w.setKeyboardTracking(False)
    w.setFont(QFont(TOKENS["font_mono"]))
    w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if fn:
        w.valueChanged.connect(fn)
    return w


def blank():
    return dict(
        version=2,
        clips=[],
        bpm=120,
        back="",
        master=-3,
        lanes=[
            dict(name=f"Lane {i+1}", mute=False, solo=False, gain=0) for i in range(16)
        ],
        files=[],
    )


def clock(t):
    return f"{int(t//60):02}:{t%60:05.2f}"


def guide(w):
    QMessageBox.information(
        w,
        "First mix • Fusion Studio",
        "Drop files on the timeline or Import. Double-click a library row to reuse it.\n\nSelect the backing clip → Set backing. Check the pulse first. Select another clip → Sync. If analysis is uncertain, tap along or enter its original BPM and first beat offset. Check alignment by ear throughout.\n\nOptional Separate uses a locally installed model. Mute the source lane before playing stems.\n\nDrag a clip or its edges. Click ruler to seek. Split, then toggle effects on a section. Space plays. Arrangement edits refresh after the audio buffer. Restart a loop or audition to hear changes. Save and Export to a new file.\n\nSpace play/pause · S split · Delete remove · Ctrl+D duplicate · Ctrl+Z/Y undo/redo · Ctrl+O/S open/save · Ctrl+I import.",
    )


class Library(QTreeWidget):
    def startDrag(self, actions):
        data = QMimeData()
        data.setUrls(
            [QUrl.fromLocalFile(x.data(0, Qt.UserRole)) for x in self.selectedItems()]
        )
        drag = QDrag(self)
        drag.setMimeData(data)
        drag.exec_(Qt.CopyAction)


def diagnostic_time(metric, timeline=False):
    def decorate(func):
        @wraps(func)
        def measured(owner, *args, **kwargs):
            studio = owner.w if timeline else owner
            recorder = studio.diagnostic
            if recorder is None:
                return func(owner, *args, **kwargs)
            start = time.perf_counter()
            if metric == "timeline_paint_ms":
                previous = recorder.last_paint
                recorder.last_paint = start
                if previous is not None:
                    recorder.add("timeline_frame_interval_ms", (start-previous)*1000)
                if recorder.last_input is not None:
                    interaction, when = recorder.last_input
                    if start - when < .25:
                        recorder.add(interaction + "_input_to_paint_ms", (start-when)*1000)
                        if previous is not None and start-previous < .25:
                            recorder.add("interaction_frame_interval_ms", (start-previous)*1000)
                    recorder.last_input = None
            elif metric == "drag_handler_ms" and owner.drag:
                recorder.last_input = "drag", start
            try:
                return func(owner, *args, **kwargs)
            finally:
                if metric != "drag_handler_ms" or owner.drag:
                    recorder.add(metric, (time.perf_counter()-start)*1000)
        return measured
    return decorate


class Timeline(QWidget):
    zoom = 48
    h = 96
    drag = None

    def __init__(self, w):
        super().__init__()
        self.w = w
        self.setAcceptDrops(True)
        self.tiles = {}
        self.setAccessibleName("Mix timeline")
        self.setMouseTracking(True)
        self.hover = None
        self.cursorDrag = None
        self.setToolTip(
            "Click or drag the ruler to move the playhead • Drag body to move • "
            "Drag edge to trim • Ctrl-click for multiple clips"
        )

    def resizeGrid(self):
        self.setFixedSize(
            int(max(50, self.w.total() + 20) * self.zoom) + 142, 42 + 16 * self.h
        )
        self.update()

    def x(self, t):
        return int(142 + t * self.zoom)

    def rect(self, c):
        return QRect(
            self.x(c["start"]),
            45 + self.h * c["lane"],
            max(3, int(duration(c) * self.zoom)),
            self.h - 6,
        )

    @diagnostic_time("waveform_render_ms", timeline=True)
    def peaks(self, p, m, c, box, r, color):
        # Cache rasterized 256-pixel tiles. Preserve the device scale and clip color.
        z = self.zoom
        data = m["peaks"]
        rev = "Reverse" in c["fx"]
        sample = c.get("sample", 0)
        phase = c.get("sample_phase", 0)
        step = 4 if self.w.eco else 2
        base = (
            c["path"],
            id(data),
            c["src"],
            c["speed"],
            c["length"],
            rev,
            sample,
            phase,
            z,
            self.h,
            step,
            color.rgba(),
            self.devicePixelRatioF(),
        )
        center = box.center().y() + 9
        first = max(0, r.left() - box.left()) // 256
        last = min(box.width() - 1, r.right() - box.left()) // 256
        for tile in range(first, last + 1):
            key = base + (tile,)
            if self.w.diagnostic is not None:
                self.w.diagnostic.count("waveform_cache_hits" if key in self.tiles else "waveform_cache_misses")
            if key not in self.tiles:
                lines = []
                left = tile * 256
                half = (self.h - 32) // 2
                span = max(1, math.ceil(step * 25 * c["speed"] / z))
                for dx in range(tile * 256, min(box.width(), (tile + 1) * 256), step):
                    t = dx / z * c["speed"]
                    if sample:
                        t = (t + phase) % sample
                    a = int(
                        (c["src"] + ((sample or c["length"]) - t if rev else t)) * 25
                    )
                    if rev:
                        a = max(0, a - span)
                    peak = max(data[a : a + span] or [0])
                    v = min(
                        (self.h - 32) // 2,
                        max(0, round(peak**0.65 * (self.h - 32) * 0.48)),
                    )
                    if v:
                        lines.append(QLine(dx-left+step, half+step-v, dx-left+step, half+step+v))
                # Include a pen-width border so adjacent tiles keep their edge pixels.
                scale = self.devicePixelRatioF()
                width = min(256, box.width()-left) + step*2
                pixmap = QPixmap(math.ceil(width*scale), math.ceil((2*half+2*step+1)*scale))
                pixmap.setDevicePixelRatio(scale)
                pixmap.fill(Qt.transparent)
                raster = QPainter(pixmap)
                raster.setPen(QPen(color, step - 1))
                if lines:
                    raster.drawLines(lines)
                raster.end()
                budget = max(1, 128 // math.ceil(scale**2))
                while len(self.tiles) >= budget:
                    self.tiles.pop(next(iter(self.tiles)))
                self.tiles[key] = pixmap
            p.drawPixmap(box.left()+tile*256-step, center-(self.h-32)//2-step, self.tiles[key])

    @diagnostic_time("timeline_paint_ms", timeline=True)
    def paintEvent(self, e):
        p = QPainter(self)
        w = self.w
        r = e.rect()
        dirty = e.region()
        z = self.zoom
        left = w.scroll.horizontalScrollBar().value()
        top = w.scroll.verticalScrollBar().value()
        p.fillRect(r, QColor(TOKENS["canvas"]))
        beat = 60 / w.d["bpm"]
        origin = w.origin() % (4 * beat)
        first = math.floor(((r.left() - 142) / z - origin) / beat)
        last = math.ceil(((r.right() - 142) / z - origin) / beat)
        stride = 4 * max(1, math.ceil(83 / (4 * z * beat)))
        grid_step = 1 if z * beat >= 6 else 4 * max(1, math.ceil(6 / (4 * z * beat)))
        for part in dirty.rects():
            if part.bottom() < 42:
                continue
            start = math.floor(((part.left()-142)/z-origin)/beat)
            finish = math.ceil(((part.right()-142)/z-origin)/beat)
            bars, beats = [], []
            for i in range(start // grid_step * grid_step, finish+1, grid_step):
                x = self.x(i*beat+origin)
                lines = bars if i % 4 == 0 else beats
                lines.append(QLine(x, max(42, part.top()), x, part.bottom()))
            for color, lines in (("#414351", bars), ("#242630", beats)):
                if lines:
                    p.setPen(QColor(color))
                    p.drawLines(lines)
        p.setPen(QColor("#343640"))
        for i in range(16):
            y = 42 + i*self.h
            if r.top() <= y <= r.bottom():
                p.drawLine(r.left(), y, r.right(), y)
        if not w.d["clips"]:
            # Helpful guidance is painted only while the arrangement is empty;
            # it adds no idle timer or animation.
            viewport = w.scroll.viewport().rect()
            center_x = left + max(142, viewport.width()) // 2
            center_y = top + viewport.height() // 2
            p.save()
            p.setPen(QColor(TOKENS["text"]))
            title_font = QFont(TOKENS["font_ui"], 11)
            title_font.setWeight(QFont.DemiBold)
            p.setFont(title_font)
            p.drawText(center_x - 300, center_y - 8, 600, 24,
                       Qt.AlignCenter, "DROP AUDIO TO BEGIN")
            p.setPen(QColor(TOKENS["text_dim"]))
            p.setFont(QFont(TOKENS["font_ui"], 9))
            p.drawText(center_x - 340, center_y + 17, 680, 22,
                       Qt.AlignCenter,
                       "Place a backing track on any lane, then add vocals or other songs below.")
            p.restore()
        for c in w.d["clips"]:
            box = self.rect(c)
            if not dirty.intersects(box.adjusted(-1, -1, 1, 1)):
                continue
            lane = w.d["lanes"][c["lane"]]
            base = project_color(lane.get("color"), colors[c["lane"] % 5])
            color = project_color(c.get("color"), base.name())
            m = w.media.get(c["path"])
            p.fillRect(box, color.darker(320) if m else QColor("#742934"))
            p.setPen(QPen(QColor("white") if c["id"] in w.sel else color, 2))
            p.drawRect(box)
            p.save()
            p.setClipRect(box)
            p.setPen(QColor("#E4E5EC"))
            p.fillRect(
                box.left() + 1, box.top() + 1, box.width() - 1, 20, color.darker(240)
            )
            label = (
                ("★ " if c["id"] == w.d["back"] else "")
                + (m["title"] if m else "Missing • " + Path(c["path"]).name)
                + ("  ↻" if c.get("sample") else "")
            )
            metrics = p.fontMetrics()
            if c["bpm"] and box.width() > metrics.horizontalAdvance(label) + 100:
                label += f"   •   {c['bpm']*c['speed']:.1f} BPM"
            p.drawText(
                box.left() + 6,
                box.top() + 17,
                metrics.elidedText(label, Qt.ElideRight, max(0, box.width() - 12)),
            )
            if m:
                waveform = dirty.intersected(QRegion(box))
                for part in waveform.rects():
                    p.save()
                    p.setClipRect(part, Qt.IntersectClip)
                    self.peaks(p, m, c, box, part, color)
                    p.restore()
            for side in ("in", "out"):
                width = min(box.width(), int(c.get("mix_" + side, 0) * z))
                if width:
                    x = box.left() if side == "in" else box.right() - width
                    p.fillRect(
                        x, box.top(), width, box.height(), QColor(225, 225, 255, 24)
                    )
                    p.setPen(QPen(QColor("#E4E5EC"), 2))
                    p.drawPolyline(
                        QPolygonF(
                            [
                                QPointF(
                                    x + width * j / 32,
                                    box.bottom()
                                    - (box.height() - 21)
                                    * math.sin(
                                        (j if side == "in" else 32 - j) * math.pi / 64
                                    ),
                                )
                                for j in range(33)
                            ]
                        )
                    )
            p.setPen(QColor("#D8DCF0"))
            if c["bpm"] and z * 60 / (c["bpm"] * c["speed"]) >= 5:
                step = 60 / c["bpm"] / c["speed"]
                bottom = box.bottom()
                clip_end = end(c)
                lines = []
                for part in dirty.intersected(QRegion(box)).rects():
                    if part.bottom() < bottom-6:
                        continue
                    clip_anchor = anchor(c)
                    t = clip_anchor + math.ceil(
                        (max(c["start"], (part.left()-142)/z)-clip_anchor)/step
                    )*step
                    limit = min(clip_end, (part.right()+1-142)/z)
                    while t < limit:
                        x = self.x(t)
                        lines.append(QLine(x, bottom, x, bottom-6))
                        t += step
                if lines:
                    p.drawLines(lines)
            if w.showGain and c["id"] in w.sel and c.get("gain_points"):
                points = [self.keyPos(c, point) for point in c["gain_points"]]
                p.setPen(QPen(QColor("#FFCC79"), 2))
                line = points
                if c.get("gain_mode") == "Hold":
                    line = [points[0]]
                    for before, after in zip(points, points[1:]):
                        line.extend([QPoint(after.x(), before.y()), after])
                p.drawPolyline(QPolygon(line))
                p.setBrush(QColor("#FFCC79"))
                for index, point in enumerate(points):
                    active = (c["id"], index)
                    radius = 6 if active in (self.hover, w.activeGain) else 4
                    p.setBrush(
                        QColor("#FFFFFF" if active == w.activeGain else "#FFCC79")
                    )
                    p.drawPolygon(
                        QPolygon(
                            [
                                point + QPoint(-radius, 0),
                                point + QPoint(0, -radius),
                                point + QPoint(radius, 0),
                                point + QPoint(0, radius),
                            ]
                        )
                    )
            if self.hover and self.hover[0] == c["id"]:
                handle = self.hover[1]
                if handle in ("left", "right"):
                    x = box.left() + 2 if handle == "left" else box.right() - 2
                    p.setPen(QPen(QColor("#FFCC79"), 3))
                    p.drawLine(x, box.top() + 4, x, box.bottom() - 4)
            p.restore()
        # The scroll area repaints these strips after scrolling in either axis.
        p.fillRect(r.left(), top, r.width(), 42, QColor(TOKENS["panel"]))
        for i in range(first // stride * stride, last + 1, stride):
            t = i * beat + origin
            x = self.x(t)
            if i % 4:
                continue
            p.setPen(QColor("#858B9D"))
            p.drawLine(x, top + 33, x, top + 41)
            if i % stride == 0:
                p.drawText(x + 4, top + 15, clock(t))
                p.setPen(QColor("#C8C1F7"))
                p.drawText(x + 4, top + 32, f"Bar {i//4+1}")
        x = self.x(w.posn)
        p.setPen(QPen(QColor("#FFCC79"), 2))
        p.drawLine(x, top, x, self.height())
        if r.left() < left + 143:
            for i, lane in enumerate(w.d["lanes"]):
                y = 42 + i * self.h
                if y + self.h <= top or y > r.bottom():
                    continue
                p.fillRect(left, y, 142, self.h - 1, QColor(TOKENS["panel"]))
                p.fillRect(
                    left + 4,
                    y + 7,
                    3,
                    self.h - 15,
                    project_color(lane.get("color"), colors[i % 5]),
                )
                p.setPen(QColor("#E4E5EC"))
                p.drawText(
                    left + 14,
                    y + 22,
                    p.fontMetrics().elidedText(lane["name"], Qt.ElideRight, 122),
                )
                p.setPen(QColor("#AEB4C7"))
                p.drawText(
                    left + 14,
                    y + 44,
                    ("MUTE " if lane["mute"] else "")
                    + ("SOLO " if lane["solo"] else "")
                    + str(lane["gain"])
                    + " dB",
                )
            p.fillRect(left, top, 142, 42, QColor("#252831"))
            p.setPen(QColor("#BCAEFF"))
            p.drawText(left + 13, top + 26, "ARRANGEMENT")

    def keyPos(self, clip, point):
        box = self.rect(clip)
        x, level = point
        return QPoint(
            box.left() + round(x * (box.width() - 1)),
            box.bottom() - 8 - round(level * (box.height() - 30)),
        )

    def hit(self, point):
        w = self.w
        if (
            point.x() < 142 + w.scroll.horizontalScrollBar().value()
            or point.y() <= 42 + w.scroll.verticalScrollBar().value()
        ):
            return None, None
        for clip in reversed(w.d["clips"]):
            box = self.rect(clip)
            if not box.contains(point):
                continue
            if w.showGain and clip["id"] in w.sel:
                for index, key in enumerate(clip.get("gain_points", [])):
                    if (point - self.keyPos(clip, key)).manhattanLength() <= 12:
                        return clip, index
            if point.x() - box.left() < min(8, box.width() / 3):
                return clip, "left"
            if box.right() - point.x() < min(8, box.width() / 3):
                return clip, "right"
            return clip, "move"
        return None, None

    def showHandle(self, clip, handle):
        key = (clip["id"], handle) if clip else None
        if key == self.hover:
            return
        self.hover = key
        if clip:
            text = {
                "left": "Trim start",
                "right": "Extend loop" if clip.get("sample") else "Trim end",
                "move": "Move clip",
            }.get(handle, "Move gain keyframe")
            if isinstance(handle, int):
                x, gain = clip["gain_points"][handle]
                text = f"Gain point • {x*duration(clip):.2f} s · {gain:.0%}"
            self.w.clipHint.setText(text)
            self.setCursor(
                Qt.SizeHorCursor if handle in ("left", "right") else Qt.SizeAllCursor
            )
        else:
            self.unsetCursor()
            self.w.clipHint.clear()
        self.update()

    def leaveEvent(self, event):
        if not self.drag:
            self.showHandle(None, None)
        super().leaveEvent(event)

    def contextMenuEvent(self, event):
        clip, handle = self.hit(event.pos())
        if clip and isinstance(handle, int):
            menu = QMenu(self)
            change = menu.addAction("Edit gain point…")
            remove = menu.addAction("Delete gain keyframe")
            action = menu.exec_(event.globalPos())
            if action is change:
                self.w.editGain(clip, handle)
            elif action is remove:
                self.w.edit(
                    lambda: clip.update(
                        gain_points=[
                            point
                            for i, point in enumerate(clip["gain_points"])
                            if i != handle
                        ]
                    )
                )

    def mouseDoubleClickEvent(self, event):
        clip, handle = self.hit(event.pos())
        if clip and handle == "move" and clip["id"] in self.w.sel:
            box = self.rect(clip)
            if event.y() >= box.top() + 23:
                frac = (event.x() - box.left()) / max(1, box.width() - 1)
                level = min(
                    1, max(0, (box.bottom() - 8 - event.y()) / (box.height() - 30))
                )
                self.w.addGain(clip, frac, level)

    def lane(self, y):
        return min(15, max(0, (y - 42) // self.h))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.w.add(
            [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()],
            self.lane(e.pos().y()),
            max(0, (e.pos().x() - 142) / self.zoom),
        )
        e.acceptProposedAction()

    def mousePressEvent(self, e):
        w = self.w
        if e.button() != Qt.LeftButton:
            return
        if e.x() < 142 + w.scroll.horizontalScrollBar().value():
            if e.y() > 42 + w.scroll.verticalScrollBar().value():
                return w.laneEdit(self.lane(e.y()))
            return
        if e.y() <= 42 + w.scroll.verticalScrollBar().value():
            target = max(0, (e.x() - 142) / self.zoom)
            self.cursorDrag = {
                "origin": e.pos(), "target": target, "moved": False,
                "was_playing": bool(w.player),
            }
            w.posn = target
            w.updateClock()
            self.update()
            return
        c, handle = self.hit(e.pos())
        if c:
            if e.modifiers() & Qt.ControlModifier:
                w.sel.symmetric_difference_update({c["id"]})
            elif c["id"] not in w.sel:
                w.sel = {c["id"]}
            w.activeGain = (c["id"], handle) if isinstance(handle, int) else None
            w.refresh()
            if c["id"] in w.sel:
                self.drag = (e.pos(), c["id"], handle, copy.deepcopy(w.d))
                self.showHandle(c, handle)
            return
        w.seek(max(0, (e.x() - 142) / self.zoom))

    @diagnostic_time("drag_handler_ms", timeline=True)
    def mouseMoveEvent(self, e):
        if self.cursorDrag is not None:
            drag = self.cursorDrag
            target = max(0, (e.x() - 142) / self.zoom)
            if not drag["moved"] and abs(e.x() - drag["origin"].x()) >= 3:
                drag["moved"] = True
                if self.w.player:
                    self.w.stop(False)
            drag["target"] = target
            self.w.posn = target
            self.w.updateClock()
            self.update()
            if drag["moved"] and self.w.scrubAudioEnabled():
                self.w.scheduleScrubPreview(target)
            return
        if not self.drag:
            self.showHandle(*self.hit(e.pos()))
            return
        pt, k, edge, old = self.drag
        w = self.w
        dx = (e.x() - pt.x()) / self.zoom
        dy = self.lane(e.y()) - self.lane(pt.y())
        base = next(c for c in old["clips"] if c["id"] == k)
        t = end(base) if edge == "right" else base["start"]
        if not e.modifiers() & Qt.ShiftModifier and not isinstance(edge, int):
            dx = w.snap_time(t + dx, set(w.sel)) - t
        for c, a in zip(w.d["clips"], old["clips"]):
            if c["id"] not in w.sel:
                continue
            if edge == "move":
                c.update(
                    start=max(0, a["start"] + dx), lane=min(15, max(0, a["lane"] + dy))
                )
            elif c["id"] == k:
                c.update(a)
                if edge == "left" and 0.01 < dx < duration(a) - 0.01:
                    c.update(split(c, t + dx), id=k)
                if edge == "right":
                    if a.get("sample"):
                        available = max(
                            0.02, min(86400 / a["speed"], 86400 - a["start"])
                        )
                        c["length"] = (
                            max(0.02, min(available, duration(a) + dx)) * a["speed"]
                        )
                    elif 0.01 < -dx < duration(a) - 0.01:
                        split(c, t + dx)
                if isinstance(edge, int):
                    points = [list(key) for key in a["gain_points"]]
                    box = self.rect(a)
                    lo = points[edge - 1][0] + 0.00001 if edge else 0
                    hi = points[edge + 1][0] - 0.00001 if edge + 1 < len(points) else 1
                    x, gain = points[edge]
                    points[edge] = [
                        min(
                            hi, max(lo, x + (e.x() - pt.x()) / max(1, box.width() - 1))
                        ),
                        min(1, max(0, gain - (e.y() - pt.y()) / (box.height() - 30))),
                    ]
                    c["gain_points"] = points
        if edge == "right" and base.get("sample"):
            self.resizeGrid()
        self.update()

    def mouseReleaseEvent(self, e):
        if self.cursorDrag is not None:
            drag = self.cursorDrag
            drag["target"] = max(0, (e.x() - 142) / self.zoom)
            self.cursorDrag = None
            self.w.finishCursorDrag(drag)
            return
        if self.drag:
            old = self.drag[-1]
            self.drag = None
            if old != self.w.d:
                self.w.record(old)


class Studio(QMainWindow):
    progress = pyqtSignal(str)
    done = pyqtSignal(object)
    jobProgress = pyqtSignal(object)
    updateResult = pyqtSignal(str, bool)

    def __init__(self):
        super().__init__()
        self.diagnostic = None
        self.diagnostic_load = None
        self.diagnostics_dialog = None
        self.d = blank()
        self.media = {}
        self.sel = set()
        self.undo = []
        self.redo = []
        self.copied = []
        self.posn = 0
        self.player = None
        self.beat_preview = None
        self._jobs = {}
        self._job_context = threading.local()
        self._job_cancel = threading.Event()
        self._job_sequence = 0
        self._job_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="fusion-job")
        self.taps = []
        self.path = None
        self.dirty = False
        self.recovery = CACHE / "recovery.json"
        CACHE.mkdir(exist_ok=True, parents=True)
        self.resize(1350, 820)
        self.setWindowTitle("Fusion Studio  •  Untitled")
        main = QWidget()
        self.pages = QStackedWidget()
        shell = QWidget()
        shellLayout = QHBoxLayout(shell)
        shellLayout.setContentsMargins(0, 0, 0, 0)
        shellLayout.setSpacing(0)
        self.setCentralWidget(shell)
        rail = QWidget()
        rail.setObjectName("navRail")
        rail.setFixedWidth(66)
        nav = QVBoxLayout(rail)
        nav.setContentsMargins(4, 5, 4, 4)
        nav.setSpacing(3)
        shellLayout.addWidget(rail)
        shellLayout.addWidget(self.pages, 1)
        self.pages.addWidget(main)
        self.studioPage = main
        self.beatPage = None
        self.beatFrame = None
        self.settingsPage = None
        self.libraryWorkspace = False
        self.defaultIcon = QApplication.instance().windowIcon()
        layout = QVBoxLayout(main)

        def tools(items):
            return row(*[button(s, f) for s, f in items])

        self.prefs = QSettings("Eandab0t", "Fusion Studio")
        self.showGain = self.prefs.value("showGain", True, type=bool)
        self.activeGain = None
        self.session = uid()
        self._manager = None
        self.prefabsWindow = None
        self.ui_extensions = {}
        self.register_ui_extension("beatlab", "Beat Lab", self.showBeatLab, "beatLab")
        self.register_ui_extension("beatalign", "Beat Alignment", self.showAlignment)
        self.register_ui_extension("smartsync", "Smart Sync", self.showSmartSync)
        self.register_ui_extension("downloads", "Media Downloader", self.showMedia)
        self.register_ui_extension("visualizer", "Audio Visualizer", self.showVisualizer,
                                   "extensions/visualizer/enabled")
        self.register_ui_extension("prefabs", "Prefabs", self.showPrefabs, "prefabs")
        self.register_ui_extension("prefabsonline", "Prefabs Online (Internet Archive)",
                                   self.showPrefabsOnline)
        self.register_ui_extension("mic", "Microphone Recorder", self.showMicRecorder)
        menu = self.menuBar()
        self.menuActions = {}
        self.checkingUpdate = False
        for caption, items in [
            (
                "&File",
                [
                    ("New", self.new),
                    ("Open…", self.open),
                    ("Save", self.save),
                    ("Save as…", lambda: self.save(True)),
                    ("Import audio…", self.pick),
                    ("Download Media…", self.showMedia),
                    ("Album Maker…", self.albumMaker),
                    ("Extensions…", self.showTools),
                    ("Beat Lab…", self.showBeatLab),
                    ("Prefabs…", self.showPrefabs),
                    ("Export…", self.export),
                ],
            ),
            (
                "&Edit",
                [
                    ("Undo", self.back),
                    ("Redo", lambda: self.back(True)),
                    ("Split at cursor", self.cut),
                    ("Split at nearest beat", lambda: self.cut(1)),
                    ("Split at nearest bar", lambda: self.cut(4)),
                    ("Duplicate", self.duplicate),
                    ("Copy", self.copy),
                    ("Paste", self.paste),
                    ("Delete", self.remove),
                    ("Select timeline clip…", self.chooseClip),
                    ("Clip color…", self.clipColor),
                    ("Reset clip colors", self.resetClipColors),
                    ("Lane controls…", self.selectedLane),
                    ("Gain points…", self.gainPoints),
                    ("Show or hide gain points", self.toggleGain),
                ],
            ),
            (
                "&Mix",
                [
                    ("Automix selected library tracks…", self.autoMix),
                    ("Tracklist…", self.tracklist),
                    ("Album Maker…", self.albumMaker),
                    ("Check mix levels…", self.mixHealth),
                    ("Transition editor", self.transitionEditor),
                    ("Mark downbeat at cursor", self.downbeat),
                    ("Analyze", self.reanalyze),
                    ("Set backing", self.backing),
                    ("Sync selected", self.syncSelected),
                    ("Sync all", lambda: self.syncSelected(True)),
                    ("Separate stems", self.stems),
                    ("Change lane height", self.heightToggle),
                ],
            ),
            (
                "&View",
                [
                    ("Command palette…", self.palette),
                    ("Keyboard shortcuts…", self.shortcuts),
                    ("Workspace layout…", self.layoutChooser),
                    ("Appearance…", self.appearanceSettings),
                    ("Settings…", self.settingsHub),
                ],
            ),
            (
                "&Help",
                [
                    ("Guide and shortcuts", lambda: guide(self)),
                    ("Check for updates…", lambda: self.checkUpdate(manual=True)),
                    ("Check for updates automatically", self.automaticUpdates),
                    ("Diagnostics…", self.showDiagnostics),
                    ("About Fusion Studio", self.about),
                ],
            ),
        ]:
            group = menu.addMenu(caption)
            for text, fn in items:
                act = group.addAction(text)
                self.menuActions[text] = act
                act.triggered.connect(lambda _, f=fn: f())
        self.extensionsMenu = menu.addMenu("&Extensions")
        from user_extensions import UserExtensionHost
        self.userExtensionHost = UserExtensionHost(self)
        self.restoreUserExtensions()
        self.menuActions["Extensions hub"] = self.extensionsMenu.addAction("Manage Extensions…")
        self.menuActions["Extensions hub"].triggered.connect(self.showTools)
        bar = self.addToolBar("Studio")
        bar.setMovable(False)
        brand = QLabel("  FUSION  /  STUDIO    ")
        brand.setObjectName("brand")
        self.brandIcon = QLabel()
        self.brandIcon.setPixmap(self.defaultIcon.pixmap(22, 22))
        bar.addWidget(self.brandIcon)
        bar.addWidget(brand)
        self.navigation = QButtonGroup(self)
        for label, key, action in (
            ("Studio", "studio", self.showStudio),
            ("Library", "library", self.showLibrary),
            ("Settings", "settings", self.settingsHub),
            ("Extensions", "extensions", self.showTools),
            *((name, key, action) for key, (name, action, _) in self.ui_extensions.items()),
        ):
            control = QToolButton()
            control.setObjectName("nav-" + key)
            control.setText({"downloads": "Media", "beatalign": "Align", "visualizer": "Visualize", "smartsync": "Sync", "prefabsonline": "Online", "mic": "Record"}.get(key, label))
            control.setAccessibleName(label)
            control.setToolTip(label)
            control.setIcon(icon({"prefabs": "library", "smartsync": "beatalign", "prefabsonline": "library"}.get(key, key)))
            control.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            control.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            if key in ("studio", "library", "settings", "beatlab"):
                control.setCheckable(True)
                self.navigation.addButton(control)
            control.clicked.connect(lambda checked, fn=action: fn())
            nav.addWidget(control)
        nav.addStretch()
        self.updateExtensionNavigation()
        rail.findChild(QToolButton, "nav-studio").setChecked(True)
        self.libraryToggle = button("Library", self.toggleLibrary)
        self.libraryToggle.setCheckable(True)
        self.libraryToggle.setChecked(True)
        bar.addWidget(self.libraryToggle)
        self.inspectorToggle = QPushButton("Inspector")
        self.inspectorToggle.setCheckable(True)
        self.inspectorToggle.setChecked(True)
        self.inspectorToggle.setToolTip("Show or hide the clip inspector")
        bar.addWidget(self.inspectorToggle)
        for label, key, action in (
            ("Import", "import", self.pick), ("Save", "save", self.save),
            ("Undo", "undo", self.back), ("Redo", "redo", lambda: self.back(True)),
            ("Split", "split", self.cut),
        ):
            control = QToolButton()
            control.setIcon(icon(key))
            control.setText(label)
            control.setAccessibleName(label)
            control.setToolTip(label)
            control.clicked.connect(lambda checked, fn=action: fn())
            bar.addWidget(control)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        bar.addWidget(spacer)
        self.ecoToggle = QCheckBox("Eco")
        self.ecoToggle.setToolTip(
            "One media worker, 10 Hz timeline and simplified peaks"
        )
        self.ecoToggle.toggled.connect(lambda on: self.applyPerformance("Battery Saver" if on else "Balanced"))
        bar.addWidget(self.ecoToggle)
        export = button("Export…", self.export)
        export.setObjectName("action-export")
        export.setIcon(icon("export"))
        bar.addWidget(export)
        layout.setContentsMargins(6, 5, 6, 4)
        layout.setSpacing(5)
        self.browserSplitter = QSplitter(Qt.Horizontal)
        layout.addWidget(self.browserSplitter, 1)
        self.libraryPane = QWidget()
        libraryLayout = QVBoxLayout(self.libraryPane)
        libraryLayout.setContentsMargins(0, 0, 0, 0)
        self.browserSplitter.addWidget(self.libraryPane)
        self.lib = Library()
        self.lib.setHeaderLabels(
            [
                "Song • double-click to add",
                "Artist",
                "Time",
                "BPM",
                "Pulse score",
                "Key / Camelot",
                "Format",
                "Status",
            ]
        )
        self.lib.setColumnWidth(0, 270)
        self.lib.setColumnWidth(5, 132)
        self.lib.setSortingEnabled(True)
        self.lib.setDragEnabled(True)
        self.lib.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.lib.setRootIsDecorated(False)
        self.lib.setMinimumHeight(72)
        self.lib.setAlternatingRowColors(True)
        self.lib.itemDoubleClicked.connect(
            lambda item, col: self.add([item.data(0, Qt.UserRole)])
        )
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search library")
        self.find.textChanged.connect(self.filter)
        libraryLayout.addWidget(QLabel("Media Library"))
        libraryLayout.addWidget(self.find)
        media = QToolButton()
        media.setText("Library actions")
        media.setPopupMode(QToolButton.InstantPopup)
        actions = QMenu(media)
        for label, action in (
            ("Preview song", self.preview), ("Automix…", self.autoMix),
            ("Relink missing", self.relink), ("Local Prefabs…", self.showPrefabs),
        ):
            actions.addAction(label).triggered.connect(action)
        media.setMenu(actions)
        libraryLayout.addWidget(media)
        self.lib.setHeaderLabels(["Title", "Artist", "Time", "BPM", "Pulse score",
                                  "Key / Camelot", "Format", "Status"])
        self.lib.setColumnWidth(0, 144)
        libraryLayout.addWidget(self.lib)
        editor = self.editor = QWidget()
        self.browserSplitter.addWidget(editor)
        stage = QVBoxLayout(editor)
        stage.setContentsMargins(0, 0, 0, 0)
        self.browserSplitter.setChildrenCollapsible(False)
        self.browserSplitter.setSizes([220, 820])
        self.browserSplitter.setStretchFactor(1, 1)
        self.bpm = spin(30, 300, 120, self.tempo)
        self.master = spin(
            -60, 12, -3, lambda x: self.edit(lambda: self.d.update(master=x)), 1
        )
        self.clock = QLabel()
        self.clock.setObjectName("rackClock")
        self.clock.setWordWrap(True)
        self.snap = QComboBox()
        for s, n in [("Free", 0), ("¼ beat", .25), ("Beat", 1), ("Bar", 4),
                     ("½ beat", .5), ("⅛ beat", .125), ("1/16 beat", .0625),
                     ("Clip edge", "edge"), ("Playhead", "playhead"), ("Transient", "transient")]:
            self.snap.addItem(s, n)
        self.snap.setToolTip("Choose snapping. Hold Shift while dragging to bypass.")
        self.loop = QCheckBox("Loop clip")
        self.loop.setToolTip("Repeat the arrangement within the selected clip bounds")
        self.follow = QCheckBox("Follow")
        self.follow.setChecked(True)
        self.tl = Timeline(self)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.tl)
        self.meter = QProgressBar()
        self.meter.setFixedWidth(108)
        self.meter.setRange(0, 60)
        self.meter.setValue(0)
        self.meter.setFormat("−∞ dB")
        self.meter.setToolTip("Stereo sample peak before device output • dBFS")
        self.meter.setAccessibleName("Output peak")
        for scrollBar in (
            self.scroll.horizontalScrollBar(),
            self.scroll.verticalScrollBar(),
        ):
            scrollBar.valueChanged.connect(lambda _: self.tl.update())
        play = button("Play / Pause", self.play)
        play.setObjectName("transport-play")
        play.setIcon(icon("play", TOKENS["plum"], 18))
        stop = button("Stop", self.stop)
        stop.setIcon(icon("stop"))
        stage.addWidget(row(play, stop, self.clock, self.meter, "BPM", self.bpm))
        zoom_out = button("−", lambda: self.zoom(.7), "Zoom out")
        zoom_in = button("+", lambda: self.zoom(1.4), "Zoom in")
        zoom_out.setIcon(icon("zoom_out"))
        zoom_in.setIcon(icon("zoom_in"))
        stage.addWidget(row("Snap", self.snap, self.loop, self.follow, "Master dB",
                            self.master, zoom_out, zoom_in))
        body = self.body = QSplitter(Qt.Horizontal)
        stage.addWidget(body, 1)
        body.addWidget(self.scroll)
        self.panel = QScrollArea()
        self.panel.setMinimumWidth(250)
        self.panel.setWidgetResizable(True)
        self.panel.setObjectName("inspector")
        body.addWidget(self.panel)
        self.inspectorToggle.toggled.connect(self.panel.setVisible)
        body.setChildrenCollapsible(False)
        body.setSizes([710, 300])
        body.setStretchFactor(0, 1)
        self.clipHint = QLabel()
        self.clipHint.setMinimumWidth(132)
        self.msg = QLabel("Import a backing track, then select Set backing.")
        self.msg.setWordWrap(True)
        self.msg.setMaximumHeight(52)
        self.msg.setTextFormat(Qt.PlainText)
        self.cancelBtn = button("Cancel task", self._cancelLatestJob)
        self.cancelBtn.hide()
        self.jobsBtn = button("Jobs", self.showJobs)
        self.jobsBtn.setObjectName("action-jobs")
        self.jobsBtn.setToolTip("View progress and cancel individual background jobs")
        layout.addWidget(row(self.msg, self.clipHint, self.cancelBtn, self.jobsBtn))
        self.progress.connect(self.msg.setText)
        self.done.connect(self.finish)
        self.jobProgress.connect(self._updateJobProgress)
        self._job_history = []
        self._job_center = None
        self.commands = {
            "Play / Pause": ("Space", self.play),
            "Split at cursor": ("S", self.cut),
            "Delete": ("Delete", self.remove),
            "Duplicate": ("Ctrl+D", self.duplicate),
            "Undo": ("Ctrl+Z", self.back),
            "Redo": ("Ctrl+Shift+Z", lambda: self.back(True)),
            "Save": ("Ctrl+S", self.save),
            "Save as…": ("Ctrl+Shift+S", lambda: self.save(True)),
            "Open…": ("Ctrl+O", self.open),
            "Import audio…": ("Ctrl+I", self.pick),
            "Copy": ("Ctrl+C", self.copy),
            "Paste": ("Ctrl+V", self.paste),
            "Fit timeline": ("F", self.fitTimeline),
            "Project start": ("Home", lambda: self.seek(0)),
            "Project end": ("End", lambda: self.seek(self.total())),
            "Toggle loop": ("L", self.loop.toggle),
            "Toggle snapping": (
                "G",
                lambda: self.snap.setCurrentIndex(0 if self.snap.currentIndex() else 2),
            ),
            "Command palette…": ("Ctrl+K", self.palette),
        }
        self.keys = {}
        for name, (_, handler) in self.commands.items():
            shortcut = QShortcut(QKeySequence(), self, activated=handler)
            shortcut.setAutoRepeat(False)
            self.keys[name] = shortcut
        try:
            self.applyBindings(self.preference("keys", {}))
        except ValueError:
            self.applyBindings({})
        QApplication.instance().focusChanged.connect(self.shortcutFocus)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.scrubTimer = QTimer(self)
        self.scrubTimer.setSingleShot(True)
        self.scrubTimer.setInterval(400)
        self.scrubTimer.timeout.connect(self.scrubPreviewTick)
        self._scrubPreviewPlaying = False
        self.output = None
        self.eco = False
        self.looping = False
        self.reloadTimer = QTimer(self)
        self.reloadTimer.setSingleShot(True)
        self.reloadTimer.timeout.connect(self.refreshAudio)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(20)
        self.next_meter = 0
        self.updateClock()
        self.refresh()
        self.applyLayout(self.prefs.value("layout", "Studio"))
        if self.prefs.contains("v2Panels"):
            panels = self.preference("v2Panels", [])
            if (not isinstance(panels, list) or len(panels) != 4
                    or any(type(flag) is not bool for flag in panels[:2])
                    or any(type(width) is not int for width in panels[2:])):
                panels = [True, True, 220, 300]
            library, inspector, left, right = panels
            left, right = max(180, min(320, left)), max(250, min(330, right))
            self.libraryToggle.setChecked(library)
            self.toggleLibrary()
            self.inspectorToggle.setChecked(inspector)
            self.browserSplitter.setSizes([left, max(400, self.width() - left)])
            self.body.setSizes([max(300, self.width() - left - right), right])
        import engine
        engine.ANALYSIS_LIMIT = self.prefs.value("analysisCacheMiB", 2048, type=int)*1024**2
        profile = self.prefs.value("performanceProfile", "")
        if profile:
            self.applyPerformance(profile, update_quality=False)
        auto = self.menuActions["Check for updates automatically"]
        auto.setCheckable(True)
        auto.setChecked(self.prefs.value("autoUpdates", False, type=bool))
        self.updateResult.connect(self.showUpdateResult)
        self.updateTimer = QTimer(self)
        self.updateTimer.setInterval(15 * 60 * 1000)
        self.updateTimer.timeout.connect(self.checkUpdate)
        if auto.isChecked():
            self.updateTimer.start()
            QTimer.singleShot(2000, lambda: auto.isChecked() and self.checkUpdate())


    def preference(self, key, default):
        try:
            return json.loads(self.prefs.value(key, json.dumps(default)))
        except (TypeError, ValueError):
            return default

    def applyBindings(self, overrides):
        defaults = {name: default for name, (default, _) in self.commands.items()}
        values = binding_map(defaults, overrides)
        self.bindings = values
        for name, key in values.items():
            self.keys[name].setKey(
                QKeySequence.fromString(key, QKeySequence.PortableText)
            )
            if name in self.menuActions:
                # A single registered QShortcut owns dispatch. The menu shows its hint.
                self.menuActions[name].setText(name + ("\t" + key if key else ""))

    def shortcutFocus(self, _, focus):
        editing = isinstance(
            focus,
            (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QKeySequenceEdit),
        )
        for shortcut in self.keys.values():
            shortcut.setEnabled(
                focus is not None and focus.window() is self and not editing
                and self.pages.currentWidget() is self.studioPage
            )

    def commandList(self, title, labels):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        query = QLineEdit()
        query.setPlaceholderText("Search commands")
        query.setAccessibleName("Search commands")
        items = QListWidget()
        items.setAccessibleName("Commands")
        for name in labels:
            key = self.bindings.get(name, "")
            item = QListWidgetItem(name + ("   ·   " + key if key else ""))
            item.setData(Qt.UserRole, name)
            items.addItem(item)

        def filter_items(value):
            for i in range(items.count()):
                item = items.item(i)
                item.setHidden(value.casefold() not in item.text().casefold())

        query.textChanged.connect(filter_items)
        layout.addWidget(query)
        layout.addWidget(items)
        query.setFocus()
        dialog.resize(460, 430)
        return dialog, layout, items

    def palette(self):
        dialog, layout, items = self.commandList(
            "Command palette", list(dict.fromkeys([*self.commands, *self.menuActions]))
        )

        def run():
            item = items.currentItem()
            if item and not item.isHidden():
                name = item.data(Qt.UserRole)
                dialog.accept()
                if name in self.commands:
                    self.commands[name][1]()
                else:
                    self.menuActions[name].trigger()

        items.itemActivated.connect(lambda _: run())
        layout.addWidget(button("Run selected command", run))
        dialog.exec_()

    def shortcuts(self):
        dialog, layout, items = self.commandList("Keyboard shortcuts", self.commands)

        def selected():
            item = items.currentItem()
            return item.data(Qt.UserRole) if item and not item.isHidden() else None

        def save(values):
            try:
                self.applyBindings(values)
            except ValueError as exc:
                QMessageBox.warning(dialog, "Shortcut conflict", str(exc))
                return
            self.prefs.setValue("keys", json.dumps(self.bindings))
            for i in range(items.count()):
                item = items.item(i)
                name = item.data(Qt.UserRole)
                item.setText(
                    name
                    + ("   ·   " + self.bindings[name] if self.bindings[name] else "")
                )

        def reassign():
            name = selected()
            if not name:
                return
            capture = QDialog(dialog)
            capture.setWindowTitle(name)
            form = QFormLayout(capture)
            edit = QKeySequenceEdit(QKeySequence(self.bindings[name]))
            edit.setAccessibleName("New shortcut")
            form.addRow("Press a shortcut", edit)
            form.addRow(button("Clear", edit.clear))
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.accepted.connect(capture.accept)
            buttons.rejected.connect(capture.reject)
            form.addRow(buttons)
            edit.setFocus()
            if capture.exec_():
                save(
                    {
                        **self.bindings,
                        name: edit.keySequence().toString(QKeySequence.PortableText),
                    }
                )

        def reset():
            name = selected()
            if name:
                save({**self.bindings, name: self.commands[name][0]})

        def transfer(export):
            picker = (
                QFileDialog.getSaveFileName if export else QFileDialog.getOpenFileName
            )
            path = picker(
                dialog,
                "Export shortcuts" if export else "Import shortcuts",
                "",
                "JSON (*.json)",
            )[0]
            if not path:
                return
            try:
                if export:
                    atomic(path, self.bindings)
                else:
                    if Path(path).stat().st_size > 32768:
                        raise ValueError("Shortcut files must be under 32 KiB.")
                    save(json.loads(Path(path).read_text()))
            except (OSError, ValueError) as exc:
                QMessageBox.warning(dialog, "Shortcut file", str(exc))

        items.itemActivated.connect(lambda _: reassign())
        layout.addWidget(
            row(
                button("Reassign…", reassign),
                button("Reset selected", reset),
                button("Reset all", lambda: save({})),
            )
        )
        layout.addWidget(
            row(
                button("Import…", lambda: transfer(False)),
                button("Export…", lambda: transfer(True)),
            )
        )
        dialog.exec_()

    def fitTimeline(self):
        self.tl.zoom = min(
            400,
            max(0.25, (self.scroll.viewport().width() - 150) / max(1, self.total())),
        )
        self.tl.resizeGrid()
        self.scroll.horizontalScrollBar().setValue(0)

    def layouts(self):
        custom = self.preference("layouts", {})
        result = dict(LAYOUTS)
        if isinstance(custom, dict):
            for name, values in custom.items():
                if (
                    name not in result
                    and isinstance(values, list)
                    and len(values) == 5
                    and all(type(v) is bool for v in values[:2])
                    and all(type(v) is int for v in values[2:])
                    and 56 <= values[2] <= 180
                    and all(0 <= v <= 4096 for v in values[3:])
                ):
                    result[name] = values
        return result

    def applyLayout(self, name):
        layouts = self.layouts()
        if name not in layouts:
            name = "Studio"
        library, inspector, height, top, side = layouts[name]
        self.libraryToggle.setChecked(library)
        self.toggleLibrary()
        self.inspectorToggle.setChecked(inspector)
        width = max(600, self.width() - 66)
        library_width = max(180, min(320, top if top >= 180 else 220))
        inspector_width = max(180, min(420, side if side < 330 else 270))
        self.browserSplitter.setSizes([library_width, width - library_width])
        self.body.setSizes([width - library_width - inspector_width, inspector_width])
        self.tl.h = height
        self.tl.resizeGrid()
        self.prefs.setValue("layout", name)
        self.applyAppearance()

    def layoutChooser(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Workspace layout")
        form = QFormLayout(dialog)
        choices = QComboBox()
        choices.addItems(self.layouts())
        choices.setCurrentText(self.prefs.value("layout", "Studio"))
        form.addRow("Layout", choices)
        library = QCheckBox("Show library")
        library.setChecked(self.libraryToggle.isChecked())
        inspector = QCheckBox("Show inspector")
        inspector.setChecked(not self.panel.isHidden())
        form.addRow(row(library, inspector))
        library.toggled.connect(
            lambda on: (self.libraryToggle.setChecked(on), self.toggleLibrary())
        )
        inspector.toggled.connect(self.inspectorToggle.setChecked)

        def apply():
            self.applyLayout(choices.currentText())
            library.setChecked(self.libraryToggle.isChecked())
            inspector.setChecked(not self.panel.isHidden())

        def manage(operation):
            current = choices.currentText()
            custom = {k: v for k, v in self.layouts().items() if k not in LAYOUTS}
            if operation in ("Rename", "Delete") and current not in custom:
                return
            if operation == "Delete":
                custom.pop(current)
                name = "Studio"
            else:
                name, ok = QInputDialog.getText(dialog, "Custom layout", "Name")
                name = name.strip()
                if not ok:
                    return
                if not name or name in self.layouts():
                    QMessageBox.warning(
                        dialog, "Workspace layout", "Enter a new, unique layout name."
                    )
                    return
                if operation == "Rename":
                    custom[name] = custom.pop(current)
                else:
                    custom[name] = [
                        self.libraryToggle.isChecked(),
                        not self.panel.isHidden(),
                        self.tl.h,
                        self.browserSplitter.sizes()[0],
                        self.body.sizes()[-1],
                    ]
            self.prefs.setValue("layouts", json.dumps(custom))
            choices.clear()
            choices.addItems(self.layouts())
            choices.setCurrentText(name)
            apply()

        form.addRow(
            row(
                button("Apply", apply),
                button(
                    "Reset to Studio",
                    lambda: (choices.setCurrentText("Studio"), apply()),
                ),
            )
        )
        form.addRow(
            row(
                *[
                    button(name, lambda n=name: manage(n))
                    for name in ("Save", "Rename", "Delete")
                ]
            )
        )
        dialog.exec_()

    def applyAppearance(self):
        size = self.prefs.value("font", 9, type=int)
        accent = project_color(self.prefs.value("accent", ""), "#3D6BFF").name()
        icon = self.defaultIcon
        if filename := self.prefs.value("themeFile", ""):
            from ui_settings import read_theme
            try:
                accent, custom_icon = read_theme(filename)
                if not custom_icon.isNull():
                    icon = custom_icon
            except (OSError, ValueError):
                pass
        self.setWindowIcon(icon)
        self.brandIcon.setPixmap(icon.pixmap(22, 22))
        stylesheet(
            QApplication.instance(),
            max(8, min(14, size)),
            accent,
            self.prefs.value("contrast", False, type=bool),
            self.prefs.value("layout", "Studio") == "Touchscreen",
        )

    def appearanceSettings(self):
        self.settingsHub()
        self.settingsPage.tabs.setCurrentIndex(0)
        self.settingsPage.scrollToTop()

    def automaticUpdates(self):
        enabled = self.menuActions["Check for updates automatically"].isChecked()
        self.prefs.setValue("autoUpdates", enabled)
        if enabled:
            self.updateTimer.start()
            self.checkUpdate(manual=True)
        else:
            self.updateTimer.stop()

    def checkUpdate(self, manual=False):
        if self.checkingUpdate:
            return
        from updates import check_update

        self.checkingUpdate = True
        if manual:
            self.msg.setText("Checking GitHub for Fusion Studio updates…")

        def worker():
            result = check_update()
            self.updateResult.emit(result, manual)

        threading.Thread(target=worker, daemon=True).start()

    def showUpdateResult(self, result, manual):
        self.checkingUpdate = False
        if result == "available":
            if manual or "Update instructions" not in self.menuActions:
                self.msg.setText("A new Fusion Studio build is available. See Help → Update instructions.")
            if "Update instructions" not in self.menuActions:
                help_menu = self.menuActions["About Fusion Studio"].parent()
                action = help_menu.addAction("Update instructions")
                action.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(
                    "https://github.com/Eandab0t/FusionStudio#install-or-update"
                )))
                self.menuActions["Update instructions"] = action
        elif manual:
            self.msg.setText(result)

    def showDiagnostics(self):
        if self.diagnostics_dialog is None:
            from diagnostics_ui import Diagnostics
            self.diagnostics_dialog = Diagnostics(self)
        self.diagnostics_dialog.show()
        self.diagnostics_dialog.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        if QApplication.platformName() != "offscreen" and not getattr(self, "screenWatch", False):
            self.screenWatch = True
            self.fitScreen()
            self.windowHandle().screenChanged.connect(self.fitScreen)

    def resetLayout(self):
        self.prefs.remove("v2Panels")
        self.applyLayout("Studio")
        self.fitScreen()

    def fitScreen(self):
        screen = self.screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.resize(min(self.width(), area.width()), min(self.height(), area.height()))
        frame = self.frameGeometry()
        if not area.contains(frame):
            self.move(max(area.left(), min(frame.left(), area.right() - frame.width() + 1)),
                      max(area.top(), min(frame.top(), area.bottom() - frame.height() + 1)))

    def settingsHub(self):
        if self.settingsPage is None:
            from ui_settings import SettingsPages
            self.settingsPage = SettingsPages(self)
            self.pages.addWidget(self.settingsPage)
        self.switchPage(self.settingsPage)

    def setMediaWorkerLimit(self, limit):
        limit = max(1, min(4, int(limit)))
        self.prefs.setValue("mediaWorkerLimit", limit)
        self.previousWorkers = limit
        if self._manager is not None:
            if self.eco:
                self._manager.pool.setMaxThreadCount(1)
            else:
                self._manager.slots.setValue(limit)
                self._manager.pool.setMaxThreadCount(limit)

    def setCacheLimit(self, size):
        import engine
        if size == self.prefs.value("analysisCacheMiB", 2048, type=int):
            return
        self.prefs.setValue("analysisCacheMiB", size)
        engine.ANALYSIS_LIMIT = size * 1024**2
        threading.Thread(target=engine.prune_cache, daemon=True).start()

    def applyPerformance(self, profile, update_quality=True):
        intervals = {"Battery Saver": 30, "Balanced": 20, "High Quality": 16}
        if profile not in intervals:
            profile = "Balanced"
        eco = profile == "Battery Saver"
        self.prefs.setValue("performanceProfile", profile)
        if update_quality or not self.prefs.contains("previewQuality"):
            self.setPreviewQuality({
                "Battery Saver": "Low", "Balanced": "Balanced", "High Quality": "High"
            }[profile])
        with QSignalBlocker(self.ecoToggle):
            self.ecoToggle.setChecked(eco)
        self.setEco(eco)
        self.timer.setInterval(intervals[profile])
        if self.settingsPage is not None:
            with QSignalBlocker(self.settingsPage.profiles):
                self.settingsPage.profiles.setCurrentText(profile)
            with QSignalBlocker(self.settingsPage.eco):
                self.settingsPage.eco.setChecked(eco)

    def setPreviewQuality(self, quality):
        if quality not in ("Low", "Balanced", "High"):
            quality = "Balanced"
        self.prefs.setValue("previewQuality", quality)
        if self.settingsPage is not None:
            with QSignalBlocker(self.settingsPage.previewQualities):
                self.settingsPage.previewQualities.setCurrentText(quality)
            if hasattr(self.settingsPage, "qualityNote"):
                descriptions = {
                    "Low": "Low previews process at 22.05 kHz and upsample for playback.",
                    "Balanced": "Balanced keeps the existing 44.1 kHz preview path.",
                    "High": "High uses quality-focused Rubber Band settings when stretching.",
                }
                self.settingsPage.qualityNote.setText(
                    descriptions[quality] + " Applies to the next preview graph; exports are unchanged."
                )

    def previewQuality(self):
        quality = self.prefs.value("previewQuality", "Balanced")
        return quality if quality in ("Low", "Balanced", "High") else "Balanced"

    def setScrubAudio(self, enabled):
        enabled = bool(enabled)
        self.prefs.setValue("scrubAudio", enabled)
        if not enabled:
            self.scrubTimer.stop()
            if self._scrubPreviewPlaying and self.player:
                target = self.tl.cursorDrag["target"] if self.tl.cursorDrag else self.posn
                self.stop(False)
                self._scrubPreviewPlaying = False
                self.posn = target
                self.updateClock()
                self.tl.update()

    def scrubAudioEnabled(self):
        return self.prefs.value("scrubAudio", False, type=bool)

    def scheduleScrubPreview(self, position):
        self._scrubTarget = position
        if not self.scrubTimer.isActive():
            self.scrubTimer.start()

    def scrubPreviewTick(self):
        drag = self.tl.cursorDrag
        if drag is None or not drag["moved"] or not self.scrubAudioEnabled():
            return
        if self.player is not None:
            # Never kill/relaunch an in-flight tick. Wait for it to finish first.
            if self._scrubPreviewPlaying:
                self.scrubTimer.start(50)
            return
        target = drag["target"]
        stop_at = min(self.total(), target + 0.24)
        if stop_at - target < 0.01:
            return
        self.posn = target
        try:
            self.launch(self.audible(), until=stop_at, live=True)
        except ValueError:
            return
        self._scrubPreviewPlaying = True

    def finishCursorDrag(self, drag):
        self.scrubTimer.stop()
        if self._scrubPreviewPlaying and self.player:
            self.stop(False)
        self._scrubPreviewPlaying = False
        self.posn = drag["target"]
        self.updateClock()
        self.tl.update()
        if not drag["moved"]:
            self.seek(self.posn)
        elif drag["was_playing"]:
            self.play()

    def about(self):
        QMessageBox.about(
            self,
            "About Fusion Studio",
            "Fusion Studio by Eandab0t • alpha\n\n"
            "An offline DJ mix and mashup editor for Linux.\n"
            "GPL-3.0-only. See third-party notices for dependencies.\n"
            "Independent of Blackmagic Design and DJ.Studio.",
        )

    def chooseClip(self):
        clips = sorted(self.d["clips"], key=lambda clip: (clip["start"], clip["lane"]))
        if not clips:
            raise ValueError("Import audio to add a timeline clip.")
        labels = [
            f"{i+1}. {clock(c['start'])} · {self.d['lanes'][c['lane']]['name']} · "
            + str(self.media.get(c["path"], {}).get("title", Path(c["path"]).name))
            for i, c in enumerate(clips)
        ]
        dialog, layout, items = self.commandList("Select timeline clip", labels)
        dialog.findChild(QLineEdit).setPlaceholderText("Search timeline clips")
        items.setAccessibleName("Timeline clips")

        def choose():
            item = items.currentItem()
            if item and not item.isHidden():
                c = clips[items.currentRow()]
                self.sel = {c["id"]}
                self.refresh()
                self.scroll.ensureVisible(
                    self.tl.x(c["start"]), self.tl.rect(c).center().y(), 160, 24
                )
                dialog.accept()

        items.itemActivated.connect(lambda _: choose())
        layout.addWidget(button("Select clip", choose))
        dialog.exec_()

    def clipColor(self):
        clips = self.selected()
        if not clips:
            raise ValueError("Select clips to recolor.")
        selected = QColorDialog.getColor(
            project_color(clips[0].get("color"), colors[0]), self, "Clip color"
        )
        if selected.isValid():
            self.edit(lambda: [c.update(color=selected.name()) for c in clips])

    def resetClipColors(self):
        self.edit(lambda: [c.pop("color", None) for c in self.selected()])

    def toggleGain(self):
        self.showGain = not self.showGain
        self.prefs.setValue("showGain", self.showGain)
        self.tl.update()
        self.msg.setText(
            "Gain points visible" if self.showGain else "Gain points hidden"
        )

    def editGain(self, clip, index):
        point = clip["gain_points"][index]
        values = self.dialog(
            "Gain point",
            [
                ("Position (%)", (0, 100, point[0] * 100, None, 3)),
                ("Amplitude (%)", (0, 100, point[1] * 100, None, 2)),
            ],
        )
        if values:
            points = [list(p) for p in clip["gain_points"]]
            points[index] = [value / 100 for value in values]
            points.sort()
            envelope(dict(gain_points=points))
            self.activeGain = (
                clip["id"],
                points.index([value / 100 for value in values]),
            )
            self.edit(lambda: clip.update(gain_points=points))

    def gainPoints(self):
        clip = self.one()
        dialog = QDialog(self)
        dialog.setWindowTitle("Gain points • position and amplitude in percent")
        layout = QVBoxLayout(dialog)
        mode = QComboBox()
        mode.addItems(["Linear", "Hold"])
        mode.setCurrentText(clip.get("gain_mode", "Linear"))
        layout.addWidget(row("Interpolation", mode))
        table = QTableWidget(0, 2)
        table.setAccessibleName("Gain points")
        table.setHorizontalHeaderLabels(["Position (%)", "Amplitude (%)"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        layout.addWidget(table)

        def insert(position, gain):
            row_index = table.rowCount()
            table.insertRow(row_index)
            for col, value in enumerate((position, gain)):
                table.setItem(row_index, col, QTableWidgetItem(str(value)))

        for x, y in envelope(clip):
            insert(x * 100, y * 100)

        def selected():
            return sorted({index.row() for index in table.selectedIndexes()})

        def remove():
            for row_index in reversed(selected()):
                table.removeRow(row_index)

        def copy_points():
            QApplication.clipboard().setText(
                "\n".join(
                    "\t".join(table.item(r, c).text() for c in range(2))
                    for r in selected()
                )
            )

        def paste_points():
            rows = [
                line.split("\t")
                for line in QApplication.clipboard().text().splitlines()
            ]
            try:
                points = [
                    (number(float(x), 0, 100), number(float(y), 0, 100))
                    for x, y in rows
                ]
                if table.rowCount() + len(points) > 32:
                    raise ValueError("Up to 32 points are supported.")
            except ValueError:
                QMessageBox.warning(
                    dialog,
                    "Gain points",
                    "Paste tab-separated position and amplitude percentages, up to 32 points total.",
                )
                return
            for x, y in points:
                insert(x, y)

        def apply():
            try:
                points = sorted(
                    [float(table.item(r, c).text()) / 100 for c in range(2)]
                    for r in range(table.rowCount())
                )
                envelope(dict(gain_points=points))
            except ValueError as exc:
                QMessageBox.warning(dialog, "Gain points", str(exc))
                return
            self.edit(
                lambda: clip.update(gain_points=points, gain_mode=mode.currentText())
            )
            dialog.accept()

        layout.addWidget(
            row(
                button(
                    "Add point",
                    lambda: insert(50, 100) if table.rowCount() < 32 else None,
                ),
                button("Delete selected", remove),
                button("Copy", copy_points),
                button("Paste", paste_points),
            )
        )
        layout.addWidget(row(button("Apply", apply), button("Cancel", dialog.reject)))
        dialog.resize(480, 390)
        dialog.exec_()

    def toggleLibrary(self):
        self.libraryPane.setVisible(self.libraryWorkspace or self.libraryToggle.isChecked())

    def setEco(self, on):
        if on == self.eco:
            return
        self.eco = on
        jobs.BACKGROUND.set_limit(1 if on else 2)
        if self._manager is not None:
            if on:
                self.previousWorkers = self.prefs.value("mediaWorkerLimit", 2, type=int)
            self._manager.slots.setValue(1 if on else self.previousWorkers)
            self._manager.slots.setEnabled(not on)
            self._manager.pool.setMaxThreadCount(1 if on else self.previousWorkers)
        self.tl.update()

    def zoom(self, f):
        self.tl.zoom = min(400, max(0.25, self.tl.zoom * f))
        self.tl.resizeGrid()
        self.scroll.ensureVisible(
            self.tl.x(self.posn), self.scroll.verticalScrollBar().value() + 60, 170, 0
        )

    def heightToggle(self):
        self.tl.h = 140 if self.tl.h == 96 else 64 if self.tl.h == 140 else 96
        self.tl.resizeGrid()

    def selected(self):
        return [c for c in self.d["clips"] if c["id"] in self.sel]

    def one(self):
        if len(self.selected()) != 1:
            raise ValueError("Select one clip first.")
        return self.selected()[0]

    def origin(self):
        return next(
            (anchor(c) for c in self.d["clips"] if c["id"] == self.d["back"]), 0
        )

    def total(self):
        return max([end(c) for c in self.d["clips"]] + [0])

    def record(self, old):
        self.undo = (self.undo + [old])[-80:]
        self.redo = []
        self.changed()

    def changed(self):
        self.dirty = True
        atomic(self.recovery, self.d)
        self.refresh()
        if self.player and self.live:
            self.reloadTimer.start(180 if self.eco else 90)

    def refreshAudio(self):
        if self.player and self.live:
            try:
                self.player.replace(self.audible(), self.d["master"])
            except Exception as exc:
                self.stop()
                self.msg.setText(str(exc))

    def edit(self, fn):
        old = copy.deepcopy(self.d)
        try:
            fn()
        except Exception:
            self.d = old
            self.refresh()
            raise
        if old != self.d:
            self.record(old)

    def back(self, redo=False):
        src, dst = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if src:
            dst.append(self.d)
            self.d = src.pop()
            self.changed()

    def filter(self):
        for i in range(self.lib.topLevelItemCount()):
            it = self.lib.topLevelItem(i)
            it.setHidden(
                self.find.text().lower() not in (it.text(0) + " " + it.text(1)).lower()
            )

    def refresh(self):
        self.sel.intersection_update(c["id"] for c in self.d["clips"])
        for box, val in [(self.bpm, self.d["bpm"]), (self.master, self.d["master"])]:
            box.blockSignals(True)
            box.setValue(val)
            box.blockSignals(False)
        self.updateClock()
        self.tl.resizeGrid()
        if len(self.media) > len(self.d["files"]):
            keep = set(self.d["files"])
            for state in self.undo + self.redo:
                keep.update(state["files"])
            self.media = {k: m for k, m in self.media.items() if k in keep}
        libraryKey = tuple((path, id(self.media.get(path))) for path in self.d["files"])
        if getattr(self, "libraryKey", None) != libraryKey:
            self.libraryKey = libraryKey
            self.lib.setSortingEnabled(False)
            self.lib.clear()
            for path in self.d["files"]:
                m = self.media.get(path)
                fields = (
                    [
                        Path(path).name,
                        m["artist"],
                        clock(m["duration"]),
                        str(m["bpm"] or "Tap BPM"),
                        str(m["confidence"]),
                        (
                            m["key"] + "   " + camelot(m["key"])
                            if m["key"] in NOTES
                            else "Unknown"
                        ),
                        Path(path).suffix,
                        "Stem" if str(CACHE / "stems") in path else "Ready",
                    ]
                    if m
                    else [Path(path).name] + [""] * 6 + ["Unavailable"]
                )
                it = QTreeWidgetItem(fields)
                if m and m.get("title") and m["title"] != Path(path).name:
                    it.setToolTip(0, f"Embedded title: {m['title']}")
                it.setData(0, Qt.UserRole, path)
                self.lib.addTopLevelItem(it)
            self.filter()
            self.lib.setSortingEnabled(True)
        old = self.panel.takeWidget()
        if old:
            old.deleteLater()
        p = QWidget()
        p.setObjectName("clip-inspector")
        p.setMinimumWidth(0)
        p.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.panel.setWidget(p)
        l = QVBoxLayout(p)
        l.setSpacing(5)
        add = l.addWidget
        title = QLabel("Clip Inspector")
        title.setObjectName("rackHeading")
        add(title)
        cs = self.selected()
        if not cs:
            add(QLabel("FIRST MIX"))
            add(
                QLabel(
                    "1    Import songs\n2    Select a backing clip\n3    Set backing → Sync other clips\n4    Split and add quick effects\n5    Play → Save → Export"
                )
            )
            add(button("Open beginner guide", lambda: guide(self)))
            l.addStretch()
            return
        add(
            row(
                button("Duplicate", self.duplicate),
                button("Color…", self.clipColor),
                button("Delete", self.remove),
            )
        )
        if len(cs) > 1:
            add(QLabel(f"{len(cs)} clips selected • drag together"))
            if len(cs) == 2:
                add(button("Edit beat-matched transition", self.transitionEditor))
                add(button("Audition overlap", self.audition))
                add(button("Clear crossfade", self.clearFade))
            l.addStretch()
            return
        c = cs[0]
        clip_name = QLabel(self.media.get(c["path"], {}).get("title", Path(c["path"]).stem))
        clip_name.setTextFormat(Qt.PlainText)
        clip_name.setWordWrap(True)
        add(clip_name)
        sample = QCheckBox("Sample Mode")
        sample.setToolTip("Repeat by dragging the right edge")
        sample.setChecked(bool(c.get("sample")))
        sample.clicked.connect(lambda _: self.sampleMode())
        add(sample)
        if c.get("sample"):
            max_duration = min(86400 / c["speed"], 86400 - c["start"])
            add(
                row(
                    "Length (seconds)",
                    spin(
                        0.02,
                        max(0.02, max_duration),
                        duration(c),
                        lambda value: self.edit(
                            lambda: c.update(length=value * c["speed"])
                        ),
                        3,
                    ),
                )
            )
        automation = QToolButton()
        automation.setText("Gain keyframes ▾")
        automation.setPopupMode(QToolButton.InstantPopup)
        preset = QMenu(automation)
        preset.addAction("Edit points…", self.gainPoints)
        preset.addAction("Add at playhead", self.gainAtCursor)
        preset.addAction("Fade in • 1 second", lambda: self.gainPreset(True))
        preset.addAction("Fade out • 1 second", lambda: self.gainPreset(False))
        preset.addAction(
            "Clear gain keyframes",
            lambda: self.edit(lambda: c.pop("gain_points", None)),
        )
        automation.setMenu(preset)
        add(automation)
        edge = QCheckBox("De-click clip edges (5 ms)")
        edge.setChecked(bool(c.get("declick")))
        edge.clicked.connect(lambda checked: self.edit(lambda: c.update(declick=.005 if checked else 0)))
        add(edge)
        add(button("Filter automation…", self.tonePoints))

        def put(**kw):
            self.edit(lambda: c.update(kw))

        def field(key, a, b, dec=2):
            def apply(x):
                if key == "speed" or key == "bpm":
                    put(**{key: x, "sync": False})
                else:
                    put(**{key: x})

            return spin(a, b, c.get(key, 1), apply, dec)

        add(
            QLabel(
                f"CLIP    {clock(duration(c))}    •    {c['bpm']*c['speed']:.2f} BPM"
            )
        )
        add(row("Start (s)", field("start", 0, 86400, 3)))
        add(row("Gain (dB)", field("gain", -60, 18, 1)))
        add(row("Source BPM", field("bpm", 0, 600), button("Tap", self.tap)))
        add(
            row(
                button("½", lambda: put(bpm=c["bpm"] / 2, sync=False)),
                button("×2", lambda: put(bpm=min(600, c["bpm"] * 2), sync=False)),
                button(
                    "Beat",
                    lambda: self.edit(lambda: align(c, self.d["bpm"], self.origin())),
                ),
                button(
                    "Bar",
                    lambda: self.edit(
                        lambda: align(c, self.d["bpm"], self.origin(), 4)
                    ),
                ),
            )
        )
        add(
            row(
                "Beat 1 s",
                field("offset", 0, 86400, 3),
                button("Cursor", self.downbeat, "Use playhead as downbeat"),
            )
        )
        add(
            row(
                "Speed ×",
                field("speed", 0.05, 20, 4),
                button(
                    "Unsync" if c["sync"] else "Sync",
                    lambda: put(sync=False) if c["sync"] else self.syncSelected(),
                ),
            )
        )
        lock = QCheckBox("Keep pitch")
        lock.setChecked(c["lock"])
        lock.clicked.connect(lambda x: put(lock=x))
        add(lock)
        add(row("Pitch (st)", field("pitch", -24, 24)))
        key = QComboBox()
        key.addItems(["?"] + NOTES)
        key.setCurrentText(c["key"])
        key.currentTextChanged.connect(lambda x: put(key=x))
        shift = c["pitch"] + (0 if c["lock"] else 12 * math.log2(c["speed"]))
        current = (
            "?"
            if c["key"] == "?"
            else KEYS[(NOTES.index(c["key"]) + round(shift)) % 12]
            + ("m" if c["key"].endswith("m") else "")
        )
        add(
            row(
                "Key",
                key,
                (
                    "→ " + current + " " + camelot(current)
                    if current in NOTES
                    else "Unknown"
                ),
            )
        )
        add(button("Match key", self.match))
        add(
            row(
                button("Reset rate", lambda: put(speed=1, pitch=0, sync=False)),
                button("Copy FX", lambda: setattr(self, "fxcopy", list(c["fx"]))),
                (
                    button("Paste FX", lambda: put(fx=list(self.fxcopy)))
                    if hasattr(self, "fxcopy")
                    else button("Repeat", self.duplicate)
                ),
            )
        )
        add(row("Quick effects", button("Clear", lambda: put(fx=[]))))
        add(row(
            button("Echo-out", self.quickTransitionOut,
                    "Echo + fade + filter sweep over the clip's last couple of seconds"),
            button("Level match", self.matchLoudness,
                    "Measure this track and set its gain toward -14 LUFS"),
        ))
        add(row("Fade (s)", field("fade", 0.01, 30)))

        def toggle(k):
            put(fx=[f for f in c["fx"] if f != k] if k in c["fx"] else c["fx"] + [k])

        g = QGridLayout()
        l.addLayout(g)
        for i, k in enumerate(FX):
            b = button(k, lambda k=k: toggle(k), FX[k])
            b.setCheckable(True)
            b.setChecked(k in c["fx"])
            g.addWidget(b, i // 3, i % 3)
        add(
            button(
                "Mark vocals only" if not c.get("vocal") else "Vocals only ✓",
                lambda: put(vocal=not c.get("vocal")),
            )
        )
        l.addStretch()

    def sampleMode(self):
        c = self.one()

        def change():
            if c.get("sample"):
                c["length"] = min(c["length"], c.pop("sample"))
                c.pop("sample_phase", None)
            else:
                c["sample"] = min(30, 30 * c["speed"], c["length"])

        self.edit(change)

    def tonePoints(self):
        selected = self.one()
        old = selected.get("tone_points", [])
        text = ", ".join(f"{x*100:g}:{y*100:g}" for x, y in old)
        value, ok = QInputDialog.getText(self, "Low-pass automation",
            "Enter clip % : low-pass mix %, separated by commas. Blank clears.", text=text)
        if ok:
            points = [tuple(float(v)/100 for v in pair.split(":")) for pair in value.split(",") if pair.strip()]
            envelope({"tone_points": points}, "tone_points")
            self.edit(lambda: selected.update(tone_points=points))

    def gainAtCursor(self):
        c = self.one()
        fraction = (self.posn - c["start"]) / duration(c)
        if not 0 <= fraction <= 1:
            raise ValueError("Place the playhead inside the selected clip.")
        points = envelope(c)
        gain = envelope_level(points, fraction, c.get("gain_mode") == "Hold")
        self.addGain(c, fraction, gain)

    def addGain(self, c, fraction, gain):
        points = dict(envelope(c))
        fraction = round(fraction, 5)
        if len(points) >= 32 and fraction not in points:
            raise ValueError("Use at most 32 gain keyframes.")
        points[fraction] = gain
        self.edit(lambda: c.update(gain_points=sorted(points.items())))

    def gainPreset(self, fade_in):
        c = self.one()
        fraction = min(1, 1 / duration(c))
        points = {0: 0 if fade_in else 1, 1: 1 if fade_in else 0}
        if fraction < 1:
            points[fraction if fade_in else 1 - fraction] = 1
        self.edit(
            lambda: c.update(gain_points=sorted(points.items()), gain_mode="Linear")
        )

    def quickTransitionOut(self):
        """One click: echo tail + fade-out + low-pass sweep, composed from
        the existing Echo fx, gain envelope and filter-automation
        primitives (no new ffmpeg filter). Logic lives in engine.py.

        A generic echo-out envelope can't be safely merged with whatever
        curve a user may have already drawn on this clip, so rather than
        silently overwrite real automation, this confirms first; the clip
        is left completely untouched if the user declines."""
        c = self.one()
        if has_clip_automation(c.get("gain_points")) or has_clip_automation(c.get("tone_points")):
            if QMessageBox.question(
                self, "Replace existing automation?",
                "This clip already has a gain or filter automation curve drawn on it. "
                "Quick Transition will replace it with the echo-out envelope and cannot "
                "combine the two. Replace it?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            ) != QMessageBox.Yes:
                return
        fx, gain_points, tone_points = quick_transition_out(duration(c), c["fx"])
        self.edit(lambda: c.update(
            fx=fx, gain_points=gain_points, gain_mode="Linear", tone_points=tone_points,
        ))

    def matchLoudness(self):
        """Measure this clip's source track and adjust its existing gain
        toward -14 LUFS integrated, reusing the Mix Health ebur128
        measurement graph instead of a new analysis pass. Adds the
        correction to the clip's current gain (never discards it) and
        respects a -1 dBTP true-peak safety ceiling, reporting honestly
        if that ceiling -- not the LUFS target -- decided the result."""
        c = self.one()
        m = self.media.get(c["path"])
        if not m:
            raise ValueError("Analyze this track in the Library first.")
        args = measure_loudness_args(m)
        target = -14.0
        current_gain = c.get("gain", 0)

        def complete(levels):
            loudness, peak = levels
            result = level_match_gain(current_gain, loudness, peak, target)
            self.edit(lambda: c.update(gain=result["gain"]))
            if result["peak_limited"]:
                self.msg.setText(
                    f"Measured {loudness:.1f} LUFS, {peak:.1f} dBTP true peak • "
                    f"gain set to {result['gain']:+.1f} dB, limited by true-peak "
                    f"safety (-1 dBTP) • predicted {result['predicted_lufs']:.1f} LUFS, "
                    f"not the {target:.0f} LUFS target"
                )
            else:
                self.msg.setText(
                    f"Measured {loudness:.1f} LUFS, {peak:.1f} dBTP true peak • "
                    f"gain set to {result['gain']:+.1f} dB • predicted "
                    f"{result['predicted_lufs']:.1f} LUFS, {result['headroom']:.1f} dB "
                    f"true-peak headroom"
                )

        self.job(
            lambda: jobs.mix_health(args, m["duration"], self.cancel, self._reportJobProgress),
            complete,
            True,
            label="loudness match",
        )

    def downbeat(self):
        c = self.one()
        if not c["start"] <= self.posn < end(c) or "Reverse" in c["fx"]:
            raise ValueError("Seek inside a forward clip first.")
        self.edit(
            lambda: c.update(offset=c["src"] + (self.posn - c["start"]) * c["speed"])
        )

    def pair(self):
        cs = self.selected()
        if len(cs) != 2:
            raise ValueError("Ctrl-click two clips to edit their transition.")
        a, b = sorted(cs, key=lambda c: (c["start"], c["lane"]))
        if b["id"] == self.d["back"]:
            a, b = b, a
        return a, b

    def clearFade(self):
        a, b = self.pair()
        self.edit(lambda: (a.pop("mix_out", None), b.pop("mix_in", None)))

    def transitionEditor(self):
        a, b = self.pair()

        def title(c):
            return self.media.get(c["path"], {}).get("title", Path(c["path"]).stem)[:42]

        if not a["bpm"] or not b["bpm"]:
            raise ValueError("Set both source tempos first.")
        speed = a["bpm"] * a["speed"] / b["bpm"]
        dialog = QDialog(self)
        dialog.setWindowTitle("Transition • equal power")
        form = QFormLayout(dialog)
        for label, c in (("Hold", a), ("Move + sync", b)):
            text = QLabel(title(c))
            text.setTextFormat(Qt.PlainText)
            form.addRow(label, text)
        beats = QSpinBox()
        beats.setRange(1, 128)
        beats.setValue(8)
        form.addRow("Beats", row(beats, *[
            button(str(length), lambda n=length: beats.setValue(n), f"Set overlap to {length} beats")
            for length in (4, 8, 16, 32)
        ]))
        key_a, key_b = a.get("key", "?"), b.get("key", "?")
        form.addRow("Harmony", QLabel(f"{camelot(key_a)} → {camelot(key_b)} · {harmony(key_a, key_b)[1]}"))
        summary = QLabel()
        form.addRow("Nearest overlap", summary)
        form.addRow("Incoming rate", QLabel(f"{speed:.3f} ×  •  pitch locked"))
        if not 0.8 <= speed <= 1.25:
            form.addRow(QLabel("Large stretch. Check half or double BPM."))
        buttons = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        listen = buttons.addButton("Apply + audition", QDialogButtonBox.ActionRole)

        def update():
            try:
                overlap = transition(a.copy(), b.copy(), beats.value())
                summary.setText(f"{overlap:.3f} seconds")
                valid = True
            except ValueError as exc:
                summary.setText(str(exc))
                valid = False
            buttons.button(QDialogButtonBox.Apply).setEnabled(valid)
            listen.setEnabled(valid)

        beats.valueChanged.connect(update)
        update()
        buttons.button(QDialogButtonBox.Apply).clicked.connect(dialog.accept)
        listen.clicked.connect(lambda: dialog.done(2))
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        result = dialog.exec_()
        if result:
            self.edit(lambda: transition(a, b, beats.value()))
            if result == 2:
                self.audition()

    def audition(self):
        a, b = self.pair()
        if not a["start"] <= b["start"] < end(a):
            raise ValueError("Set an overlap first.")
        self.stop()
        self.loop.setChecked(False)
        self.posn = max(a["start"], b["start"] - 2)
        self.launch(self.audible(), min(end(b), end(a) + 2))

    def tap(self):
        now = time.monotonic()
        if self.taps and now - self.taps[-1] > 2:
            self.taps = []
        self.taps = (self.taps + [now])[-9:]
        if len(self.taps) > 1:
            self.edit(
                lambda: self.one().update(
                    bpm=min(
                        600, round(60 * (len(self.taps) - 1) / (now - self.taps[0]), 2)
                    ),
                    sync=False,
                )
            )
        self.msg.setText(f"{len(self.taps)} taps • keep tapping")

    def match(self):
        c = self.one()
        b = next((x for x in self.d["clips"] if x["id"] == self.d["back"]), None)
        if not b or "?" in (b["key"], c["key"]):
            raise ValueError("Set backing and check both keys first.")
        shift = (
            NOTES.index(b["key"]) - NOTES.index(c["key"]) + b["pitch"] + 6
        ) % 12 - 6
        if self.ask(
            f"Set pitch to {shift:+.2f} semitones to match the tonic? Major/minor may differ."
        ):
            self.edit(lambda: c.update(pitch=shift, lock=True))

    def backing(self):
        c = self.one()
        b = c["bpm"] * c["speed"]
        if not 30 <= b <= 300:
            raise ValueError("Enter a reliable source BPM first (30–300).")
        self.edit(
            lambda: (
                self.d.update(back=c["id"]),
                c.update(sync=False),
                [x.update(speed=b / x["bpm"]) for x in self.d["clips"] if x["sync"]],
                self.d.update(bpm=b),
            )
        )

    def tempo(self, x):
        def change():
            self.d["bpm"] = x
            for c in self.d["clips"]:
                if c["sync"] and c["id"] != self.d["back"]:
                    c["speed"] = x / c["bpm"]

        self.edit(change)

    def syncSelected(self, allclips=False):
        cs = [
            c
            for c in (self.d["clips"] if allclips else self.selected())
            if c["id"] != self.d["back"]
        ]
        if not cs:
            raise ValueError("Select a clip other than the backing.")
        if any(
            c["bpm"] and not 0.8 <= self.d["bpm"] / c["bpm"] <= 1.25 for c in cs
        ) and not self.ask(
            "Large stretch may sound rough. Check half/double BPM. Continue?"
        ):
            return
        self.edit(lambda: [sync(c, self.d["bpm"], self.origin()) for c in cs])
        self.msg.setText(
            "Aligned to nearest beat. Check drift by ear, especially on vocals."
        )

    def snap_time(self, t, excluded=(), mode=None):
        mode = self.snap.currentData() if mode is None else mode
        if isinstance(mode, (float, int)):
            if not mode:
                return t
            origin = self.origin()
            step = 60 / self.d["bpm"] * mode
            return origin + round((t-origin)/step)*step
        candidates = []
        if mode == "playhead":
            candidates = [self.posn]
        elif mode == "edge":
            candidates = [edge for c in self.d["clips"] if c["id"] not in excluded
                          for edge in (c["start"], end(c))]
        elif mode == "transient":
            for clip in self.d["clips"]:
                if clip["id"] in excluded or not clip["start"] <= t <= end(clip):
                    continue
                peaks = self.media.get(clip["path"], {}).get("peaks", [])
                source = clip["src"]+(t-clip["start"])*clip["speed"]
                index = round(source*25)
                for i in range(max(1, index-4), min(len(peaks), index+5)):
                    if peaks[i]-peaks[i-1] > .10:
                        candidates.append(clip["start"]+(i/25-clip["src"])/clip["speed"])
        nearest = min(candidates, key=lambda v: abs(v-t), default=t)
        return nearest if abs(nearest-t) <= .18 else t

    def cut(self, grid=0):
        def do():
            b = split(self.one(), self.snap_time(self.posn, mode=grid))
            self.d["clips"].append(b)
            self.sel = {b["id"]}

        self.edit(do)

    def remove(self):
        self.edit(
            lambda: self.d.update(
                clips=[c for c in self.d["clips"] if c["id"] not in self.sel]
            )
        )

    def copy(self):
        self.copied = copy.deepcopy(self.selected())

    def paste(self, t=None):
        cs = copy.deepcopy(getattr(self, "copied", []))
        if not cs:
            return
        if any(c["path"] not in self.d["files"] or c["path"] not in self.media for c in cs):
            self.msg.setText("Copied clips are not in this project. Import the audio again.")
            return
        delta = (self.posn if t is None else t) - min(c["start"] for c in cs)
        for c in cs:
            c.update(id=uid(), start=max(0, c["start"] + delta))
        self.sel = {c["id"] for c in cs}
        self.edit(lambda: self.d["clips"].extend(cs))

    def duplicate(self):
        self.copy()
        if self.copied:
            self.paste(max(map(end, self.copied)))

    def dialog(self, title, fields):
        d = QDialog(self)
        d.setWindowTitle(title)
        l = QFormLayout(d)
        boxes = []
        for label, val in fields:
            if isinstance(val, list):
                b = QComboBox()
                b.addItems(val)
            elif isinstance(val, bool):
                b = QCheckBox()
                b.setChecked(val)
            elif isinstance(val, tuple):
                b = spin(*val)
            else:
                b = QLineEdit(val)
            boxes.append(b)
            l.addRow(label, b)
        ok = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok.accepted.connect(d.accept)
        ok.rejected.connect(d.reject)
        l.addRow(ok)
        if d.exec_():
            return [
                (
                    b.currentText()
                    if isinstance(b, QComboBox)
                    else (
                        b.isChecked()
                        if isinstance(b, QCheckBox)
                        else b.value() if isinstance(b, QDoubleSpinBox) else b.text()
                    )
                )
                for b in boxes
            ]

    def selectedLane(self):
        self.laneEdit(self.one()["lane"])

    def laneEdit(self, i):
        lane = self.d["lanes"][i]
        r = self.dialog(
            "Lane mix",
            [
                ("Name", lane["name"]),
                ("Mute", lane["mute"]),
                ("Solo", lane["solo"]),
                ("Gain dB", (-60, 6, lane["gain"])),
                ("Color (#RRGGBB, blank for default)", lane.get("color", "")),
            ],
        )
        if r:
            color = r[-1].strip()
            if color and (
                len(color) != 7
                or not color.startswith("#")
                or not QColor(color).isValid()
            ):
                raise ValueError("Enter a color such as #48C3B2 or leave it blank.")
            self.edit(
                lambda: lane.update(
                    zip(["name", "mute", "solo", "gain", "color"], r[:-1] + [color])
                )
            )

    @property
    def busy(self):
        return bool(self._jobs)

    @property
    def cancel(self):
        # Existing processing callbacks resolve this on the worker thread,
        # where it is the event belonging to that exact job.
        return getattr(self._job_context, "cancel", self._job_cancel)

    def _cancelLatestJob(self):
        for job in reversed(list(self._jobs.values())):
            if job["cancellable"]:
                job["cancel"].set()
                self.msg.setText("Cancelling " + job["label"] + "…")
                return

    def _refreshJobControls(self):
        cancellable = [j for j in self._jobs.values() if j["cancellable"]]
        self.cancelBtn.setVisible(bool(cancellable))
        if cancellable:
            self.cancelBtn.setText("Cancel " + cancellable[-1]["label"])
            self._job_cancel = cancellable[-1]["cancel"]
        else:
            self._job_cancel = threading.Event()
        self.jobsBtn.setText("Jobs · " + str(len(self._jobs)))
        self._syncJobCenter()

    def _jobRecords(self):
        records = {}
        for key, job in self._jobs.items():
            records[key] = {"label": job["label"], "status": job.get("status", "Queued"),
                            "detail": job.get("detail", job.get("status", "Queued")),
                            "progress": job.get("progress"), "cancellable": job["cancellable"]}
        records.update({-item["key"]: item for item in self._job_history})
        return records

    def _syncJobCenter(self):
        if self._job_center is not None:
            self._job_center.sync(self._jobRecords(), self.cancelJob)

    def showJobs(self):
        if self._job_center is None:
            self._job_center = JobsDialog(self)
        self._syncJobCenter()
        self._job_center.show()
        self._job_center.raise_()
        self._job_center.activateWindow()

    def cancelJob(self, key):
        task = self._jobs.get(key)
        if task and task["cancellable"]:
            task["status"] = "Cancelling"
            task["detail"] = "Cancellation requested"
            task["cancel"].set()
            self.msg.setText("Cancelling " + task["label"] + "…")
            self._syncJobCenter()

    def _updateJobProgress(self, payload):
        key, text = payload
        task = self._jobs.get(key)
        if task is None:
            return
        import re
        match = re.search(r"(\d{1,3})%", text)
        task["status"] = "Running"
        task["detail"] = text
        task["progress"] = min(100, int(match.group(1))) if match else None
        self._syncJobCenter()

    def _reportJobProgress(self, text):
        key = getattr(self._job_context, "key", None)
        if key is not None:
            self.jobProgress.emit((key, str(text)))
        self.progress.emit(str(text))

    def job(self, fn, callback, cancellable=False, finished=None, label="task"):
        self._job_sequence += 1
        key = self._job_sequence
        cancel = threading.Event()
        self._jobs[key] = dict(cancel=cancel, callback=callback, finished=finished,
                               cancellable=cancellable, label=label, status="Queued",
                               progress=0, detail="Waiting for a processing slot")
        self._refreshJobControls()
        self.msg.setText(f"{len(self._jobs)} background task(s) • editing remains available")

        def worker():
            self._job_context.cancel = cancel
            self._job_context.key = key
            try:
                with jobs.BACKGROUND.slot(cancel):
                    self.jobProgress.emit((key, "Running"))
                    result = fn()
            except Exception as exc:
                result = exc
            finally:
                self._job_context.cancel = None
                self._job_context.key = None
            self.done.emit((key, result))

        self._job_pool.submit(worker)
        return key

    def finish(self, payload):
        key, result = payload
        task = self._jobs.pop(key, None)
        if task is None:
            return
        load = self.diagnostic_load if self.diagnostic_load and self.diagnostic_load[2] == key else None
        if load:
            self.diagnostic_load = None
        self._refreshJobControls()
        try:
            if task["cancel"].is_set():
                status, detail = "Cancelled", "Cancelled"
                if self.diagnostic is not None:
                    self.diagnostic.count("editor_jobs_cancelled")
                self.msg.setText(task["label"].capitalize() + " cancelled")
            elif isinstance(result, Exception):
                status, detail = "Failed", str(result).splitlines()[0][:140]
                if self.diagnostic is not None:
                    self.diagnostic.count("editor_jobs_failed")
                self.msg.setText(task["label"].capitalize() + " failed")
                QMessageBox.warning(self, "Processing failed", str(result))
            else:
                status, detail = "Completed", "Finished successfully"
                task["callback"](result)
                self.msg.setText("Done" if not self._jobs else
                                 f"{len(self._jobs)} background task(s) still running")
                if load and self.diagnostic is load[0]:
                    load[0].add("project_load_with_analysis_ms", (time.perf_counter()-load[1])*1000)
        finally:
            self._job_history.insert(0, {"key": key, "label": task["label"],
                                         "status": status, "detail": detail,
                                         "progress": 100 if status == "Completed" else task.get("progress"),
                                         "cancellable": False})
            self._job_history = self._job_history[:8]
            self._syncJobCenter()
            if task["finished"]:
                task["finished"](result)
            if self._jobs:
                self.msg.setText(f"{len(self._jobs)} background task(s) still running • editing available")

    @property
    def manager(self):
        if self._manager is None:
            from manager import Manager
            self._manager = Manager(self)
            if self.eco:
                self.previousWorkers = self.prefs.value("mediaWorkerLimit", 2, type=int)
                self._manager.slots.setValue(1)
                self._manager.slots.setEnabled(False)
                self._manager.pool.setMaxThreadCount(1)
        return self._manager

    def register_ui_extension(self, key, name, open_view, legacy=None):
        self.ui_extensions[key] = (name, open_view, legacy)

    def addonEnabled(self, key):
        _, _, legacy = self.ui_extensions[key]
        return self.prefs.value(f"addons/{key}/enabled",
                                self.prefs.value(legacy, False, type=bool) if legacy else False,
                                type=bool)

    def addonInstalled(self, key):
        if key == "downloads":
            from acquisition import WHEEL
            return WHEEL.is_file()
        return key in self.ui_extensions

    def setAddonEnabled(self, key, enabled):
        if key == "beatlab" and self.busy and self.beatPage is not None:
            self.msg.setText("Finish the Beat Lab job before disabling the extension.")
            return
        self.prefs.setValue(f"addons/{key}/enabled", enabled)
        self.updateExtensionNavigation()

    def restoreUserExtensions(self):
        """Restore only extensions whose exact files were explicitly approved."""
        for key, info in self.userExtensionHost.discovered.items():
            setting = f"userExtensions/{key}"
            if not self.prefs.value(setting + "/enabled", False, type=bool):
                continue
            try:
                current = self.userExtensionHost.fingerprint(info)
                approved = self.prefs.value(setting + "/approvedHash", "")
                if not approved or approved != current:
                    self.prefs.setValue(setting + "/enabled", False)
                    info.needs_review = True
                    continue
                self.userExtensionHost.enable(key)
            except Exception as exc:
                self.prefs.setValue(setting + "/enabled", False)
                info.error = f"Could not restore: {type(exc).__name__}: {exc}"[:240]

    def setUserExtensionEnabled(self, key, enabled):
        info = self.userExtensionHost.discovered.get(key)
        if not info:
            return False
        setting = f"userExtensions/{key}"
        try:
            if enabled:
                fingerprint = self.userExtensionHost.fingerprint(info)
                approved = self.prefs.value(setting + "/approvedHash", "")
                if fingerprint != approved:
                    answer = QMessageBox.warning(
                        self, "Enable local extension?",
                        f"{info.name} will run Python code with the same file, network, and process permissions as Fusion Studio. "
                        "Extensions are not sandboxed. Only enable code you trust.",
                        QMessageBox.Cancel | QMessageBox.Yes, QMessageBox.Cancel,
                    )
                    if answer != QMessageBox.Yes:
                        return False
                info.needs_review = False
                self.userExtensionHost.enable(key)
                fingerprint = self.userExtensionHost.fingerprint(info)
                self.prefs.setValue(setting + "/approvedHash", fingerprint)
                self.prefs.setValue(setting + "/enabled", True)
            else:
                self.userExtensionHost.disable(key)
                self.prefs.setValue(setting + "/enabled", False)
            if self._manager is not None:
                self._manager.refreshUserExtensions()
            return True
        except Exception as exc:
            self.prefs.setValue(setting + "/enabled", False)
            info.error = f"Could not load: {type(exc).__name__}: {exc}"[:240]
            if self._manager is not None:
                self._manager.refreshUserExtensions()
            QMessageBox.warning(self, "Extension could not be loaded", info.error)
            return False

    def switchPage(self, target):
        current = self.pages.currentWidget()
        if current is self.beatFrame and current is not target:
            self.beatPage.stop_preview()
        self.pages.setCurrentWidget(target)
        self.shortcutFocus(None, QApplication.focusWidget())
        return True

    def showStudio(self):
        if self.switchPage(self.studioPage):
            self.libraryWorkspace = False
            self.editor.show()
            self.toggleLibrary()
            self.findChild(QToolButton, "nav-studio").setChecked(True)
            return True
        return False

    def showAlignment(self):
        if not self.addonEnabled("beatalign"):
            self.showTools()
            return
        if not self.showStudio():
            return
        try:
            reference, incoming = self.pair()
        except ValueError:
            self.msg.setText("Select two clips to compare in Beat Alignment.")
            return
        from ui_alignment import Alignment
        dialog = Alignment(self, reference, incoming)
        dialog.setObjectName("beatAlignment")
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.show()

    def showLibrary(self):
        if self.switchPage(self.studioPage):
            self.libraryWorkspace = True
            self.editor.hide()
            self.toggleLibrary()
            self.find.setFocus()
            self.findChild(QToolButton, "nav-library").setChecked(True)

    def closeBeatPage(self, _=None):
        if self.beatPage is not None:
            page, frame = self.beatPage, self.beatFrame
            self.beatPage = self.beatFrame = None
            page.stop_preview()
            QApplication.instance().removeEventFilter(page)
            self.pages.removeWidget(frame)
            frame.deleteLater()
            self.showStudio()

    def showTools(self):
        self.manager.showAddons()

    def showPrefabs(self, sampler=None):
        if not self.addonEnabled("prefabs"):
            QMessageBox.information(self, "Prefabs", "Enable the local Prefabs library in Extensions.")
            if sampler is None:
                self.showTools()
            return
        from prefabs import Prefabs
        if sampler is not None:
            # The target pad belongs to this Beat Lab dialog.
            Prefabs(self, button, row, sampler).exec_()
        else:
            if self.prefabsWindow is None:
                self.prefabsWindow = Prefabs(self, button, row)
            self.prefabsWindow.show()
            self.prefabsWindow.raise_()

    def showPrefabsOnline(self):
        if not self.addonEnabled("prefabsonline"):
            QMessageBox.information(self, "Prefabs Online",
                                    "Enable Prefabs Online (Internet Archive) in Extensions first.")
            self.showTools()
            return
        from prefabs_online import PrefabsOnline
        if self.findChild(QDialog, "prefabsOnlineDialog"):
            return
        dialog = PrefabsOnline(self, button, row)
        dialog.setObjectName("prefabsOnlineDialog")
        dialog.show()
        dialog.raise_()

    def showMicRecorder(self):
        if not self.addonEnabled("mic"):
            QMessageBox.information(self, "Microphone Recorder",
                                    "Enable Microphone Recorder in Extensions first.")
            self.showTools()
            return
        from mic_recorder import MicRecorder
        if self.findChild(QDialog, "micRecorderDialog"):
            return
        dialog = MicRecorder(self, button, row)
        dialog.setObjectName("micRecorderDialog")
        dialog.show()
        dialog.raise_()

    def showBeatLab(self):
        if not self.addonEnabled("beatlab"):
            QMessageBox.information(self, "Beat Lab", "Enable Beat Lab under Extensions first.")
            self.showTools()
            return
        if self.beatPage is not None:
            self.switchPage(self.beatFrame)
            return
        from beatlab import BeatLab, new_pattern
        patterns = self.d.get("beat_patterns", {})
        selected = self.selected()
        linked = selected[0].get("beat_pattern") if len(selected) == 1 else None
        pattern = patterns.get(linked)
        if pattern is None and patterns:
            ids = list(patterns)
            labels = ["New pattern"] + [
                f"{i + 1}. {patterns[key]['name']}" for i, key in enumerate(ids)
            ]
            label, ok = QInputDialog.getItem(self, "Beat Lab", "Pattern", labels, 0, False)
            if not ok:
                return
            if label != labels[0]:
                pattern = patterns[ids[labels.index(label) - 1]]
        self.beatPage = BeatLab(self, pattern or new_pattern(self.d["bpm"]), button, row, spin)
        self.beatPage.setWindowModality(Qt.NonModal)
        self.beatPage.setWindowFlags(Qt.Widget)
        self.beatPage.finished.connect(self.closeBeatPage)
        self.beatFrame = QScrollArea()
        self.beatFrame.setWidgetResizable(True)
        self.beatFrame.setWidget(self.beatPage)
        self.pages.addWidget(self.beatFrame)
        self.switchPage(self.beatFrame)

    def restart(self):
        if self.busy or (self._manager is not None and self._manager.active()):
            raise ValueError("Finish active jobs before restarting.")
        self.stop()
        if self.dirty:
            atomic(self.recovery, self.d)
        self.relaunch = [
            "--resume",
            "dirty" if self.dirty else "saved",
            str(self.path or ""),
        ]
        QApplication.instance().quit()

    def updateExtensionNavigation(self):
        for key in self.ui_extensions:
            enabled = self.addonEnabled(key)
            available = enabled and self.addonInstalled(key)
            if control := self.findChild(QToolButton, "nav-" + key):
                control.setVisible(available)
            menu_label = {"downloads": "Download Media…", "beatlab": "Beat Lab…",
                          "prefabs": "Prefabs…"}.get(key)
            if menu_label and (action := self.menuActions.get(menu_label)):
                action.setVisible(available)
            if not enabled:
                name = {"visualizer": "audioVisualizer", "beatalign": "beatAlignment",
                        "smartsync": "smartSync"}.get(key)
                if name and (dialog := self.findChild(QDialog, name)):
                    dialog.reject()
        if not self.addonEnabled("beatlab") and self.beatPage is not None:
            self.closeBeatPage()
        if not self.addonEnabled("prefabs") and self.prefabsWindow is not None:
            self.prefabsWindow.close()

    def showVisualizer(self):
        if not self.addonEnabled("visualizer"):
            self.showTools()
            return
        if self.findChild(QDialog, "audioVisualizer"):
            return
        from ui_visualizer import Visualizer
        dialog = Visualizer(self)
        dialog.setObjectName("audioVisualizer")
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.show()

    def showSmartSync(self):
        from ui_smart_sync import show_smart_sync
        show_smart_sync(self)

    def showMedia(self):
        self.manager.tabs.setCurrentIndex(0)
        self.manager.show()
        self.manager.raise_()
        self.manager.activateWindow()

    def pick(self):
        self.add(
            QFileDialog.getOpenFileNames(
                self,
                "Import audio",
                "",
                "Audio (*.wav *.mp3 *.ogg *.flac *.m4a *.opus *.mp4 *.mkv *.webm *.WAV *.MP3 *.OGG *.FLAC)",
            )[0]
        )

    def add(self, paths, lane=None, t=0, mode="add", replace=None):
        if not paths:
            return

        def work():
            results = []
            errors = []
            for i, p in enumerate(paths):
                if self.cancel.is_set():
                    break
                self._reportJobProgress(f"Analyzing {i+1}/{len(paths)}  •  {Path(p).name}")
                try:
                    results.append(analyze(p, mode == "refresh", self.cancel))
                except Exception as e:
                    errors.append(Path(p).name + ": " + str(e)[:160])
            return results, errors

        def complete(result):
            ms, errors = result
            if replace:
                needed = max(
                    (
                        c["src"] + (c.get("sample") or c["length"])
                        for c in self.d["clips"]
                        if c["path"] == replace
                    ),
                    default=0,
                )
                if any(needed > m["duration"] + 0.01 for m in ms):
                    QMessageBox.warning(
                        self,
                        "Replacement is too short",
                        "Choose a file that covers the source audio used by the clip.",
                    )
                    return
            for m in ms:
                self.media[m["path"]] = m

            def insert():
                ids = set()
                for i, m in enumerate(ms):
                    p = m["path"]
                    if p not in self.d["files"]:
                        self.d["files"].append(p)
                    if mode == "add":
                        used = {c["lane"] for c in self.d["clips"]}
                        n = (
                            min(15, lane + i)
                            if lane is not None
                            else next((j for j in range(16) if j not in used), 15)
                        )
                        c = clip(m, n, t)
                        self.d["clips"].append(c)
                        ids.add(c["id"])
                    elif mode == "refresh":
                        for c in self.d["clips"]:
                            if c["path"] == p:
                                c.update(
                                    bpm=m["bpm"],
                                    offset=m["offset"],
                                    key=m["key"],
                                    sync=False,
                                )
                    elif replace:
                        for c in self.d["clips"]:
                            if c["path"] == replace:
                                c["path"] = p
                        if p != replace and replace in self.d["files"]:
                            self.d["files"].remove(replace)
                if ids:
                    self.sel = ids

            if mode != "load":
                self.edit(insert)
            self.refresh()
            if errors:
                QMessageBox.warning(
                    self,
                    "Missing or unsupported audio",
                    "\n".join(errors)
                    + "\nSelect unavailable rows and use Relink missing.",
                )
            elif any(m["confidence"] < 0.25 for m in ms):
                self.msg.setText(
                    "Weak pulse. Enter source BPM or tap along, then adjust First beat."
                )

        key = self.job(work, complete, True, label="audio analysis")
        return key

    def reanalyze(self):
        paths = {i.data(0, Qt.UserRole) for i in self.lib.selectedItems()} or {
            c["path"] for c in self.selected()
        }
        if paths and self.ask(
            "Replace source BPM, offset and key corrections for these files?"
        ):
            self.add(list(paths), mode="refresh")

    def relink(self):
        it = self.lib.currentItem()
        if not it or it.data(0, Qt.UserRole) in self.media:
            raise ValueError("Select an unavailable library row.")
        p = QFileDialog.getOpenFileName(self, "Find original audio")[0]
        if p:
            self.add([p], mode="replace", replace=it.data(0, Qt.UserRole))

    def stems(self):
        c = self.one()
        if c.get("vocal"):
            raise ValueError("Already marked vocals only. No separation needed.")
        dialog = getattr(self, "_stem_dialog", None)
        if dialog is None:
            dialog = self._stem_dialog = StemSeparationDialog(c["path"], self)
        else:
            dialog.set_source(c["path"])
        if not dialog.exec_() or not dialog.result_settings:
            return
        mode, quality, reuse_cache = dialog.result_settings
        t = max(0, c["start"] - c["src"] / c["speed"])

        def ready(paths):
            self.add(paths, None, t)
            # Refresh after a successful job so the next open shows the new cache state.
            dialog.refresh_cache()

        self.job(
            lambda: jobs.separate(
                c["path"], mode, quality, self.cancel, self._reportJobProgress, reuse_cache
            ),
            ready,
            True,
        )

    def autoMix(self):
        paths = [
            item.data(0, Qt.UserRole)
            for index in range(self.lib.topLevelItemCount())
            if (item := self.lib.topLevelItem(index)).isSelected()
            and not item.isHidden()
        ]
        if not 2 <= len(paths) <= 100 or any(path not in self.media for path in paths):
            raise ValueError("Select 2–100 analyzed tracks in the library.")
        available = [
            i
            for i, lane in enumerate(self.d["lanes"])
            if not lane["mute"] and not lane["solo"]
        ]
        if len(available) < 2 or any(lane["solo"] for lane in self.d["lanes"]):
            raise ValueError("Clear solos and leave at least two lanes unmuted.")
        tracks = [self.media[path] for path in paths]
        configured = self.dialog(
            "Automix • append an editable arrangement",
            [
                ("Order", ["Harmonic + tempo", "Library order"]),
                (
                    "Target BPM",
                    (
                        30,
                        300,
                        min(300, max(30, float(np.median([m["bpm"] for m in tracks])))),
                        None,
                        2,
                    ),
                ),
                ("Overlap in beats", (1, 64, 8, None, 0)),
            ],
        )
        if not configured:
            return
        order, tempo, beats = configured
        empty = not self.d["clips"]
        # Keep existing clips, settings and fades intact.
        clips, notes = automix(
            tracks,
            tempo,
            beats,
            order != "Library order",
            self.total(),
            tuple(available[:2]),
        )
        preview = QDialog(self)
        preview.setWindowTitle("Review Automix")
        layout = QVBoxLayout(preview)
        layout.addWidget(
            QLabel(
                f"{len(clips)} tracks • {tempo:g} BPM • {clock(end(clips[-1])-clips[0]['start'])} added"
            )
        )
        info = QPlainTextEdit()
        info.setReadOnly(True)
        info.setPlainText(
            "\n".join(
                f"{clock(c['start'])}   {self.media[c['path']]['title']}  ·  {c['speed']:.3f}×\n     {reason}"
                for c, reason in zip(clips, notes)
            )
        )
        layout.addWidget(info)
        buttons = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(preview.accept)
        buttons.rejected.connect(preview.reject)
        layout.addWidget(buttons)
        preview.resize(560, 410)
        if not preview.exec_():
            return

        def apply():
            self.d["clips"].extend(clips)
            if empty:
                self.d.update(bpm=tempo, back=clips[0]["id"])
            self.sel = {clips[0]["id"]}

        self.edit(apply)
        self.msg.setText("Automix added. Audition the overlaps and adjust as needed.")

    def tracklist(self):
        clips = sorted(self.audible(), key=lambda clip: clip["start"])
        if not clips:
            raise ValueError("Add an audible clip first.")
        lines = []
        for pos, clip in enumerate(clips, 1):
            m = self.media[clip["path"]]
            title = f"{m['artist']} – {m['title']}" if m["artist"] else m["title"]
            lines.append(f"{clock(clip['start'])}   {pos}. {title}")
        dialog = QDialog(self)
        dialog.setWindowTitle("Tracklist • audible clips")
        layout = QVBoxLayout(dialog)
        contents = QPlainTextEdit("\n".join(lines))
        contents.setReadOnly(True)
        layout.addWidget(contents)
        layout.addWidget(
            button(
                "Copy tracklist",
                lambda: QApplication.clipboard().setText(contents.toPlainText()),
            )
        )
        dialog.resize(550, 380)
        dialog.exec_()

    def albumMaker(self):
        from album_ui import AlbumStudio
        AlbumStudio(self).exec_()

    def arrangementAlbum(self):
        clips = self.audible()
        total = max([end(c) for c in clips] + [0])
        if total <= 0:
            raise ValueError("Add an audible arrangement before opening Album Maker.")
        from album_ui import AlbumMaker
        dialog = AlbumMaker(total, self.selected(), self)
        if not dialog.exec_() or not dialog.plan:
            return
        plan = copy.deepcopy(dialog.plan)
        snapshot = copy.deepcopy(clips)
        master = float(self.d["master"])

        def completed(paths):
            self.msg.setText("Album rendered • " + str(len(paths)) + " files created")
            QMessageBox.information(self, "Album Maker", "Rendered files:\n\n" + "\n".join(paths))

        self.job(
            lambda: album_tools.render_album(
                plan["folder"], plan["format"], plan["rate"], plan["bitrate"],
                plan["album"], plan["artist"], plan["sections"], snapshot,
                master, plan["tracks"], plan["continuous"], self.cancel, self._reportJobProgress,
            ),
            completed,
            True,
            label="album render",
        )
        self.msg.setText("Album render queued • editing and playback remain available")

    def mixHealth(self):
        clips = self.audible()
        total = max(map(end, clips), default=0)
        if not total:
            raise ValueError("Add an audible clip first.")
        args = graph(clips, self.d["master"], stop=total, measure=True, offline=True)

        def complete(levels):
            loudness, peak = levels
            note = (
                "True peak above −1 dBTP. Consider lowering master gain and measuring again."
                if peak > -1
                else "True peak is at or below −1 dBTP."
            )
            QMessageBox.information(
                self,
                "Rendered mix levels",
                f"{loudness:.1f} LUFS integrated\n{peak:.1f} dBTP\n\n{note}\n"
                "Measured after the limiter and before encoding.",
            )

        self.job(
            lambda: jobs.mix_health(args, total, self.cancel, self._reportJobProgress),
            complete,
            True,
        )
        self.msg.setText("Analyzing rendered mix…")

    def audible(self):
        lanes = self.d["lanes"]
        solo = any(l["solo"] for l in lanes)
        cs = []
        for c in self.d["clips"]:
            l = lanes[c["lane"]]
            if l["mute"] or (solo and not l["solo"]):
                continue
            if c["path"] not in self.media:
                raise ValueError("Relink missing audio or mute its lane.")
            cs.append(dict(c, gain=max(-80, c["gain"] + l["gain"])))
        return cs

    def export(self):
        cs = self.audible()
        total = max([end(c) for c in cs] + [0])
        if not total:
            raise ValueError("Add an audible clip first.")
        r = self.dialog(
            "Export audible lanes • solo to isolate",
            [
                ("Format", ["wav", "mp3", "flac"]),
                ("Hz", ["44100", "48000"]),
                ("MP3 kbps", ["320", "192", "128"]),
                ("WAV bits", ["24", "16"]),
                ("From s", (0, total, 0, None, 3)),
                ("Until s", (0, total, total, None, 3)),
            ],
        )
        if not r:
            return
        ext, hz, k, b, a, z = r
        if round(z - a, 3) < 0.001:
            QMessageBox.warning(self, "Export", "Set the end time after the start time.")
            return
        try:
            args = graph(cs, self.d["master"], a, z, int(hz), offline=True)
        except ValueError as exc:
            QMessageBox.warning(self, "Export", str(exc))
            return
        dest = QFileDialog.getSaveFileName(
            self, "Export to a new file", "mix." + ext, "Audio (*." + ext + ")"
        )[0]
        if not dest:
            return
        if not dest.lower().endswith("." + ext):
            dest += "." + ext
        opts = {
            "mp3": ["-c:a", "libmp3lame", "-b:a", k + "k"],
            "wav": ["-c:a", "pcm_s" + b + "le"],
            "flac": ["-c:a", "flac"],
        }[ext]
        self.job(
            lambda: jobs.export(
                dest, args, opts, z - a, self.cancel, self._reportJobProgress
            ),
            lambda _: self.msg.setText("Exported " + dest),
            True,
            label="export",
        )

    def stop(self, reset=True):
        self._scrubPreviewPlaying = False
        if self.tl.cursorDrag is None or not self.scrubAudioEnabled():
            self.scrubTimer.stop()
        self.reloadTimer.stop()
        self.timer.stop()
        self.meter.setValue(0)
        self.meter.setFormat("−∞ dB")
        if self.player:
            self.posn = self.player.position()
            self.player.close()
            if self.diagnostic is not None:
                self.diagnostic.count("playback_stops")
            self.player = None
        if self.beat_preview:
            self.beat_preview.unlink(missing_ok=True)
            self.beat_preview.parent.rmdir()
            self.beat_preview = None
        if reset:
            self.posn = 0
        self.updateClock()
        self.tl.update()

    def seek(self, t):
        playing = bool(self.player)
        self.stop(False)
        self.posn = t
        self.updateClock()
        self.tl.update()
        if playing and t < self.total():
            self.play()

    def preview(self):
        it = self.lib.currentItem()
        if not it or it.data(0, Qt.UserRole) not in self.media:
            raise ValueError("Choose an available song.")
        self.stop()
        self.loop.setChecked(False)
        self.launch([clip(self.media[it.data(0, Qt.UserRole)], 0)])

    def play(self):
        if self.player:
            self.stop(False)
            return
        if self.loop.isChecked():
            self.bounds = (self.one()["start"], end(self.one()))
            self.posn = self.bounds[0]
        else:
            self.bounds = None
            if self.posn >= self.total():
                self.posn = 0
        self.launch(self.audible(), live=True)

    def launch(self, cs, until=None, live=False, loop=False):
        self.live = live and not self.loop.isChecked()
        if not self.output:
            self.output = Output()
        self.looping = self.loop.isChecked() and until is None
        if self.looping:
            until = self.bounds[1]
        self.player = Playback(
            self.output, cs, self.d["master"], self.posn, until,
            self.looping or loop,
            preview_quality=self.previewQuality(),
        )
        self.next_meter = 0
        self.timer.start()
        if self.diagnostic is not None:
            self.diagnostic.count("playback_starts")

    def updateClock(self):
        self.clock.setText(clock(self.posn) + " / " + clock(self.total()))

    def tick(self):
        if not self.player:
            return
        try:
            if self.looping and not self.loop.isChecked():
                pos = self.player.position()
                self.stop(False)
                self.posn = pos
                self.play()
                return
            recorder = self.diagnostic
            if recorder is None:
                playing = self.player.pump()
            else:
                before = self.player.underruns
                start = time.perf_counter()
                playing = self.player.pump()
                recorder.add("audio_pump_ms", (time.perf_counter()-start)*1000)
                recorder.count("audio_pumps")
                recorder.count("audio_underruns", self.player.underruns-before)
                if self.player.source is not None:
                    recorder.count("audio_decoder_active_pumps")
            if not playing:
                if self._scrubPreviewPlaying:
                    target = (
                        self.tl.cursorDrag["target"]
                        if self.tl.cursorDrag is not None else self.posn
                    )
                    self.stop(False)
                    self._scrubPreviewPlaying = False
                    self.posn = target
                    self.updateClock()
                    self.tl.update()
                    return
                self.stop()
                if self.looping and len(self.selected()) == 1:
                    self.play()
                return
            if not self.editor.isVisible():
                self.posn = self.player.position()
                return
            now = time.monotonic()
            refresh_readout = now >= self.next_meter
            if refresh_readout:
                self.next_meter = now + (.15 if self.eco else .08)
                db = round(20 * math.log10(max(self.player.peak, 0.001)))
                self.meter.setValue(60 + db)
                self.meter.setFormat(f"{db} dB")
            old = self.tl.x(self.posn)
            self.posn = self.player.position()
            if self.diagnostic is not None:
                self.diagnostic.count("playback_position_updates")
            x = self.tl.x(self.posn)
            if self.follow:
                self.scroll.ensureVisible(
                    x, self.scroll.verticalScrollBar().value() + 60, 170, 0
                )
            if refresh_readout:
                self.updateClock()
            if x != old:
                for px in (x, old):
                    self.tl.update(px - 3, 0, 7, self.tl.height())
        except Exception as exc:
            self.stop()
            self.msg.setText(str(exc)[:300])

    def ask(self, s):
        return QMessageBox.question(self, "Fusion Studio", s) == QMessageBox.Yes

    def ready(self):
        if self.busy:
            self.msg.setText("Wait for the current job or cancel it first.")
            return False
        return not self.dirty or self.ask("Discard unsaved changes?")

    def save(self, asnew=False):
        dest = self.path if not asnew else None
        if not dest:
            dest = QFileDialog.getSaveFileName(
                self, "Save project", "untitled.fusion", "Fusion (*.fusion)"
            )[0]
        if not dest:
            return
        if not dest.endswith(".fusion"):
            dest += ".fusion"
            if Path(dest).exists():
                raise ValueError("Choose a new project name.")
        if str(Path(dest).resolve()) in self.d["files"]:
            raise ValueError("Cannot overwrite source.")
        self.writeProject(dest)
        self.path = dest
        self.dirty = False
        self.recovery.unlink(missing_ok=True)
        self.setWindowTitle("Fusion Studio  •  " + Path(dest).name)

    @diagnostic_time("project_save_ms")
    def writeProject(self, dest):
        save_project(dest, self.d)

    def new(self):
        if self.ready():
            self.load(None)

    def open(self):
        if self.ready():
            p = QFileDialog.getOpenFileName(
                self, "Open project", "", "Fusion (*.fusion)"
            )[0]
            if p:
                self.load(p)

    @diagnostic_time("project_load_ui_ms")
    def load(self, path):
        load_started = time.perf_counter() if self.diagnostic is not None else None
        d = migrate_project(json.loads(Path(path).read_text())) if path else blank()
        if path and d.pop("portable_media", False):
            folder = Path(path).resolve().parent
            resolved = {}
            for filename in d["files"]:
                relative = Path(filename)
                if relative.is_absolute() or ".." in relative.parts:
                    raise ValueError("Portable media paths must stay inside the project folder.")
                target = (folder / relative).resolve()
                if not target.is_relative_to(folder):
                    raise ValueError("Portable media path is outside the project folder.")
                resolved[filename] = str(target)
            d["files"] = list(resolved.values())
            for clip_data in d["clips"]:
                clip_data["path"] = resolved[clip_data["path"]]
        if any(not isinstance(x, str) or not os.path.isabs(x) for x in d["files"]):
            raise ValueError("Expected absolute paths.")
        if len(d["lanes"]) != 16:
            raise ValueError("Unsupported project.")
        number(d["bpm"], 30, 300)
        for c in d["clips"]:
            if c["sync"] and not c["bpm"]:
                raise ValueError("Missing synchronized tempo")
            number(c["bpm"], 0, 600)
            number(c["offset"], 0, 86400)
            if "beat_map" in c:
                c["beat_map"] = validate_beat_map(c["beat_map"])
            if c["path"] not in d["files"] or not 0 <= c["lane"] < 16:
                raise ValueError("Bad clip")
            graph([c])
        self.stop()
        self.session = uid()
        self.closeBeatPage()
        self.d = d
        self.media = {}
        if hasattr(self, "tl"):
            self.tl.tiles.clear()
        self.undo = []
        self.redo = []
        self.sel = set()
        self.copied = []
        self.dirty = path == self.recovery
        self.path = None if self.dirty else path
        if not self.dirty:
            self.recovery.unlink(missing_ok=True)
        self.setWindowTitle(
            "Fusion Studio  •  " + (Path(path).name if path else "Untitled")
        )
        self.refresh()
        key = self.add(d["files"], mode="load")
        if load_started is not None and key is not None:
            self.diagnostic_load = self.diagnostic, load_started, key

    def closeEvent(self, e):
        if self._manager is not None and self._manager.active():
            e.ignore()
            self.showMedia()
            self.manager.note.setText("Finish or cancel media jobs before quitting.")
            return
        if not self.ready():
            e.ignore()
            return
        if self.diagnostics_dialog:
            self.diagnostics_dialog.stop()
        self.showStudio()
        self.prefs.setValue("v2Panels", json.dumps([
            self.libraryToggle.isChecked(), self.inspectorToggle.isChecked(),
            self.browserSplitter.sizes()[0], self.body.sizes()[-1],
        ]))
        self.closeBeatPage()
        self.stop()
        self.recovery.unlink(missing_ok=True)
        if self.output:
            self.output.close()
            self.output = None
        e.accept()


def app():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    a = QApplication(sys.argv)
    a.setStyle("Fusion")
    palette = a.palette()
    for role, token in (
        (QPalette.Window, "panel"), (QPalette.Base, "canvas"),
        (QPalette.AlternateBase, "panel_alt"), (QPalette.Button, "panel_alt"),
        (QPalette.Text, "text"), (QPalette.WindowText, "text"),
        (QPalette.ButtonText, "text"), (QPalette.Highlight, "plum"),
        (QPalette.HighlightedText, "canvas"),
    ):
        palette.setColor(role, QColor(TOKENS[token]))
    a.setPalette(palette)
    stylesheet(a)
    for icon in (
        Path(__file__).with_name("packaging") / "fusion-studio.png",
        Path(__file__).with_name("fusion-studio.png"),
    ):
        if icon.is_file():
            a.setWindowIcon(QIcon(str(icon)))
            break
    return a


def stylesheet(a, size=9, accent="#3D6BFF", high=False, touch=False):
    canvas, panel, alt, raised = (
        TOKENS["canvas"], TOKENS["panel"], TOKENS["panel_alt"], TOKENS["raised"]
    )
    border, soft = TOKENS["border"], TOKENS["border_soft"]
    text, dim, disabled = TOKENS["text"], TOKENS["text_dim"], TOKENS["text_disabled"]
    plum = TOKENS["plum"]
    if high:
        text, dim, disabled = "#FFFFFF", "#C2C6D0", "#9298A6"
        border, soft = "#AAB1BD", "#535967"
    sheet = f"""
    QWidget {{ color:{text}; font:{size}pt 'DejaVu Sans'; }}
    QMainWindow,QDialog,QStackedWidget,QScrollArea {{ background:{canvas}; }}
    QMenuBar,QToolBar,QMenu,#navRail,#inspector {{ background:{panel}; }}
    QMenuBar {{ border-bottom:1px solid {soft}; padding:2px 5px; }}
    QMenuBar::item {{ padding:5px 8px; border-radius:3px; }}
    QMenuBar::item:selected,QMenu::item:selected {{ background:{raised}; color:{text}; }}
    QMenu {{ border:1px solid {border}; padding:4px; }}
    QMenu::item {{ padding:5px 22px 5px 10px; }}
    QToolBar {{ spacing:5px; padding:5px 7px; border-bottom:1px solid {soft}; }}
    QToolBar::separator {{ width:1px; margin:3px 4px; background:{border}; }}
    #navRail QToolButton {{ background:transparent; border:1px solid transparent; padding:5px 1px; font-size:{max(8, size-1)}pt; }}
    #navRail QToolButton:hover {{ background:{alt}; }}
    #navRail QToolButton:checked {{ background:{raised}; border-left:2px solid {plum}; }}
    QPushButton,QToolButton {{ background:{alt}; border:1px solid {border}; border-radius:3px; padding:5px 8px; }}
    QPushButton:hover,QToolButton:hover {{ background:{raised}; border-color:{dim}; }}
    QPushButton:pressed,QToolButton:pressed {{ background:{canvas}; }}
    QPushButton:disabled,QToolButton:disabled {{ color:{disabled}; background:{panel}; border-color:{soft}; }}
    QPushButton:checked {{ background:{plum}; color:{canvas}; border-color:{plum}; }}
    QPushButton#action-export,QPushButton#hot {{ background:{accent}; color:#FFFFFF; border-color:{accent}; font-weight:bold; }}
    QPushButton#action-export:hover,QPushButton#hot:hover {{ background:{accent}; border-color:#FFFFFF; }}
    QWidget#clip-inspector {{ background:{panel}; }}
    QComboBox,QLineEdit,QSpinBox,QDoubleSpinBox {{ background:{alt}; border:1px solid {border}; border-radius:3px; padding:4px 6px; selection-background-color:{accent}; }}
    QSpinBox#numericReadout,QDoubleSpinBox#numericReadout {{ font-family:'DejaVu Sans Mono'; font-size:{max(8, size-0.5)}pt; }}
    QComboBox:hover,QLineEdit:hover,QSpinBox:hover,QDoubleSpinBox:hover {{ border-color:{dim}; }}
    QComboBox QAbstractItemView {{ background:{panel}; border:1px solid {border}; selection-background-color:{accent}; }}
    QScrollBar:vertical {{ width:11px; background:{panel}; margin:1px; }}
    QScrollBar:horizontal {{ height:11px; background:{panel}; margin:1px; }}
    QScrollBar::handle {{ background:#494B58; border-radius:3px; min-height:22px; min-width:22px; }}
    QScrollBar::handle:hover {{ background:{dim}; }}
    QScrollBar::add-line,QScrollBar::sub-line {{ width:0; height:0; }}
    QLabel#rackHeading {{ font-weight:bold; color:{text}; }}
    QLabel#rackClock {{ font-family:'DejaVu Sans Mono'; font-weight:bold; color:{text}; }}
    QLabel#brand {{ color:{accent}; font-weight:bold; background:{panel}; }}
    QCheckBox,QRadioButton {{ spacing:6px; }}
    QCheckBox::indicator,QRadioButton::indicator {{ width:14px; height:14px; border:1px solid {dim}; background:{alt}; border-radius:2px; }}
    QCheckBox::indicator:hover,QRadioButton::indicator:hover {{ border-color:{accent}; }}
    QCheckBox::indicator:checked,QRadioButton::indicator:checked {{ background:{plum}; border:3px solid {raised}; width:10px; height:10px; }}
    QCheckBox::indicator:disabled,QRadioButton::indicator:disabled {{ background:{raised}; border-color:{border}; }}
    QTabBar::tab {{ background:{alt}; padding:7px 10px; border-bottom:2px solid {alt}; }}
    QTabBar::tab:selected {{ border-color:{accent}; background:{raised}; }}
    QTreeWidget,QTableWidget {{ background:{canvas}; alternate-background-color:{panel}; border:1px solid {soft}; gridline-color:{soft}; }}
    QTreeWidget::item,QTableWidget::item {{ padding:4px; }}
    QTreeWidget::item:hover,QTableWidget::item:hover {{ background:{raised}; }}
    QTreeWidget::item:selected,QTableWidget::item:selected {{ background:{accent}; color:#FFFFFF; }}
    QHeaderView::section {{ background:{alt}; color:{dim}; border:0; border-right:1px solid {soft}; border-bottom:1px solid {border}; padding:5px 7px; font-weight:bold; }}
    QProgressBar {{ background:{canvas}; text-align:center; border:1px solid {border}; border-radius:2px; }}
    QProgressBar::chunk {{ background:{plum}; }}
    QSlider::groove:horizontal {{ height:4px; background:{border}; border-radius:2px; }}
    QSlider::sub-page:horizontal {{ background:{accent}; border-radius:2px; }}
    QSlider::handle:horizontal {{ width:12px; margin:-5px 0; background:{text}; border:1px solid {border}; border-radius:6px; }}
    QSplitter::handle {{ background:{soft}; }}
    QSplitter::handle:hover {{ background:{accent}; }}
    QScrollArea {{ border:0; }}
    QToolTip {{ background:{raised}; color:{text}; border:1px solid {border}; padding:4px 6px; }}
    """
    if touch:
        sheet += "QPushButton,QToolButton,QComboBox,QSpinBox,QDoubleSpinBox { min-height:30px; }"
    if a.styleSheet() != sheet:
        a.setStyleSheet(sheet)


if __name__ == "__main__":
    a = app()
    CACHE.mkdir(parents=True, exist_ok=True)
    instance = QLockFile(str(CACHE / "session.lock"))
    if not instance.tryLock(50):
        QMessageBox.warning(
            None, "Fusion Studio", "A session is already using the recovery file."
        )
        sys.exit(1)
    w = Studio()

    def error(t, v, tb):
        traceback.print_exception(t, v, tb)
        QMessageBox.warning(w, "Fusion Studio", str(v))

    sys.excepthook = error
    w.show()
    if len(sys.argv) == 4 and sys.argv[1] == "--resume":
        if sys.argv[2] == "dirty":
            w.load(w.recovery)
            w.path = sys.argv[3] or None
        elif sys.argv[3]:
            w.load(sys.argv[3])
    elif w.recovery.exists() and w.ask("Recover unsaved session?"):
        w.load(w.recovery)
    status = a.exec_()
    if getattr(w, "relaunch", None):
        instance.unlock()
        os.execv(
            sys.executable,
            [sys.executable, "-sB", str(Path(__file__).resolve()), *w.relaunch],
        )
    sys.exit(status)
