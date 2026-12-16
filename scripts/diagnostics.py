#!/usr/bin/env python3
"""Opt-in Linux diagnostics shared by the terminal and Fusion Studio."""
import argparse
import io
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict, deque
from zipfile import ZipFile, ZIP_DEFLATED

PROC, SYS = Path("/proc"), Path("/sys")
DURATIONS = (30, 60, 120, 300)
SCENARIOS = (
    "Battery idle", "Battery timeline editing", "Battery playback",
    "Charger timeline editing", "Charger playback", "Battery Eco mode", "Custom test",
)
VERSION = "0.1.0~alpha4"


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def number(path):
    try:
        return int(read(path))
    except (TypeError, ValueError):
        return None


def mean(values):
    values = [x for x in values if x is not None]
    return round(statistics.mean(values), 2) if values else None


def allowed(value, pattern):
    return value if value and re.fullmatch(pattern, value) else None


def build_revision():
    root = Path(__file__).resolve().parent.parent
    revision = read(root / "build-revision")
    if not revision and (root / ".git").exists():
        try:
            revision = subprocess.check_output(
                ["git", "-C", str(root), "rev-parse", "HEAD"], text=True,
                stderr=subprocess.DEVNULL, timeout=2,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return allowed(revision, r"[0-9a-f]{40}")


def system_info():
    cpu = read(PROC / "cpuinfo") or ""
    model = re.search(r"^model name\s*:\s*(.+)$", cpu, re.M)
    # Optional probe. Keep only the renderer and the direct-rendering flag.
    renderer = direct = accelerated = None
    if shutil.which("glxinfo") and os.environ.get("DISPLAY"):
        try:
            info = subprocess.check_output(["glxinfo", "-B"], text=True,
                                           stderr=subprocess.DEVNULL, timeout=2)
            match = re.search(r"^OpenGL renderer string:\s*(.+)$", info, re.M)
            if match:
                renderer = allowed(match[1], r"[\w ()+.,/@-]{1,160}")
            acceleration = re.search(r"^\s*Accelerated:\s*(yes|no)$", info, re.M | re.I)
            if acceleration:
                accelerated = acceleration[1].lower() == "yes"
            elif renderer and any(x in renderer.lower() for x in ("llvmpipe", "softpipe", "software rasterizer")):
                accelerated = False
            match = re.search(r"^direct rendering:\s*(Yes|No)$", info, re.M)
            if match:
                direct = match[1] == "Yes"
        except (OSError, subprocess.SubprocessError):
            pass
    session = os.environ.get("XDG_SESSION_TYPE")
    if session not in ("x11", "wayland"):
        session = "wayland" if os.environ.get("WAYLAND_DISPLAY") else (
            "x11" if os.environ.get("DISPLAY") else None
        )
    return dict(version=VERSION, git_commit=build_revision(),
                cpu_model=allowed(model[1] if model else None, r"[\w ()+.,/@-]{1,160}"),
                architecture=platform.machine(), logical_cores=os.cpu_count(),
                kernel=allowed(platform.release(), r"[\w.+-]{1,100}"),
                session=session, graphics_renderer=renderer, glx_direct_rendering=direct,
                hardware_acceleration=accelerated)


def power():
    batteries, chargers = [], []
    for supply in (SYS / "class/power_supply").glob("*"):
        kind = read(supply / "type")
        if kind in ("Mains", "USB", "USB_C", "USB_PD", "Wireless"):
            online = number(supply / "online")
            if online is not None:
                chargers.append(bool(online))
        if kind != "Battery" or read(supply / "scope") == "Device":
            continue
        health = None
        for unit in ("energy", "charge"):
            full, design = (number(supply / (unit + suffix))
                            for suffix in ("_full", "_full_design"))
            if full is not None and design and design > 0:
                health = round(100 * full / design, 1)
                break
        watts = number(supply / "power_now")
        if watts is None:
            volts, amps = (number(supply / field) for field in ("voltage_now", "current_now"))
            if volts is not None and amps is not None:
                watts = abs(volts * amps) / 1e6
        batteries.append(dict(charge_pct=number(supply / "capacity"),
                              status=allowed(read(supply / "status"),
                                             r"Charging|Discharging|Full|Not charging|Unknown"),
                              health_pct=health, energy_wh=(energy/1e6 if (energy := number(supply / "energy_now")) is not None else None), watts=round(abs(watts) / 1e6, 2) if watts is not None else None))
    ac = any(chargers) if chargers else None
    if ac is None:
        if any(b["status"] == "Discharging" for b in batteries):
            ac = False
        elif any(b["status"] == "Charging" for b in batteries):
            ac = True
    return dict(ac_online=ac, batteries=batteries)


def package_energy():
    counters = {}
    for path in (SYS / "class/powercap").glob("intel-rapl:*"):
        if ":" in path.name.removeprefix("intel-rapl:") or not (read(path / "name") or "").startswith("package-"):
            continue
        energy = number(path / "energy_uj")
        if energy is not None:
            counters[path.name] = energy, number(path / "max_energy_range_uj")
    return counters


def energy_delta(previous, current):
    if not previous or previous.keys() != current.keys():
        return None
    total = 0
    for name, (value, span) in current.items():
        change = value - previous[name][0]
        if change < 0:
            if not span or previous[name][1] != span:
                return None
            change += span
        if change < 0:
            return None
        total += change
    return round(total / 1e6, 6)


def energy_summary(rows):
    battery_wh = 0.
    battery_s = 0.
    battery_values = []
    for left, right in zip(rows, rows[1:]):
        dt = right["elapsed_s"] - left["elapsed_s"]
        if not 0 < dt <= 5:
            continue
        endpoints = []
        for row in (left, right):
            power_row = row["power"]
            batteries = power_row["batteries"]
            if power_row["ac_online"] is not False or not batteries or any(
                b["status"] != "Discharging" or b["watts"] is None for b in batteries
            ):
                break
            endpoints.append(sum(b["watts"] for b in batteries))
        if len(endpoints) == 2 and len(left["power"]["batteries"]) == len(right["power"]["batteries"]):
            watts = sum(endpoints)/2
            battery_wh += watts*dt/3600
            battery_s += dt
            battery_values.append(watts)
    rapl = [r["rapl_package_j"] for r in rows if r.get("rapl_package_j") is not None]
    return dict(battery_discharge_wh=round(battery_wh, 4) if battery_s else None,
                battery_coverage_s=round(battery_s, 2) if battery_s else None,
                battery_mean_w=round(3600*battery_wh/battery_s, 2) if battery_values else None,
                rapl_package_j=round(sum(rapl), 3) if rapl else None,
                rapl_intervals=len(rapl))


def pressure(kind):
    for line in (read(PROC / "pressure" / kind) or "").splitlines():
        match = re.match(r"some avg10=([0-9.]+)", line)
        if match:
            return float(match[1])
    return None


def system_sample(previous, elapsed):
    cores, cpu = {}, {}
    for line in (read(PROC / "stat") or "").splitlines():
        fields = line.split()
        if not fields or not re.fullmatch(r"cpu\d+", fields[0]):
            continue
        ticks = list(map(int, fields[1:9]))
        if len(ticks) < 5:
            continue
        core = fields[0]
        total, idle = sum(ticks), ticks[3] + ticks[4]
        before = previous.get(core)
        cpu[core] = total, idle
        row = dict(util_pct=None)
        if before and total > before[0]:
            row["util_pct"] = round(100 * (1 - (idle - before[1]) / (total - before[0])), 2)
        freq = SYS / "devices/system/cpu" / core / "cpufreq"
        for label, file in (("mhz", "scaling_cur_freq"), ("min_mhz", "scaling_min_freq"),
                            ("max_mhz", "scaling_max_freq"), ("hardware_max_mhz", "cpuinfo_max_freq")):
            value = number(freq / file)
            row[label] = value / 1000 if value is not None else None
        for label, file in (("governor", "scaling_governor"), ("energy_preference", "energy_performance_preference")):
            row[label] = allowed(read(freq / file), r"[a-z_]{1,40}")
        row["throttle_count"] = number(SYS / "devices/system/cpu" / core / "thermal_throttle/core_throttle_count")
        cores[core] = row
    thermal = []
    sensors = sorted((SYS / "class/thermal").glob("thermal_zone*/temp"))
    sensors += sorted((SYS / "class/hwmon").glob("hwmon*/temp*_input"))
    for path in sensors[:64]:
        temp = number(path)
        if temp is not None and -100000 < temp < 180000:
            thermal.append(round(temp / 1000, 2))
    mem = {name: int(value) / 1024 for name, value in
           re.findall(r"^(MemTotal|MemAvailable|SwapTotal|SwapFree):\s+(\d+)", read(PROC / "meminfo") or "", re.M)}
    disks = set()
    for line in (read(PROC / "diskstats") or "").splitlines():
        columns = line.split()
        if len(columns) >= 14 and re.fullmatch(r"(?:sd[a-z]+|nvme\d+n\d+|mmcblk\d+|vd[a-z]+)", columns[2]):
            disks.add((columns[2], int(columns[12])))
    old_disks = dict(previous.get("disks", ()))
    activity = [min(100, max(0, (busy - old_disks[name]) / (elapsed * 10)))
                for name, busy in disks if name in old_disks and elapsed > 0]
    try:
        free = round(shutil.disk_usage(Path.home()).free / (1024 ** 3), 2)
    except OSError:
        free = None
    return dict(cores=cores, temperatures_c=thermal or None, power=power(),
                ram_used_mib=round(mem["MemTotal"] - mem["MemAvailable"], 2)
                if "MemTotal" in mem and "MemAvailable" in mem else None,
                swap_used_mib=round(mem["SwapTotal"] - mem["SwapFree"], 2)
                if "SwapTotal" in mem and "SwapFree" in mem else None,
                memory_pressure_pct=pressure("memory"), io_pressure_pct=pressure("io"),
                busiest_disk_pct=round(max(activity), 2) if activity else None,
                free_storage_gib=free), {**cpu, "disks": disks}


def is_studio(pid):
    argv = (read(PROC / str(pid) / "cmdline") or "").split("\0")
    executable = Path(argv[0]).name
    return executable == "fusion-studio" or (
        executable.startswith("python") and any(Path(arg).name == "fusion.py"
                                               for arg in argv[1:5] if "\n" not in arg)
    )


def find_studio():
    for entry in PROC.iterdir():
        if entry.name.isdecimal() and is_studio(entry.name):
            return int(entry.name)
    return None


def process_sample(pid, previous, elapsed):
    pending = [pid] if pid else []
    current, stats, visited = {}, {"app": [], "workers": []}, set()
    ticks = os.sysconf("SC_CLK_TCK")
    pages = os.sysconf("SC_PAGE_SIZE")
    while pending:
        process = pending.pop()
        if process in visited:
            continue
        visited.add(process)
        root = PROC / str(process)
        raw = read(root / "stat")
        if not raw:
            continue
        try:
            fields = raw.rsplit(")", 1)[1].split()
            identity = process, int(fields[19])
            cpu = int(fields[11]) + int(fields[12])
            rss = int(fields[21]) * pages / (1024 ** 2)
        except (IndexError, ValueError):
            continue
        current[identity] = cpu
        usage = 100 * (cpu - previous[identity]) / ticks / elapsed if elapsed > 0 and identity in previous else None
        stats["app" if process == pid else "workers"].append((rss, usage))
        for task in (root / "task").glob("*"):
            pending.extend(int(x) for x in (read(task / "children") or "").split() if x.isdecimal())
    result = {}
    for name, values in stats.items():
        utilization = [cpu for _, cpu in values if cpu is not None]
        result[name] = dict(count=len(values), rss_mib=round(sum(x[0] for x in values), 2) if values else None,
                            cpu_pct=round(sum(utilization), 2) if utilization else None)
    return result, current


class Recorder:
    def __init__(self, seconds, scenario, pid=None):
        self.seconds, self.scenario, self.pid = seconds, scenario, pid
        self.stop = threading.Event()
        self.start = time.monotonic()
        self.samples = []
        self.system = {}
        self.series = defaultdict(lambda: deque(maxlen=20000))
        self.counts = defaultdict(int)
        self.settings = {}
        self.timeline = defaultdict(dict)
        self.task_events = deque(maxlen=2000)
        self.counter_lock = threading.Lock()
        self.last_paint = None
        self.last_input = None
        self.thread = threading.Thread(target=self.collect, daemon=True)

    def collect(self):
        self.system = system_info()
        previous, processes = {}, {}
        rapl = {}
        last = time.monotonic()
        while not self.stop.is_set() and last - self.start < self.seconds:
            now = time.monotonic()
            row, previous = system_sample(previous, now - last)
            row["processes"], processes = process_sample(self.pid or find_studio(), processes, now - last)
            row["elapsed_s"] = round(now - self.start, 3)
            current = package_energy()
            row["rapl_package_j"] = energy_delta(rapl, current)
            rapl = current
            self.samples.append(row)
            last = now
            self.stop.wait(min(1, max(0, self.seconds - (now - self.start))))

    def add(self, key, value):
        self.series[key].append(value)
        if key in ("timeline_paint_ms", "event_loop_delay_ms", "scroll_input_to_paint_ms",
                   "drag_input_to_paint_ms", "audio_pump_ms"):
            bucket = self.timeline[int(time.monotonic()-self.start)]
            entry = bucket.setdefault(key, [0, 0., 0.])
            entry[0] += 1
            entry[1] += value
            entry[2] = max(entry[2], value)

    def task(self, kind, state):
        with self.counter_lock:
            self.task_events.append(dict(elapsed_s=round(time.monotonic()-self.start, 3),
                                         kind=kind, state=state))

    def count(self, key, amount=1):
        with self.counter_lock:
            self.counts[key] += amount

    def report(self):
        self.stop.set()
        stats = {}
        for name, series in self.series.items():
            values = sorted(series)
            stats[name] = dict(count=len(values), mean=mean(values),
                               median=round(statistics.median(values), 3),
                               p95=round(values[math.ceil(len(values)*.95)-1], 3),
                               p99=round(values[math.ceil(len(values)*.99)-1], 3),
                               max=round(values[-1], 3))
        with self.counter_lock:
            counts = dict(self.counts)
            tasks = list(self.task_events)
        return {"system": self.system, "performance": dict(
            scenario=self.scenario, elapsed_s=round(time.monotonic()-self.start, 2),
            samples=list(self.samples), application=stats, events=counts,
            settings=self.settings, tasks=tasks, energy=energy_summary(self.samples),
            application_seconds=[dict(second=second, metrics={
                key: dict(count=count, mean=round(total/count, 3), max=round(peak, 3))
                for key, (count, total, peak) in metrics.items()
            }) for second, metrics in sorted(self.timeline.items())],
        )}


def overview(report):
    perf = report["performance"]
    samples = perf["samples"]
    app = perf["application"]
    modes = {row["power"]["ac_online"] for row in samples}
    temperature = [max(row["temperatures_c"]) for row in samples if row["temperatures_c"]]
    frequencies = [mean([c["mhz"] for c in row["cores"].values()]) for row in samples]
    memory = [sum(p["rss_mib"] or 0 for p in row["processes"].values())
              for row in samples if row["processes"]["app"]["count"]]
    return dict(power="Mixed" if True in modes and False in modes else
                "Charger" if True in modes else "Battery" if False in modes else None,
                mhz=mean(frequencies), temp=max(temperature, default=None),
                ram=max(memory, default=None),
                loop=app.get("event_loop_delay_ms", {}).get("p95"),
                paint=app.get("timeline_paint_ms", {}).get("p95"),
                paint_p99=app.get("timeline_paint_ms", {}).get("p99"),
                watts=perf.get("energy", {}).get("battery_mean_w"),
                watt_hours=perf.get("energy", {}).get("battery_discharge_wh"),
                package_j=perf.get("energy", {}).get("rapl_package_j"),
                fps=perf["settings"].get("interaction_paint_fps"),
                underruns=perf["events"].get("audio_underruns")
                if perf["events"].get("audio_pumps") else None)


def shown(value):
    return "Unavailable" if value is None else str(value)


def summary(report):
    perf, system = report["performance"], report["system"]
    data = overview(report)
    rows = perf["samples"]
    if rows:
        last = rows[-1]
        extra = dict(ram_used_mib=last["ram_used_mib"], swap_used_mib=last["swap_used_mib"],
                     memory_pressure_pct=last["memory_pressure_pct"], io_pressure_pct=last["io_pressure_pct"],
                     free_storage_gib=last["free_storage_gib"], busiest_disk_pct=last["busiest_disk_pct"])
    else:
        extra = {}
    lines = ["# Fusion Studio performance diagnostics", "",
             f"Scenario **{perf['scenario']}**",
             f"Build {shown(system.get('version'))} ({shown(system.get('git_commit'))})",
             f"Recorded {perf['elapsed_s']} seconds", "",
             "| Metric | Measured value |", "|---|---:|"]
    labels = {"power":"Power source", "mhz":"Mean CPU MHz", "temp":"Maximum sensor °C",
              "ram":"Peak app and worker RSS MiB", "loop":"Event-loop delay p95 ms",
              "paint":"Timeline paint p95 ms", "paint_p99":"Timeline paint p99 ms",
              "watts":"Battery discharge W", "watt_hours":"Battery discharge Wh",
              "package_j":"RAPL package J", "fps":"Interaction timeline paints per second",
              "underruns":"Audio underruns"}
    lines += [f"| {labels[key]} | {shown(value)} |" for key, value in data.items()]
    lines += [f"| {label.replace('_', ' ')} | {shown(value)} |"
              for label, value in perf.get("energy", {}).items()
              if label in {"battery_coverage_s", "rapl_intervals"}]
    lines += [f"| {label.replace('_', ' ')} | {shown(value)} |" for label, value in extra.items()]
    lines += ["", "Unavailable fields have no measurement. Similar workloads help put differences in context."]
    return "\n".join(lines) + "\n"


def write_bundle(path, report):
    with ZipFile(path, "x", ZIP_DEFLATED) as archive:
        for key in ("system", "performance"):
            archive.writestr(key + ".json", json.dumps(report[key], indent=2))
        archive.writestr("summary.md", summary(report))
        archive.writestr("application.log", "\n".join(
            f"{event} {count}" for event, count in sorted(report["performance"]["events"].items())
        ) + "\n")


def load_report(path):
    if path.suffix == ".zip":
        with ZipFile(path) as archive:
            return {key: json.loads(archive.read(key + ".json")) for key in ("system", "performance")}
    return json.loads(path.read_text())


def compare(paths):
    print("| Scenario | Power | CPU MHz | Temp °C | RSS MiB | UI p95 ms | Paint p95 ms | Paint p99 ms | Battery W | Battery Wh | RAPL J | Interaction FPS | Underruns |")
    print("|---|---" + "|---:"*11 + "|")
    rows = []
    for path in paths:
        report = load_report(path)
        scenario = report["performance"]["scenario"]
        scenario = scenario if scenario in SCENARIOS else "Custom test"
        values = overview(report)
        rows.append((scenario, values))
        print("| " + " | ".join(map(shown, [scenario, *values.values()])) + " |")
    if len(rows) > 1:
        baseline, initial = rows[0]
        labels = dict(mhz="CPU MHz", temp="temperature °C", ram="RSS MiB", loop="UI p95 ms",
                      paint="paint p95 ms", paint_p99="paint p99 ms", watts="battery W",
                      fps="interaction FPS", underruns="underruns")
        for scenario, values in rows[1:]:
            deltas = [f"{values[key] - initial[key]:+.2f} {label}" for key, label in labels.items()
                      if isinstance(values[key], (int, float)) and isinstance(initial[key], (int, float))]
            if deltas:
                print(f"\n{scenario} vs {baseline} · " + ", ".join(deltas))
    print("\nCompare similar editing actions and layouts. These are measured differences, not causal conclusions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=int, choices=DURATIONS, default=60)
    parser.add_argument("--scenario", choices=SCENARIOS, default="Custom test")
    parser.add_argument("--pid", type=int, help="Explicit Fusion Studio process ID")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--output", type=Path, help="New report file. Use .zip for a diagnostic bundle.")
    parser.add_argument("--compare", type=Path, nargs="+", help="Compare JSON or ZIP diagnostic reports")
    args = parser.parse_args()
    if args.compare:
        compare(args.compare)
        return
    if args.pid is not None and not is_studio(args.pid):
        parser.error("--pid must identify a running Fusion Studio process")
    recorder = Recorder(args.duration, args.scenario, args.pid)
    try:
        recorder.collect()
    except KeyboardInterrupt:
        pass
    report = recorder.report()
    data = json.dumps(report, indent=2) + "\n" if args.format == "json" else summary(report)
    if args.output and args.output.suffix == ".zip":
        write_bundle(args.output, report)
    elif args.output:
        with args.output.open("x") as stream:
            stream.write(data)
    else:
        print(data, end="")


if __name__ == "__main__":
    main()
