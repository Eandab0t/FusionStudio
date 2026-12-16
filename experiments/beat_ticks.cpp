// SPDX-License-Identifier: GPL-3.0-only
// Experimental geometry kernel. Qt still owns the actual rasterization.
extern "C" int beat_ticks(double first, double limit, double step, double zoom,
                          int *pixels, int capacity) {
    int count = 0;
    for (double position = first; position < limit && count < capacity; position += step) {
        pixels[count++] = static_cast<int>(142 + position * zoom);
    }
    return count;
}
