"""Small modeless view of editor background jobs."""
from PyQt5.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QWidget


class JobsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Fusion Studio · Jobs")
        self.setObjectName("jobsDialog")
        self.resize(520, 300)
        self.rows = {}
        self.layout_rows = QVBoxLayout(self)
        self.layout_rows.addWidget(QLabel("Background work continues while you edit and play."))
        self.empty = QLabel("No recent jobs.")
        self.layout_rows.addWidget(self.empty)
        self.layout_rows.addStretch(1)

    def sync(self, records, cancel):
        visible = set(records)
        for key in list(self.rows):
            if key not in visible:
                self.rows.pop(key)["widget"].deleteLater()
        for key, record in records.items():
            row = self.rows.get(key)
            if row is None:
                widget = QWidget(self)
                layout = QHBoxLayout(widget)
                layout.setContentsMargins(0, 2, 0, 2)
                name = QLabel()
                detail = QLabel()
                detail.setMinimumWidth(130)
                bar = QProgressBar()
                bar.setRange(0, 100)
                stop = QPushButton("Cancel")
                stop.setObjectName("cancelJob-" + str(key))
                stop.clicked.connect(lambda checked=False, job_key=key: cancel(job_key))
                layout.addWidget(name, 2)
                layout.addWidget(bar, 2)
                layout.addWidget(detail, 2)
                layout.addWidget(stop)
                row = self.rows[key] = {"widget": widget, "name": name, "detail": detail,
                                        "bar": bar, "cancel": stop}
                self.layout_rows.insertWidget(self.layout_rows.count() - 1, widget)
            row["name"].setText(record["label"])
            row["detail"].setText(record.get("detail", record["status"]))
            progress = record.get("progress")
            row["bar"].setRange(0, 0) if progress is None and record["status"] == "Running" else row["bar"].setRange(0, 100)
            if progress is not None:
                row["bar"].setValue(progress)
            row["cancel"].setVisible(record["status"] in ("Queued", "Running") and record["cancellable"])
            row["cancel"].setEnabled(record["status"] != "Cancelling")
        self.empty.setVisible(not records)
