"""Offscreen warm timeline benchmark. Run with PYTHONPATH pointing to the checkout under test."""
import cProfile
import pstats
from statistics import median
import time

from PyQt5.QtGui import QRegion
from fusion import Studio, app, clip
a=app(); w=Studio(); w.resize(1280,720); w.show()
m=dict(path="/fixture.wav",duration=20,bpm=120,key="C",offset=0,title="Fixture",artist="",confidence=.9,peaks=[.4]*500)
w.media[m["path"]]=m
w.d["files"]=[m["path"]]
w.d["clips"]=[clip(m,i%4,i//4*5) for i in range(67)]
w.tl.zoom=16.464
w.ecoToggle.setChecked(True)
w.refresh()
a.processEvents()
for key,region in [('full',QRegion(0,0,1120,487)),('strips',QRegion(160,0,7,487).united(QRegion(1080,0,7,487)))]:
 t=[]
 for _ in range(120):
  start=time.perf_counter()
  w.tl.repaint(region)
  t.append((time.perf_counter()-start)*1000)
 print(key, round(median(t[10:]),3),round(sorted(t[10:])[104],3))
 pr=cProfile.Profile()
 pr.enable()
 for _ in range(40): w.tl.repaint(region)
 pr.disable()
 pstats.Stats(pr).sort_stats("cumulative").print_stats(17)
w.dirty=False; w.close()
