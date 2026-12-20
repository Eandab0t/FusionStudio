"""Validated, reference-based Beat Lab song arrangements."""
import copy

from engine import uid

MAX_SONG_BARS = 32
MAX_TRACKS = 8
MAX_BLOCKS = 1024
MAX_RENDER_EVENTS = 16384
TAKE_SLOTS = tuple("ABCDEF")


def take_sources(pattern):
    """Return a snapshot of the six pattern takes, including the active editor."""
    active = pattern.get("active_take", "A")
    takes = copy.deepcopy(pattern.get("takes", {}))
    takes[active] = {"hits": copy.deepcopy(pattern.get("hits", {})),
                     "bars": pattern.get("bars", 1)}
    return takes


def ensure_arrangement(pattern):
    """Add versioned arrangement state lazily, preserving old project behavior."""
    ids = pattern.setdefault("take_ids", {})
    for slot in TAKE_SLOTS:
        if not isinstance(ids.get(slot), str) or not ids[slot]:
            ids[slot] = uid()
    arrangement = pattern.get("song_arrangement")
    if arrangement is None:
        arrangement = {"version": 1, "bars": 16,
                       "tracks": ["Main", "Layer 2", "Layer 3", "FX"],
                       "blocks": [], "loop_start": 0, "loop_end": 16}
        pattern["song_arrangement"] = arrangement
    validate_arrangement(arrangement, ids, pattern.get("id"))
    return arrangement


def validate_arrangement(arrangement, take_ids=None, pattern_id=None):
    if not isinstance(arrangement, dict) or arrangement.get("version") != 1:
        raise ValueError("Unsupported Beat Lab song arrangement.")
    bars, tracks, blocks = (arrangement.get("bars"), arrangement.get("tracks"),
                            arrangement.get("blocks"))
    if type(bars) is not int or not 1 <= bars <= MAX_SONG_BARS:
        raise ValueError(f"Song timeline must contain 1–{MAX_SONG_BARS} bars.")
    if not isinstance(tracks, list) or not 1 <= len(tracks) <= MAX_TRACKS or any(
        not isinstance(name, str) or not name.strip() or len(name) > 64 for name in tracks
    ):
        raise ValueError("Song timeline has invalid tracks.")
    if not isinstance(blocks, list) or len(blocks) > MAX_BLOCKS:
        raise ValueError("Song timeline contains too many blocks.")
    loop_start, loop_end = arrangement.get("loop_start", 0), arrangement.get("loop_end", bars)
    if (type(loop_start) is not int or type(loop_end) is not int or
            not 0 <= loop_start < loop_end <= bars):
        raise ValueError("Song loop range is outside the timeline.")
    seen = set()
    occupied = set()
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("Song timeline contains an invalid block.")
        ident, ref, slot = block.get("id"), block.get("take_id"), block.get("slot")
        track, start, length = block.get("track"), block.get("start_bar"), block.get("length_bars")
        if (not isinstance(ident, str) or not ident or ident in seen or
                not isinstance(ref, str) or not ref or slot not in TAKE_SLOTS or
                (pattern_id is not None and block.get("pattern_id") != pattern_id) or
                type(track) is not int or not 0 <= track < len(tracks) or
                type(start) is not int or type(length) is not int or
                start < 0 or not 1 <= length <= 16 or start + length > bars):
            raise ValueError("Song timeline contains an invalid block reference or range.")
        if take_ids is not None and take_ids.get(slot) != ref:
            raise ValueError(f"Song block refers to missing take {slot}.")
        for column in range(start, start + length):
            key = (track, column)
            if key in occupied:
                raise ValueError("Song blocks cannot overlap on the same track.")
            occupied.add(key)
        seen.add(ident)
    return arrangement


def add_block(pattern, slot, track, start_bar):
    if slot not in TAKE_SLOTS:
        raise ValueError("Choose take A–F.")
    arrangement = ensure_arrangement(pattern)
    takes = take_sources(pattern)
    take = takes.get(slot)
    if not isinstance(take, dict) or not take.get("hits"):
        raise ValueError(f"Take {slot} is empty or missing. Add hits before arranging it.")
    length = take.get("bars")
    if type(length) is not int or not 1 <= length <= 16:
        raise ValueError("A take must be 1–16 bars long.")
    if type(track) is not int or not 0 <= track < len(arrangement["tracks"]):
        raise ValueError("Choose a valid song track.")
    if type(start_bar) is not int or start_bar < 0:
        raise ValueError("Choose a valid start bar.")
    end = start_bar + length
    if end > MAX_SONG_BARS:
        raise ValueError(f"Song timeline cannot exceed {MAX_SONG_BARS} bars.")
    candidate = copy.deepcopy(arrangement)
    if end > candidate["bars"]:
        candidate["bars"] = end
        candidate["loop_end"] = end
    block = {"id": uid(), "pattern_id": pattern.get("id"),
             "take_id": pattern["take_ids"][slot], "slot": slot,
             "track": track, "start_bar": start_bar, "length_bars": length}
    candidate["blocks"].append(block)
    validate_arrangement(candidate, pattern["take_ids"], pattern.get("id"))
    pattern["song_arrangement"] = candidate
    return block


def expand_arrangement(pattern):
    """Expand linked takes into the existing offline renderer's event format."""
    arrangement = validate_arrangement(pattern.get("song_arrangement"), pattern.get("take_ids"), pattern.get("id"))
    sources = take_sources(pattern)
    width = {"4/4": 16, "3/4": 12, "6/8": 12}.get(pattern.get("meter", "4/4"))
    if width is None:
        raise ValueError("Unsupported time signature in song arrangement.")
    lanes, hits, lane_map = [], {}, {}
    for block in arrangement["blocks"]:
        slot = block["slot"]
        take = sources.get(slot)
        if not isinstance(take, dict) or not take.get("hits"):
            raise ValueError(f"Song block for take {slot} is empty or missing.")
        take_bars = take.get("bars")
        if type(take_bars) is not int or not 1 <= take_bars <= 16:
            raise ValueError(f"Take {slot} must be between 1 and 16 bars.")
        if len(take.get("hits", {})) > MAX_RENDER_EVENTS:
            raise ValueError("Take contains too many events to render safely.")
        source_lanes = pattern.get("lanes", [])
        key_base = (block["track"], slot)
        if key_base not in lane_map:
            lane_map[key_base] = []
            for lane in source_lanes:
                lane_map[key_base].append(len(lanes))
                lanes.append(copy.deepcopy(lane))
        lane_indices = lane_map[key_base]
        source_steps = take_bars * width
        target_steps = block["length_bars"] * width
        for key, hit in take["hits"].items():
            source_lane, source_step = map(int, key.split(":"))
            if not 0 <= source_lane < len(lane_indices) or not 0 <= source_step < source_steps:
                raise ValueError(f"Take {slot} contains an event outside its pattern.")
            for offset in range(0, target_steps, source_steps):
                step = block["start_bar"] * width + offset + source_step
                if step >= (block["start_bar"] * width + target_steps):
                    continue
                new_key = f"{lane_indices[source_lane]}:{step}"
                if new_key in hits:
                    raise ValueError("Two song blocks create a conflicting event.")
                hits[new_key] = copy.deepcopy(hit)
    if len(lanes) > 48 or len(hits) > MAX_RENDER_EVENTS:
        raise ValueError("Song arrangement exceeds safe render limits.")
    return {**copy.deepcopy(pattern), "bars": arrangement["bars"],
            "lanes": lanes or copy.deepcopy(pattern.get("lanes", [])), "hits": hits}


def set_loop(arrangement, start, end):
    arrangement["loop_start"], arrangement["loop_end"] = int(start), int(end)
    validate_arrangement(arrangement)
