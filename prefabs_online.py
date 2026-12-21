"""Optional, disabled-by-default extension: browse Internet Archive's public
catalog and import an explicitly chosen, user-confirmed audio file into the
existing local Prefabs store.

Disabled by default: the UI is only reachable through Studio.showPrefabsOnline,
which is gated on Studio.addonEnabled("prefabsonline") exactly like every
other optional extension in this app, and a fresh install enables nothing.

No account or API key is required for this first provider. Only Internet
Archive's own documented, public endpoints are used:
  - https://archive.org/advancedsearch.php  (search)
  - https://archive.org/metadata/<identifier>  (item detail / file list)
  - https://archive.org/download/<identifier>/<filename>  (the file itself)

No network call happens until the user explicitly clicks Search, and no
download happens until the user explicitly clicks Download and confirms a
dialog naming the exact file, its license status, and its source. Nothing
here runs automatically: no auto-search on open, no auto-download, no
auto-arrangement, no telemetry, and no required cloud service — Internet
Archive is reached only when the user asks to reach it.

Uses only the standard library (urllib, json) — no new dependency.
"""
import json
import re
import urllib.request
import urllib.parse
from datetime import date
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QTextEdit,
)

from engine import analyze, atomic, fingerprint
from prefabs import INDEX

SEARCH_URL = "https://archive.org/advancedsearch.php"
METADATA_URL = "https://archive.org/metadata/{identifier}"
DOWNLOAD_URL = "https://archive.org/download/{identifier}/{filename}"
DETAILS_URL = "https://archive.org/details/{identifier}"

# Audio formats this extension will offer; Internet Archive items commonly
# also bundle thumbnails, item XML, and other derivative files we don't want.
AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff", ".aif", ".opus"}

TIMEOUT = 20
MAX_RESULTS = 25


def _open(url, timeout=TIMEOUT):
    """Thin, overridable seam around urllib so tests can supply canned
    responses without any real network access."""
    request = urllib.request.Request(url, headers={"User-Agent": "FusionStudio-PrefabsOnline/1"})
    return urllib.request.urlopen(request, timeout=timeout)


def search_items(query, rows=MAX_RESULTS):
    """Explicit, user-initiated search against Internet Archive's public
    advanced-search API. Raises ValueError with a clear message on a
    malformed or unexpected response rather than surfacing a raw parser
    traceback."""
    query = query.strip()
    if not query:
        raise ValueError("Enter a search term first.")
    params = {
        "q": f"mediatype:(audio) AND ({query})",
        "fl[]": ["identifier", "title", "creator", "mediatype", "licenseurl"],
        "rows": str(rows),
        "page": "1",
        "output": "json",
    }
    url = SEARCH_URL + "?" + urllib.parse.urlencode(params, doseq=True)
    try:
        with _open(url) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except (OSError, TimeoutError) as error:
        raise ValueError(f"Could not reach Internet Archive: {error}") from error
    except json.JSONDecodeError as error:
        raise ValueError("Internet Archive returned an unreadable search response.") from error
    try:
        docs = payload["response"]["docs"]
        if not isinstance(docs, list):
            raise TypeError
    except (KeyError, TypeError) as error:
        raise ValueError("Internet Archive's search response was not in the expected shape.") from error
    results = []
    for doc in docs:
        if not isinstance(doc, dict) or not doc.get("identifier"):
            continue
        creator = doc.get("creator")
        if isinstance(creator, list):
            creator = ", ".join(str(c) for c in creator)
        results.append({
            "identifier": doc["identifier"],
            "title": doc.get("title") or doc["identifier"],
            "creator": creator or "Unknown creator",
            "licenseurl": doc.get("licenseurl") or "",
        })
    return results


def classify_license(licenseurl):
    """Map a reported license URL (if any) to a short label and a status
    used to decide what warning, if any, to show. Internet Archive items
    vary widely in rights; an item is never assumed free merely because it
    is listed there."""
    if not licenseurl:
        return "Not reported by Internet Archive — rights unverified.", "unverified"
    url = licenseurl.casefold()
    if "publicdomain" in url:
        return f"Public domain dedication ({licenseurl})", "public-domain"
    if "by-nc" in url:
        return f"Creative Commons — NonCommercial ({licenseurl})", "noncommercial"
    if "creativecommons.org" in url:
        return f"Creative Commons ({licenseurl})", "permissive"
    return f"Reported license: {licenseurl}", "unverified"


def fetch_item_metadata(identifier):
    """Fetch an item's public metadata and reduce its file list to the
    audio files this extension can import, with exact format/size/license
    as reported — nothing inferred or assumed."""
    url = METADATA_URL.format(identifier=identifier)
    try:
        with _open(url) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except (OSError, TimeoutError) as error:
        raise ValueError(f"Could not reach Internet Archive: {error}") from error
    except json.JSONDecodeError as error:
        raise ValueError("Internet Archive returned an unreadable item response.") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("files"), list):
        raise ValueError("Internet Archive's item response was not in the expected shape.")
    metadata = payload.get("metadata") or {}
    creator = metadata.get("creator")
    if isinstance(creator, list):
        creator = ", ".join(str(c) for c in creator)
    licenseurl = metadata.get("licenseurl") or ""
    files = []
    for entry in payload["files"]:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        if not name or Path(name).suffix.casefold() not in AUDIO_EXTENSIONS:
            continue
        size = entry.get("size")
        try:
            size = int(size)
        except (TypeError, ValueError):
            size = None
        files.append({"name": name, "format": entry.get("format") or Path(name).suffix.lstrip("."),
                      "size": size})
    label, status = classify_license(licenseurl)
    return {
        "identifier": identifier,
        "title": metadata.get("title") or identifier,
        "creator": creator or "Unknown creator",
        "licenseurl": licenseurl,
        "license_label": label,
        "license_status": status,
        "permalink": DETAILS_URL.format(identifier=identifier),
        "files": files,
    }


def safe_filename(identifier, name):
    """A filesystem-safe destination filename: letters, digits, spaces and
    `._-` only, prefixed with the item identifier to avoid collisions
    between items that happen to share a plain filename like audio.mp3."""
    base = f"{identifier}-{Path(name).name}"
    cleaned = re.sub(r"[^A-Za-z0-9 ._-]", "_", base).strip(" ._") or "archive-item"
    return cleaned[:180]


def download_item_file(identifier, filename, destination, cancel, report):
    """Stream a single, user-selected Internet Archive file to disk.
    Raises InterruptedError if cancelled (matching this app's existing
    "Cancelled" job-status convention) and ValueError with a clear message
    on any other failure. Never runs unless explicitly called after the
    user confirmed the download dialog."""
    url = DOWNLOAD_URL.format(identifier=identifier, filename=filename)
    destination = Path(destination)
    temp = destination.with_suffix(destination.suffix + ".part")
    try:
        with _open(url) as response:
            total = response.headers.get("Content-Length")
            total = int(total) if total and total.isdigit() else None
            received = 0
            with temp.open("wb") as out:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise InterruptedError("Cancelled")
                    chunk = response.read(262144)
                    if not chunk:
                        break
                    out.write(chunk)
                    received += len(chunk)
                    if report is not None:
                        pct = f" {round(received * 100 / total)}%" if total else ""
                        report(f"Downloading…{pct}")
        temp.replace(destination)
    except (OSError, TimeoutError) as error:
        temp.unlink(missing_ok=True)
        if isinstance(error, InterruptedError):
            raise
        raise ValueError(f"Download failed: {error}") from error
    except InterruptedError:
        temp.unlink(missing_ok=True)
        raise
    return destination


class PrefabsOnline(QDialog):
    def __init__(self, studio, button, row):
        super().__init__(studio)
        self.studio = studio
        self.setWindowTitle("Prefabs Online · Internet Archive (optional)")
        self.resize(820, 560)
        self.results = []
        self.detail = None
        self.records = {}
        if INDEX.is_file():
            try:
                self.records = json.loads(INDEX.read_text())
                if not isinstance(self.records, dict):
                    raise ValueError
            except (OSError, ValueError):
                self.records = {}
        self._download_key = None

        layout = QVBoxLayout(self)
        notice = QLabel(
            "Searches Internet Archive's public catalog only when you click Search. "
            "Nothing downloads until you pick a file and confirm."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)

        search_row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search Internet Archive for audio")
        self.query.returnPressed.connect(self.search)
        search_row.addWidget(self.query, 1)
        search_row.addWidget(button("Search", self.search))
        layout.addLayout(search_row)

        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setObjectName("prefabsOnlineResults")
        self.list.currentRowChanged.connect(self.show_detail)
        body.addWidget(self.list, 1)

        detail_column = QVBoxLayout()
        self.detail_title = QLabel("Search to see results.")
        self.detail_title.setWordWrap(True)
        detail_column.addWidget(self.detail_title)
        self.detail_text = QTextEdit()
        self.detail_text.setObjectName("prefabsOnlineDetail")
        self.detail_text.setReadOnly(True)
        self.detail_text.setMaximumHeight(160)
        detail_column.addWidget(self.detail_text)
        self.file_list = QListWidget()
        self.file_list.setObjectName("prefabsOnlineFiles")
        detail_column.addWidget(self.file_list)
        self.progress = QProgressBar()
        self.progress.setObjectName("prefabsOnlineProgress")
        self.progress.setVisible(False)
        detail_column.addWidget(self.progress)
        buttons = QHBoxLayout()
        self.download_button = button("Download…", self.confirm_download)
        self.download_button.setObjectName("prefabsOnlineDownload")
        self.download_button.setEnabled(False)
        buttons.addWidget(self.download_button)
        self.cancel_button = button("Cancel", self.cancel_download)
        self.cancel_button.setObjectName("prefabsOnlineCancel")
        self.cancel_button.setVisible(False)
        buttons.addWidget(self.cancel_button)
        detail_column.addLayout(buttons)
        body.addLayout(detail_column, 1)
        layout.addLayout(body)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(button("Close", self.accept))

        self.studio.jobProgress.connect(self._on_job_progress)

    # -- Search -----------------------------------------------------------
    def search(self):
        query = self.query.text()
        self.list.clear()
        self.results = []
        self.status.setText("Searching…")

        def complete(result):
            if isinstance(result, Exception):
                self.status.setText(str(result))
                return
            self.results = result
            for item in result:
                entry = QListWidgetItem(f"{item['title']}  ·  {item['creator']}")
                entry.setData(Qt.UserRole, item["identifier"])
                self.list.addItem(entry)
            self.status.setText(f"{len(result)} result(s)." if result else "No results.")

        self.studio.job(lambda: self._safe_search(query), complete, True, label="Prefabs Online search")

    def _safe_search(self, query):
        try:
            return search_items(query)
        except ValueError as error:
            return error

    # -- Item detail --------------------------------------------------------
    def show_detail(self, row_index):
        self.file_list.clear()
        self.detail = None
        self.download_button.setEnabled(False)
        if not 0 <= row_index < len(self.results):
            return
        identifier = self.results[row_index]["identifier"]
        self.detail_title.setText("Loading item details…")
        self.detail_text.setPlainText("")

        def complete(result):
            if isinstance(result, Exception):
                self.detail_title.setText("Could not load this item.")
                self.detail_text.setPlainText(str(result))
                return
            self.detail = result
            self.detail_title.setText(f"{result['title']}")
            lines = [
                f"Creator: {result['creator']}",
                f"Source: {result['permalink']}",
                f"License: {result['license_label']}",
            ]
            if result["license_status"] == "noncommercial":
                lines.insert(0, "⚠ Non-commercial license — may not fit commercial or monetized use.")
            elif result["license_status"] == "unverified":
                lines.insert(0, "⚠ Rights are unverified. Internet Archive hosts public-domain, "
                                 "openly-licensed, and restricted material side by side — this item "
                                 "is not automatically free to use.")
            self.detail_text.setPlainText("\n".join(lines))
            for entry in result["files"]:
                size = f"{entry['size']/1_048_576:.1f} MB" if entry["size"] else "size unknown"
                item = QListWidgetItem(f"{entry['name']}  ·  {entry['format']}  ·  {size}")
                item.setData(Qt.UserRole, entry)
                self.file_list.addItem(item)
            self.download_button.setEnabled(bool(result["files"]))
            if not result["files"]:
                self.status.setText("This item has no audio files in a supported format.")

        self.studio.job(lambda: self._safe_metadata(identifier), complete, True,
                        label="Prefabs Online item detail")

    def _safe_metadata(self, identifier):
        try:
            return fetch_item_metadata(identifier)
        except ValueError as error:
            return error

    # -- Download -----------------------------------------------------------
    def confirm_download(self):
        if self.detail is None:
            return
        entry = self.file_list.currentItem()
        if entry is None:
            self.status.setText("Select a file to download first.")
            return
        info = entry.data(Qt.UserRole)
        size = f"{info['size']/1_048_576:.1f} MB" if info["size"] else "an unknown size"
        message = (
            f"Download \"{info['name']}\" ({info['format']}, {size})\n"
            f"from \"{self.detail['title']}\" by {self.detail['creator']}?\n\n"
            f"Source: {self.detail['permalink']}\n"
            f"License: {self.detail['license_label']}"
        )
        icon = QMessageBox.Warning if self.detail["license_status"] in ("noncommercial", "unverified") else QMessageBox.Question
        if self.detail["license_status"] == "noncommercial":
            message = "⚠ Non-commercial license — confirm this fits your use before importing.\n\n" + message
        elif self.detail["license_status"] == "unverified":
            message = "⚠ Rights are unverified for this item.\n\n" + message
        box = QMessageBox(icon, "Confirm download", message,
                          QMessageBox.Ok | QMessageBox.Cancel, self)
        if box.exec_() != QMessageBox.Ok:
            return
        self.start_download(info)

    def start_download(self, info):
        identifier = self.detail["identifier"]
        permalink = self.detail["permalink"] + "/" + info["name"]
        for existing in self.records.values():
            if existing.get("source") == permalink:
                self.status.setText("This file is already in your Prefabs library.")
                return
        directory = INDEX.parent / "online"
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / safe_filename(identifier, info["name"])
        if destination.exists():
            stem, suffix = destination.stem, destination.suffix
            n = 2
            while (directory / f"{stem}-{n}{suffix}").exists():
                n += 1
            destination = directory / f"{stem}-{n}{suffix}"

        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.cancel_button.setVisible(True)
        self.download_button.setEnabled(False)
        self.status.setText("Downloading…")

        def work():
            cancel = self.studio.cancel
            report = self.studio._reportJobProgress
            download_item_file(identifier, info["name"], destination, cancel, report)
            media = analyze(destination, cancel=cancel)
            return {
                "path": str(destination), "filename": destination.name,
                "creator": self.detail["creator"],
                "license": self.detail["license_label"],
                "source": permalink, "date": date.today().isoformat(),
                "hash": fingerprint(destination),
                "bpm": media["bpm"], "key": media["key"],
            }

        def complete(result):
            self.progress.setVisible(False)
            self.cancel_button.setVisible(False)
            self.download_button.setEnabled(True)
            if isinstance(result, InterruptedError):
                self.status.setText("Download cancelled.")
                return
            if isinstance(result, Exception):
                self.status.setText(f"{result} — you can try Download again.")
                return
            existing = self.records.get(result["hash"])
            if existing and Path(existing["path"]).is_file():
                self.status.setText("Already in your Prefabs library (same audio, different source).")
                Path(result["path"]).unlink(missing_ok=True)
                return
            self.records[result["hash"]] = result
            INDEX.parent.mkdir(parents=True, exist_ok=True)
            atomic(INDEX, self.records)
            self.status.setText(f"Imported \"{result['filename']}\" into your Prefabs library.")

        self._download_key = self.studio.job(work, complete, True, label="Prefabs Online download")

    def cancel_download(self):
        self.studio.cancelJob(self._download_key)

    def _on_job_progress(self, payload):
        key, text = payload
        if key != self._download_key:
            return
        match = re.search(r"(\d{1,3})%", text)
        if match:
            self.progress.setRange(0, 100)
            self.progress.setValue(int(match.group(1)))
        self.status.setText(text)
