"""Measure Qt resize and stylesheet application on a warm editor."""
from statistics import median
from time import perf_counter
from fusion import Studio, app

a = app()
w = Studio()
w.show()
a.processEvents()
for label in ("resize", "theme"):
    samples = []
    for i in range(40):
        start = perf_counter()
        if label == "resize":
            w.resize(1280 + (i % 2)*86, 720 + (i % 2)*48)
        else:
            w.prefs.setValue("accent", "#A38BFF" if i % 2 else "#48C3B2")
            w.applyAppearance()
        a.processEvents()
        samples.append(1000 * (perf_counter() - start))
    print(label, round(median(samples[5:]), 3))
w.close()
