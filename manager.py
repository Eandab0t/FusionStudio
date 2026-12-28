"""Modeless media manager. All widgets and project changes stay on Qt's thread."""

import json, threading, hashlib, subprocess
from pathlib import Path
from urllib.parse import urlsplit
from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import QDesktopServices, QPixmap, QImageReader
import acquisition as backend
from engine import analyze, atomic, clip, uid
from jobs import BACKGROUND


def btn(label, fn):
    b = QPushButton(label)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: fn())
    return b


def row(*widgets):
    box = QHBoxLayout()
    for w in widgets:
        box.addWidget(QLabel(w) if isinstance(w, str) else w)
    return box


def combo(*items):
    w = QComboBox()
    w.addItems(items)
    return w


def seconds():
    w = QDoubleSpinBox()
    w.setRange(0, 86400)
    w.setDecimals(3)
    return w


def placeholder(s):
    w = QLineEdit()
    w.setPlaceholderText(s)
    return w


def identity(source, remote, opt):
    if remote:
        key = source
    else:
        path = Path(source).resolve()
        stat = path.stat()
        key = [str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
    return hashlib.sha256(json.dumps([key, opt], sort_keys=True).encode()).hexdigest()


def failure_advice(error):
    # Only fixed, reviewed language crosses into UI and diagnostic exports.
    detail = str(error).casefold()
    cases = (
        (("captcha", "not a bot", "bot verification", "confirm you’re not", "confirm you're not"),
         "Provider verification required", "Complete verification in your browser, then import an authorized local file."),
        (("sign in", "login", "authentication", "private video", "age-restricted"),
         "Provider sign-in required", "Use the provider in your browser and import an authorized local file."),
        (("429", "rate limit", "too many requests"), "Rate limited", "Wait before retrying."),
        (("no space", "free on output", "gib to stage", "disk full"),
         "Insufficient disk space", "Free space or choose an output directory on a different drive."),
        (("timed out", "connection", "network", "resolve host"),
         "Network error", "Check your connection and retry."),
        (("unsupported", "no audio stream"),
         "Unsupported media", "Choose a supported individual item or import a local file."),
        (("unavailable", "404", "removed"), "Media unavailable", "Check that the original item is still available."),
        (("integrity", "sha-256"), "Integrity verification failed", "Retry the verified installation from Extensions."),
        (("install verified downloader", "extract", "update yt-dlp"),
         "Downloader needs attention", "Check or repair the verified downloader in Extensions."),
    )
    if isinstance(error, InterruptedError):
        return "Cancelled", "Choose Retry to restart the job."
    return next(((title, action) for words, title, action in cases if any(w in detail for w in words)),
                ("Media job failed", "Check the input, output folder, and Extensions status before retrying."))


class Worker(QRunnable):
    def __init__(self, m, j):
        super().__init__()
        self.m = m
        self.j = j

    def run(self):
        m = self.m
        j = self.j
        k = j["id"]
        ev = j["cancel"]

        def report(p, s):
            m.updateJob.emit(k, int(p), s)

        try:
            with BACKGROUND.slot(ev):
                backend.check(ev)
                report(0, "Running")
                if j["type"] == "install":
                    value = backend.setup(ev, report)
                elif j["type"] == "install-stems":
                    value = backend.setup_separator(ev, report)
                elif j["type"] in ("remove-media", "remove-stems"):
                    value = backend.remove_optional(j["type"])
                elif j["type"] == "info":
                    info = backend.inspect_url(j["src"], ev, report)
                    try:
                        data = backend.thumbnail(info)
                    except Exception:
                        data = b""
                    value = (info, data)
                elif j["type"] == "inspect":
                    value = analyze(j["src"], cancel=ev)
                else:
                    value = backend.execute(j["src"], j["remote"], j["opt"], ev, report)
            m.endJob.emit(k, value)
        except Exception as exc:
            # Some cancellable operations (notably media analysis) report
            # cancellation as ValueError. The Manager UI treats
            # InterruptedError as the cancellation contract.
            if ev.is_set() and not isinstance(exc, InterruptedError):
                exc = InterruptedError(str(exc) or "Media job cancelled")
            m.endJob.emit(k, exc)


class Manager(QDialog):
    updateJob = pyqtSignal(str, int, str)
    endJob = pyqtSignal(str, object)
    versionsReady = pyqtSignal(str)

    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.setWindowTitle("Fusion Studio   /   Media")
        self.resize(1070, 720)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.jobs = {}
        self.history = []
        self.updateJob.connect(self.progress)
        self.endJob.connect(self.finish)
        outer = QVBoxLayout(self)
        tabs = self.tabs = QTabWidget()
        outer.addWidget(tabs)

        def page(name):
            panel = QWidget()
            tabs.addTab(panel, name)
            return QVBoxLayout(panel)

        dl = page("Download Media")
        local = page("Convert local files")
        self.addons = QDialog(self.w)
        self.addons.setWindowTitle("Fusion Studio · Extensions")
        self.addons.resize(600, 530)
        addons_layout = QVBoxLayout(self.addons)
        addon_scroll = QScrollArea()
        addon_scroll.setWidgetResizable(True)
        addon_panel = QWidget()
        tools = QVBoxLayout(addon_panel)
        addon_scroll.setWidget(addon_panel)
        addons_layout.addWidget(addon_scroll)
        self.urls = QPlainTextEdit()
        self.urls.setPlaceholderText(
            "One permitted HTTP(S) media URL per line • individual items only"
        )
        self.urls.setMaximumHeight(66)
        self.urls.textChanged.connect(self.resetDetails)
        dl.addWidget(self.urls)
        self.authorized = QCheckBox(
            "I have permission to download and use this material under the source terms."
        )
        dl.addWidget(self.authorized)
        self.quality = combo("Best available", "1080p", "720p", "480p", "360p")
        self.stream = combo("Automatic stream")
        self.stream.setMaximumWidth(270)
        dl.addLayout(
            row(
                btn("Get details", self.details),
                "Video limit",
                self.quality,
                self.stream,
                btn("Queue download", lambda: self.enqueue(True)),
            )
        )
        self.pic = QLabel()
        self.pic.setFixedSize(100, 52)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        dl.addLayout(row(self.pic, self.summary))
        self.resetDetails()
        self.files = QListWidget()
        self.files.setMaximumHeight(110)
        local.addWidget(self.files)
        local.addLayout(
            row(
                btn("Choose files…", self.browse),
                btn("Clear", self.files.clear),
                btn("Queue conversion", lambda: self.enqueue(False)),
            )
        )
        self.deps = QLabel()
        self.deps.setWordWrap(True)
        self.deps.setText("Check installed extension versions.")
        self.versions_pending = False
        self.versionsReady.connect(self.showVersions)
        description = QLabel("Manage optional processing extensions here. Media Downloads, Library and Conversion remain separate tools.")
        description.setWordWrap(True)
        tools.addWidget(description)
        tools.addWidget(self.deps)
        tools.addLayout(
            row(
                btn("Check versions", self.versions),
                btn("Install / repair verified downloader • 3.2 MB", self.install),
            )
        )
        tools.addLayout(
            row(
                btn("Remove downloader", lambda: self.changeTool("remove-media")),
                btn("Install CPU separator", lambda: self.changeTool("install-stems")),
                btn(
                    "Remove managed separator", lambda: self.changeTool("remove-stems")
                ),
            )
        )
        search = QLineEdit()
        search.setPlaceholderText("Find an extension")
        tools.addWidget(search)
        self.addon_checks = {}
        self.addon_rows = {}
        for key, (name, open_view, _) in self.w.ui_extensions.items():
            check = QCheckBox(name)
            check.toggled.connect(lambda enabled, key=key: self.toggleAddon(key, enabled))
            self.addon_checks[key] = check
            view = btn("Open", open_view)
            view.setAccessibleName("Open " + name)
            group = QWidget()
            group.setLayout(row(check, view))
            self.addon_rows[key] = (group, view)
            tools.addWidget(group)
        user_heading = QLabel("User extensions · manual install")
        user_heading.setObjectName("userExtensionsHeading")
        tools.addWidget(user_heading)
        self.user_extension_path = QLabel(str(self.w.userExtensionHost.directory))
        self.user_extension_path.setTextFormat(Qt.PlainText)
        self.user_extension_path.setToolTip(str(self.w.userExtensionHost.directory))
        self.user_extension_path.setWordWrap(True)
        tools.addWidget(self.user_extension_path)
        tools.addLayout(row(
            btn("Open extensions folder", self.openUserExtensionFolder),
            btn("Authoring guide", self.openExtensionGuide),
        ))
        self.user_extension_panel = QWidget()
        self.user_extension_layout = QVBoxLayout(self.user_extension_panel)
        self.user_extension_layout.setContentsMargins(0, 0, 0, 0)
        self.user_extension_layout.setSpacing(3)
        tools.addWidget(self.user_extension_panel)
        self.user_extension_rows = {}
        self.refreshUserExtensions()
        search.textChanged.connect(self.filterAddons)
        tools.addWidget(btn("Show job progress", self.show))
        tools.addWidget(btn("Restart Fusion Studio", self.w.restart))
        tools.addStretch()
        self.kind = combo("Audio only", "Video + audio")
        self.fmt = combo(*backend.AUDIO)
        self.kind.currentIndexChanged.connect(self.switch)
        self.rate = combo("Auto", "44100", "48000")
        self.bitrate = combo("Auto", "128", "192", "256", "320")
        self.start = seconds()
        self.stop = seconds()
        self.stop.setSpecialValueText("End")
        outer.addLayout(
            row(
                self.kind,
                self.fmt,
                "Hz",
                self.rate,
                "Audio kb/s",
                self.bitrate,
                "From s",
                self.start,
                "To s",
                self.stop,
            )
        )
        self.title = placeholder("Title")
        self.artist = placeholder("Artist")
        self.album = placeholder("Album")
        self.normalize = QCheckBox("Normalize −16 LUFS")
        self.silence = QCheckBox("Shorten silence")
        outer.addLayout(
            row(self.title, self.artist, self.album, self.normalize, self.silence)
        )
        self.folder = QLineEdit(str(Path.home() / "Downloads" / "Fusion Studio"))
        self.auto = QCheckBox("Auto-import + analyze")
        self.auto.setChecked(True)
        self.slots = QSpinBox()
        self.slots.setRange(1, 4)
        self.slots.setValue(max(1, min(4, w.prefs.value("mediaWorkerLimit", 2, type=int))))
        self.slots.valueChanged.connect(self.workerLimitChanged)
        outer.addLayout(
            row(
                "Save to",
                self.folder,
                btn("Browse…", self.directory),
                self.auto,
            )
        )
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels(
            ["Item", "State", "Progress", "Speed / ETA / size or details"]
        )
        for i, size in enumerate([240, 115, 140]):
            self.list.setColumnWidth(i, size)
        self.list.setMinimumHeight(130)
        outer.addWidget(self.list, 1)
        self.note = QLabel("Only use trusted sources. Auto-import never places clips.")
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        self.note.setMaximumHeight(58)
        self.list.currentItemChanged.connect(
            lambda item, old: self.note.setText(item.text(3)) if item else None
        )
        outer.addLayout(
            row(
                btn("Cancel", self.cancel),
                btn("Retry", self.retry),
                btn("Open folder", self.reveal),
                btn("Error details…", self.errorDetails),
                btn("Clear history", self.clear),
                btn("Close", self.hide),
            )
        )
        outer.addLayout(
            row(
                *[
                    btn(name, lambda n=name: self.action(n))
                    for name in [
                        "Library + analyze",
                        "Timeline",
                        "Set backing",
                        "Vocals",
                        "Instrumental",
                        "Four stems",
                    ]
                ]
            )
        )
        outer.addWidget(self.note)
        if backend.HISTORY.exists():
            try:
                self.history = json.loads(backend.HISTORY.read_text())[-100:]
                for rec in self.history:
                    if Path(rec["path"]).is_file():
                        self.previous(rec)
            except (OSError, ValueError, KeyError, TypeError):
                self.history = []
                self.note.setText("History unavailable.")

    def versions(self):
        if self.versions_pending:
            return
        self.deps.setText("Checking installed extensions…")
        self.versions_pending = True
        threading.Thread(target=self.readVersions, daemon=True).start()

    def workerLimitChanged(self, value):
        if self.w.eco:
            return
        self.w.prefs.setValue("mediaWorkerLimit", value)
        self.w.previousWorkers = value
        self.pool.setMaxThreadCount(value)

    def showVersions(self, result):
        self.versions_pending = False
        self.deps.setText(result)

    def readVersions(self):
        statuses = []
        for name in ("ffmpeg", "ffprobe", "ffplay"):
            path = Path("/usr/bin") / name
            try:
                version = (
                    subprocess.check_output([str(path), "-version"], timeout=2)
                    .decode()
                    .split()[2]
                )
            except Exception:
                version = "missing • repair Debian ffmpeg package"
            statuses.append(name + " " + version)
        statuses.append(
            "yt-dlp "
            + (
                backend.VERSION
                if backend.installed()
                else "not installed or integrity check failed"
            )
        )
        statuses.append(
            "CPU separator "
            + (
                "installed"
                if (backend.STEMS / "venv/bin/python").is_file()
                else "not managed"
            )
        )
        self.versionsReady.emit("   /   ".join(statuses))

    def filterAddons(self, query):
        for key, (group, _) in self.addon_rows.items():
            group.setVisible(query.strip().casefold() in self.addon_checks[key].text().casefold())

    def toggleAddon(self, key, enabled):
        self.w.setAddonEnabled(key, enabled)
        self.refreshAddonChecks()

    def refreshAddonChecks(self):
        for key, check in self.addon_checks.items():
            with QSignalBlocker(check):
                check.setChecked(self.w.addonEnabled(key))
            installed = self.w.addonInstalled(key)
            check.setEnabled(installed)
            self.addon_rows[key][1].setEnabled(installed and check.isChecked())

    def showAddons(self):
        self.refreshAddonChecks()
        self.refreshUserExtensions()
        self.addons.show()
        self.addons.raise_()
        self.versions()

    def openUserExtensionFolder(self):
        self.w.userExtensionHost.directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.w.userExtensionHost.directory)))

    def openExtensionGuide(self):
        path = Path(__file__).resolve().parent / "docs" / "EXTENSIONS.md"
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def extensionDetails(self, info):
        message = info.error or info.description or "No additional details."
        QMessageBox.information(self, info.name, message)

    def updateUserExtensionStatus(self, key, error):
        record = self.user_extension_rows.get(key)
        if record:
            record[2].setText("Error")
            record[2].setToolTip(error)

    def refreshUserExtensions(self):
        if not hasattr(self, "user_extension_layout"):
            return
        while self.user_extension_layout.count():
            item = self.user_extension_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self.user_extension_rows = {}
        host = self.w.userExtensionHost
        records = host.refresh()
        for key, info in records.items():
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(2, 1, 2, 1)
            check = QCheckBox(info.name)
            check.setObjectName("user-extension-" + key)
            check.setToolTip(info.description or info.name)
            check.setChecked(key in host.loaded)
            check.setEnabled(not info.error or info.error.startswith(("Runtime error:", "Could not load:")))
            status_text = "Error" if info.error else (
                "Loaded" if key in host.loaded else
                "Review update" if info.needs_review else "Disabled")
            status = QLabel(status_text)
            status.setObjectName("user-extension-status-" + key)
            status.setToolTip(info.error or ("Extension files changed since approval; review before enabling."
                                              if info.needs_review else status_text))
            details = btn("Details", lambda info=info: self.extensionDetails(info))
            details.setMaximumWidth(72)
            row_layout.addWidget(check, 1)
            row_layout.addWidget(status)
            row_layout.addWidget(details)
            self.user_extension_layout.addWidget(row_widget)
            self.user_extension_rows[key] = (row_widget, check, status)
            check.toggled.connect(
                lambda enabled, key=key: self.w.setUserExtensionEnabled(key, enabled))
        if not records:
            empty = QLabel("No local extensions found. Extensions start disabled.")
            empty.setObjectName("userExtensionsEmpty")
            self.user_extension_layout.addWidget(empty)

    def install(self):
        if self.active() or self.w.busy:
            raise ValueError("Finish active jobs before changing optional tools.")
        if self.w.ask(
            "Download yt-dlp "
            + backend.VERSION
            + " (3.2 MB) from PyPI and verify SHA-256 before local installation?"
        ):
            self.submit("install", "Verified yt-dlp")

    def changeTool(self, kind):
        if self.active() or self.w.busy:
            raise ValueError("Finish active jobs before changing optional tools.")
        prompts = {
            "install-stems": "Install Demucs, CPU-only PyTorch and the 84 MB HTDemucs model? Allow at least 2 GiB of free space. Fusion Studio restarts when finished.",
            "remove-stems": "Remove the managed separator runtime and model? Existing rendered stems stay on disk. Fusion Studio restarts when finished.",
            "remove-media": "Remove the optional downloader? Existing media stays on disk. Fusion Studio restarts when finished.",
        }
        if self.w.ask(prompts[kind]):
            self.submit(kind, "Extensions")

    def switch(self, i):
        self.fmt.clear()
        self.fmt.addItems(list(backend.VIDEO if i else backend.AUDIO))
        self.silence.setEnabled(not i)
        self.silence.setChecked(False)

    def browse(self):
        paths = QFileDialog.getOpenFileNames(self, "Select audio or video")[0]
        self.files.addItems(paths)

    def directory(self):
        path = QFileDialog.getExistingDirectory(self, "Output folder")
        if path:
            self.folder.setText(path)

    def resetDetails(self):
        if self.sender() is self.urls:
            self.authorized.setChecked(False)
        self.stream.clear()
        self.stream.addItem("Automatic stream")
        self.pic.clear()
        self.summary.setText(
            "Get details for a single link. Use Extensions to install the optional downloader."
            if not backend.WHEEL.is_file()
            else "Get details for a single link or queue multiple URLs."
        )

    def links(self):
        if not self.authorized.isChecked():
            raise ValueError("First confirm permission for these URLs.")
        urls = [
            backend.check_url(s.strip())
            for s in self.urls.toPlainText().splitlines()
            if s.strip()
        ]
        if not urls:
            raise ValueError("Paste at least one URL.")
        if not backend.installed():
            raise ValueError("Open Extensions and install the verified downloader.")
        return urls

    def details(self):
        urls = self.links()
        if len(urls) != 1:
            raise ValueError("Use one URL for details.")
        self.submit("info", urls[0], True)

    def showinfo(self, src, value):
        if src != self.urls.toPlainText().strip():
            return
        info, thumb = value
        self.resetDetails()
        self.summary.setText(
            str(info.get("title", "Media"))[:120]
            + "   •   "
            + str(
                info.get("duration_string")
                or info.get("duration")
                or "duration unknown"
            )
        )
        if thumb:
            buf = QBuffer()
            buf.setData(thumb)
            buf.open(QIODevice.ReadOnly)
            reader = QImageReader(buf)
            size = reader.size()
            if (
                reader.format() in (b"png", b"jpeg", b"webp")
                and size.isValid()
                and size.width() * size.height() <= 16000000
            ):
                reader.setScaledSize(size.scaled(100, 52, Qt.KeepAspectRatio))
                self.pic.setPixmap(QPixmap.fromImage(reader.read()))
        for f in info.get("formats", []):
            if (
                f.get("has_drm")
                or not f.get("format_id")
                or (f.get("vcodec") == "none" and f.get("acodec") == "none")
            ):
                continue
            self.stream.addItem(
                f"{f.get('format_id')} • {f.get('ext')} • {f.get('resolution') or 'audio'} • {f.get('abr') or f.get('tbr') or '?'}k",
                f["format_id"],
            )

    def options(self, remote):
        if self.stop.value() and self.stop.value() <= self.start.value():
            raise ValueError("End must be after start.")
        if not self.folder.text().strip():
            raise ValueError("Choose an output directory.")
        return dict(
            folder=str(Path(self.folder.text()).expanduser().resolve()),
            format=self.fmt.currentText(),
            height=(
                [0, 1080, 720, 480, 360][self.quality.currentIndex()] if remote else 0
            ),
            stream=self.stream.currentData() if remote else None,
            start=self.start.value(),
            stop=self.stop.value(),
            bitrate=(
                int(self.bitrate.currentText()) if self.bitrate.currentIndex() else 0
            ),
            rate=int(self.rate.currentText()) if self.rate.currentIndex() else 0,
            normalize=self.normalize.isChecked(),
            silence=self.silence.isChecked(),
            title=self.title.text(),
            artist=self.artist.text(),
            album=self.album.text(),
        )

    def enqueue(self, remote):
        items = (
            self.links()
            if remote
            else [self.files.item(i).text() for i in range(self.files.count())]
        )
        if not items:
            raise ValueError("Choose local files first.")
        opt = self.options(remote)
        for src in items:
            key = identity(src, remote, opt)
            if any(
                j.get("key") == key and j["active"] for j in self.jobs.values()
            ) or any(
                r["key"] == key and Path(r["path"]).is_file() for r in self.history
            ):
                self.note.setText(
                    "Duplicate skipped. Clear history to repeat a completed job."
                )
                continue
            self.submit("media", src, remote, opt, key)

    def item(self, j, name):
        k = uid()
        it = QTreeWidgetItem([name, "Queued", "", ""])
        it.setData(0, Qt.UserRole, k)
        self.list.insertTopLevelItem(0, it)
        bar = QProgressBar()
        bar.setValue(0)
        self.list.setItemWidget(it, 2, bar)
        j.update(id=k, it=it, bar=bar)
        self.jobs[k] = j
        self.list.setCurrentItem(it)

    def previous(self, rec):
        dest = Path(rec["path"])
        j = dict(type="history", active=False, dest=dest)
        self.item(j, dest.name)
        j["bar"].setValue(100)
        j["it"].setText(1, "Completed")
        j["it"].setText(3, str(dest))

    def submit(self, kind, src, remote=False, opt=None, key=None, action=None):
        j = dict(
            type=kind,
            src=src,
            remote=remote,
            opt=opt,
            key=key,
            cancel=threading.Event(),
            active=True,
            auto=self.auto.isChecked(),
            project=self.w.session,
            action=action,
        )
        label = urlsplit(src).hostname if remote else Path(src).name
        self.item(
            j,
            {"inspect": "Analyze • ", "info": "Details • ", "install": "Setup • "}.get(
                kind, ""
            )
            + label,
        )
        self.pool.start(Worker(self, j))

    def progress(self, k, p, s):
        j = self.jobs[k]
        j["bar"].setValue(p)
        j["it"].setText(1, "Running")
        j["it"].setText(3, s)

    def finish(self, k, value):
        j = self.jobs[k]
        it = j["it"]
        j["active"] = False
        if isinstance(value, Exception):
            it.setText(
                1, "Cancelled" if isinstance(value, InterruptedError) else "Failed"
            )
            title, action = failure_advice(value)
            j["failure"] = (title, action)
            it.setText(3, title)
            self.note.setText(f"{title}. {action}")
            return
        it.setText(1, "Completed")
        j["bar"].setValue(100)
        if j["type"] in ("install", "install-stems", "remove-media", "remove-stems"):
            self.versions()
            message = (
                "Downloader installed and SHA-256 verified."
                if j["type"] == "install"
                else str(value)
            )
            it.setText(3, message)
            self.note.setText(message)
            if not self.active() and not self.w.busy:
                QMessageBox.information(
                    self,
                    "Extensions",
                    message + " Fusion Studio will now reopen your project.",
                )
                self.w.restart()
            else:
                self.note.setText(
                    message + " Finish active jobs, then choose Restart Fusion Studio."
                )
        elif j["type"] == "info":
            self.showinfo(j["src"], value)
            it.setText(3, "Details retrieved")
        elif j["type"] == "inspect":
            it.setText(3, "Analyzed")
            if self.w.session == j["project"]:
                self.apply(value, j["action"])
            else:
                it.setText(3, "Project changed. Import from history.")
        else:
            j["dest"] = value
            it.setText(0, value.name)
            it.setText(3, f"{value.stat().st_size/1048576:.2f} MiB • {value}")
            self.history = (self.history + [dict(path=str(value), key=j["key"])])[-100:]
            backend.HOME.mkdir(parents=True, exist_ok=True)
            atomic(backend.HISTORY, self.history)
            if j["auto"] and self.w.session == j["project"]:
                self.submit("inspect", str(value), action="Library + analyze")

    def apply(self, m, action):
        w = self.w
        path = m["path"]
        w.media[path] = m

        def insert():
            if path not in w.d["files"]:
                w.d["files"].append(path)
            if action in ("Timeline", "Set backing"):
                used = {c["lane"] for c in w.d["clips"]}
                lane = next((i for i in range(16) if i not in used), 15)
                c = clip(m, lane)
                w.d["clips"].append(c)
                w.sel = {c["id"]}

        w.edit(insert)
        w.refresh()
        if action == "Set backing":
            if 30 <= m["bpm"] <= 300:
                w.backing()
            else:
                self.note.setText(
                    "Clip added. Correct its source BPM before Set backing."
                )
        elif action in ("Vocals", "Instrumental", "Four stems"):
            import jobs

            w.job(
                lambda: jobs.separate(
                    path, action, "Balanced", w.cancel, w.progress.emit
                ),
                lambda paths: w.add(paths, mode="library"),
                True,
            )
        elif action == "Timeline":
            self.hide()

    def selected(self):
        item = self.list.currentItem()
        if item is None:
            raise ValueError("Select a job.")
        return self.jobs[item.data(0, Qt.UserRole)]

    def file(self):
        j = self.selected()
        dest = j.get("dest") or (Path(j["src"]) if j["type"] == "inspect" else None)
        if not dest or not dest.is_file():
            raise ValueError("Select a completed media file.")
        return dest

    def action(self, name):
        self.submit("inspect", str(self.file()), action=name)

    def reveal(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.file().parent)))

    def cancel(self):
        j = self.selected()
        if j["active"]:
            j["cancel"].set()
            j["it"].setText(1, "Stopping")

    def errorDetails(self):
        j = self.selected()
        if "failure" not in j:
            self.note.setText("Select a failed or cancelled job.")
            return
        title, action = j["failure"]
        revision = Path(__file__).with_name("build-revision")
        build = revision.read_text().strip()[:12] if revision.is_file() else "source build"
        safe = f"Fusion Studio {build}\nJob: {j['type']}\n{title}\n{action}\n"
        box = QMessageBox(QMessageBox.Warning, "Media diagnostics", title, QMessageBox.Close, self)
        box.setInformativeText(action)
        retry = box.addButton("Retry", QMessageBox.ActionRole)
        repair = box.addButton("Extensions", QMessageBox.ActionRole)
        copy = box.addButton("Copy diagnostics", QMessageBox.ActionRole)
        save = box.addButton("Save diagnostics…", QMessageBox.ActionRole)
        # Provider verification, sign-in, and other remedies above are self-serve.
        # Anything else is worth a report, so offer a pre-filled GitHub issue.
        self_serve = {"Provider verification required", "Provider sign-in required",
                      "Rate limited", "Insufficient disk space", "Cancelled"}
        report = box.addButton("Report issue…", QMessageBox.ActionRole) if title not in self_serve else None
        box.exec_()
        selected = box.clickedButton()
        if selected is retry:
            self.retry()
        elif selected is repair:
            self.showAddons()
        elif selected is copy:
            QApplication.clipboard().setText(safe)
        elif selected is save:
            path = QFileDialog.getSaveFileName(self, "Save diagnostics", "fusion-diagnostics.txt", "Text (*.txt)")[0]
            if path:
                Path(path).write_text(safe)
        elif report is not None and selected is report:
            from urllib.parse import quote
            body = quote(f"```\n{safe}```\n\nWhat I was doing:\n")
            QDesktopServices.openUrl(QUrl(
                "https://github.com/Eandab0t/FusionStudio/issues/new"
                f"?title={quote(f'Media job failed: {title}')}&body={body}"
            ))

    def retry(self):
        j = self.selected()
        if j["it"].text(1) not in ("Failed", "Cancelled"):
            raise ValueError("Select a failed or cancelled job.")
        if j["remote"] and (
            not self.authorized.isChecked() or j["src"] not in self.links()
        ):
            raise ValueError(
                "Paste the original link and confirm permission before retry."
            )
        if j["type"] == "install":
            return self.install()
        if j["type"] in ("install-stems", "remove-media", "remove-stems"):
            return self.changeTool(j["type"])
        if j.get("key") and (
            any(a.get("key") == j["key"] and a["active"] for a in self.jobs.values())
            or any(
                r["key"] == j["key"] and Path(r["path"]).is_file() for r in self.history
            )
        ):
            raise ValueError("Already queued or completed.")
        self.submit(j["type"], j["src"], j["remote"], j["opt"], j["key"], j["action"])

    def clear(self):
        if self.active():
            raise ValueError("Finish or cancel running jobs first.")
        self.history = []
        backend.HISTORY.unlink(missing_ok=True)
        self.list.clear()
        self.jobs.clear()

    def active(self):
        return any(j["active"] for j in self.jobs.values())
