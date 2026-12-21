# Reading a Fusion Studio diagnostic

1. Record Battery idle, then Battery timeline editing and Battery playback on the project that lags.
2. Keep zoom, power profile, screen scale and actions consistent for Charger timeline editing and Charger playback.
3. Repeat the lagging battery scenario with Eco enabled. Mark the run Battery Eco mode.
4. Compare the reports with the README command. Keep the ZIP bundles if you need the individual samples and application counters.

Check whether the reported power sources match the scenarios. A missing power sensor is different from a known battery or charger state. A frequency difference between comparable runs can motivate another controlled test. Thermal counters are cumulative, so check their change within a run rather than treating a nonzero total as an event during the test.

The event-loop p95 shows whether Qt was late delivering its 100 ms heartbeat. Compare it with timeline paint p95 and waveform render durations. Compare cache misses with hits and the visible clip counts with the project total. High drag-handler time with low paint time points the investigation toward edit handling. Zero underruns during a playback sample with low queue time is useful evidence, but a short recording can miss intermittent glitches.

The probe keeps up to 20,000 recent observations per timing series. Paint frequency is calculated from short paint-to-paint intervals paired with user scroll or drag activity. Project load UI time covers reading and opening the project. Project-load-with-analysis is recorded when the async media import finishes. Save time covers the actual write. Analysis cache and waveform tile counters cover the corresponding app operations, not OS page cache activity. Background worker count combines active media jobs and the active editor job. Reports do not include raw third-party logs.

The development test uses offscreen Qt and dummy SDL. It verifies collection, timing hooks and bundle privacy. Physical Surface Pro 7 battery behavior requires recordings from that machine.
