"""Compare Python and C++ beat geometry including the ctypes and Qt object costs."""
import argparse
from ctypes import CDLL, POINTER, c_double, c_int
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from PyQt5.QtCore import QLine

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("library", type=Path)
args = parser.parse_args()
kernel = CDLL(str(args.library.resolve())).beat_ticks
kernel.argtypes = [c_double] * 4 + [POINTER(c_int), c_int]
kernel.restype = c_int
pixels = (c_int * 512)()
work = [(index * .37, index * .37 + 16, .5, 16.464) for index in range(40)]
work += [(index * .37, index * .37 + .8, .5, 16.464) for index in range(40)]


def baseline(first, limit, step, zoom):
    lines = []
    while first < limit:
        x = int(142 + first * zoom)
        lines.append(QLine(x, 90, x, 84))
        first += step
    return lines


def native(first, limit, step, zoom):
    count = kernel(first, limit, step, zoom, pixels, len(pixels))
    return [QLine(x, 90, x, 84) for x in pixels[:count]]


for clip in work:
    assert baseline(*clip) == native(*clip)

samples = {"python": [], "cpp_with_bridge": []}
for trial in range(50):
    methods = [("python", baseline), ("cpp_with_bridge", native)]
    if trial % 2:
        methods.reverse()
    for name, method in methods:
        start = perf_counter()
        for clip in work:
            method(*clip)
        samples[name].append((perf_counter()-start)*1000)
print(json.dumps({name: {"median_ms": round(median(times), 3),
                         "p95_ms": round(sorted(times)[47], 3)}
                  for name, times in samples.items()}, indent=2))
