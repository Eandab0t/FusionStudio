# Native performance investigation

## Surface evidence

The supplied five-minute Surface Pro 7 Battery Eco run captured 67 clips at peak, with up to 48 visible at p95. Paint p95 was 14.318 ms, waveform drawing p95 was 0.286 ms per call, and the tile hit rate was 99.4%. Scroll input to paint was 10.097 ms at p95 with a 141.915 ms maximum. Qt's event loop had a 116.956 ms maximum delay. One underrun occurred across 7,759 queue pumps. Mean CPU frequency was 1,662 MHz. In one sample two workers used 218% of one logical core and a sensor measured 92 °C. Throttle counters stayed flat. The data aggregates UI timings, so the worker spike cannot be assigned as the cause of a particular stall. A separate 60-second Battery Eco run measured 27.232 ms paint p95. Workloads differed.

A matched charger trace was unavailable. Run the existing Diagnostics feature on the same project at the same zoom, scale and Eco setting, first with playback and jobs stopped, then as a separate playback test. Use the same input sequence on battery and AC. Record at least one five-minute run per power state for sustainable frequency, battery watts where exposed, thermal counter deltas and audio stability.

## Development workstation benchmark

Debian offscreen Qt, 1280×720, Eco enabled, 67 overlapping synthetic clips across four lanes, warm cache. CPU is a VM-class Intel Xeon Platinum 8573C and the tests use dummy SDL. Full and split-region repaint workloads repeat 120 times each. Results below use the same fixture before and after. These are development measurements, with host scheduling variation.

| Workload | Before median / p95 | After median / p95 |
|---|---:|---:|
| Full timeline repaint | 33.914 / 67.060 ms | 16.962 / 28.115 ms |
| Two narrow cursor strips | 0.684 / 1.004 ms | 0.655 / 0.856 ms |

The baseline profile attributed 0.663 s of 1.619 s across 40 full paints to Qt's native drawLines calls in waveform drawing. Drawing each warm geometry tile still rasterized all its lines. The patch rasterizes each tile once per geometry, color and device scale, then blits it. Tile count falls as device pixel scale increases to bound memory. It also skips undamaged clips and batches visible beat markers and grid segments. This targets full timeline repaints. Narrow-strip timing differences are small.

The existing two-track playback probe on the same VM measured 154.4 MB peak process-tree RSS both before and after. CPU was 11.32% and 10.73% of one logical core, with zero queue underruns in both five-second windows. Seek dispatch took 1.80 ms and 2.93 ms respectively, excluding audio device latency. These are single runs and do not establish a playback improvement or regression. Playback and DSP are unchanged.

## C++ prototype and decision

The beat-marker loop is a confirmed Python-to-Qt hot path. The C++17 prototype moves its arithmetic into a compiled kernel. The benchmark includes ctypes dispatch and rebuilding the same Qt line objects, with exact equality checked on each fixture. Python took 0.752 ms median and 1.226 ms p95 per batch. C++ through the bridge took 0.793 ms and 1.260 ms. This does not justify integrating the prototype.

A hybrid already exists. Python manages the Qt workspace and projects, while Qt rasterizes and FFmpeg, native filters and SDL handle processing and output. A larger compiled renderer could avoid Qt object allocation across the language boundary, but waveform tile reuse makes that a lower priority. A new C++ audio engine needs evidence that existing native processing or audio queue scheduling misses real deadlines. The observed worker burst needs a timeline-aligned trace before changing scheduling or disk behavior. There is no project format, extension ABI, production dependency or packaging change from the prototype. Its plain C ABI can be built on other platforms. Linux remains the measured target. Repository GPL terms apply.

## Reproduce

Run the paint benchmark with PYTHONPATH set to each checkout. Use an isolated settings directory if you have a custom local profile.

    QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy PYTHONPATH=. /usr/bin/python3 experiments/bench_timeline_paint.py
    g++ -std=c++17 -O3 -shared -fPIC experiments/beat_ticks.cpp -o /tmp/fusion-beat-ticks.so
    /usr/bin/python3 experiments/bench_beat_ticks.py /tmp/fusion-beat-ticks.so

Real-device CPU and memory differences, physical output latency, battery consumption and sustained thermal performance of the patch remain to be measured on the Surface. The dummy audio backend cannot establish acoustic latency. Normal playback and project compatibility are covered by the existing suite.
