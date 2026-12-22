"""Graphite colors and vector glyphs from the approved V2 design."""
from functools import lru_cache
from PyQt5.QtGui import QColor, QIcon, QPixmap

TOKENS = {
    # Surfaces — warm graphite, not true black (true black reads cheap;
    # a hint of warmth reads like purpose-built hardware).
    "canvas": "#1B1C21",       # timeline / deepest recess
    "panel": "#202127",        # nav rail, top bar, card background
    "panel_alt": "#262730",    # raised rows, alternating table rows
    "raised": "#2E303A",       # hovered/raised controls, header strip
    "border": "#383A44",
    "border_soft": "#2A2B32",
    # Text
    "text": "#EDEDF2",
    "text_dim": "#9497A6",
    "text_disabled": "#5C5E68",
    # Accent — drawn directly from the shipped logo
    "blue": "#3D6BFF",         # primary action, one per screen (was violet)
    "plum": "#9A6DB0",         # "current / selected / playing" accent (was teal)
    "amber": "#E3A53D",        # caution / cache / attention
    "danger": "#E2615F",
    "good": "#5FBF7A",
    "track_colors": ["#3D6BFF", "#9A6DB0", "#E3A53D", "#4FB6C9", "#E2615F", "#7FCB8F"],
    # Type
    "font_ui": "DejaVu Sans",
    "font_mono": "DejaVu Sans Mono",
    "size_body": 9.5,
    "size_small": 8,
    "size_h1": 13,
    "size_h2": 10,
    "space_xs": 4,
    "space_sm": 8,
    "space_md": 14,
    "space_lg": 22,
    "radius": 5,
    "radius_sm": 3,
}

_ICONS = {
    "studio": '<path d="M3 18V6M8 18V9M13 18V4M18 18V11" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "beatlab": ''.join(
        f'<rect x="{x}" y="{y}" width="4" height="4" rx="1" fill="{{c}}"/>'
        for y in (3, 10, 17) for x in (3, 10, 17)
    ),
    "beatalign": '<path d="M2 8c4 0 4-4 8-4s4 4 8 4M2 16c4 0 4 4 8 4s4-4 8-4" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/>',
    "library": '<rect x="3" y="5" width="18" height="4" rx="1" fill="{c}"/><rect x="3" y="11" width="18" height="4" rx="1" fill="{c}" opacity=".6"/><rect x="3" y="17" width="12" height="4" rx="1" fill="{c}" opacity=".35"/>',
    "downloads": '<path d="M12 3v12m0 0l-5-5m5 5l5-5" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/><path d="M4 19h16" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "visualizer": '<circle cx="12" cy="12" r="9" stroke="{c}" stroke-width="2" fill="none"/><circle cx="12" cy="12" r="4.5" stroke="{c}" stroke-width="2" fill="none"/>',
    "extensions": '<path d="M9 3h4v3a2 2 0 104 0V3h4v4h-3a2 2 0 100 4h3v4h-4v-3a2 2 0 10-4 0v3H9v-4H6a2 2 0 110-4h3V3z" fill="{c}"/>',
    "settings": '<circle cx="12" cy="12" r="3" stroke="{c}" stroke-width="2" fill="none"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "play": '<path d="M6 4l14 8-14 8z" fill="{c}"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="1.5" fill="{c}"/>',
    "loop": '<path d="M4 9a8 8 0 0114-5M20 15a8 8 0 01-14 5" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M18 2v5h-5M6 22v-5h5" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "metronome": '<path d="M8 20l4-15 4 15z" stroke="{c}" stroke-width="2" fill="none" stroke-linejoin="round"/><circle cx="12" cy="13" r="1.3" fill="{c}"/>',
    "undo": '<path d="M7 7H3v4" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/><path d="M3 7c3-3 9-4 13 0a7 7 0 01-1 10" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/>',
    "redo": '<path d="M17 7h4v4" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/><path d="M21 7c-3-3-9-4-13 0a7 7 0 001 10" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/>',
    "split": '<path d="M5 5l14 14M19 5L5 19" stroke="{c}" stroke-width="2" stroke-linecap="round"/><circle cx="5" cy="5" r="2.2" fill="{c}"/><circle cx="19" cy="19" r="2.2" fill="{c}"/>',
    "import": '<path d="M12 15V3m0 12l-5-5m5 5l5-5" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/><rect x="4" y="17" width="16" height="4" rx="1" stroke="{c}" stroke-width="1.6" fill="none"/>',
    "export": '<path d="M12 3v12m0-12l-5 5m5-5l5 5" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/><rect x="4" y="17" width="16" height="4" rx="1" stroke="{c}" stroke-width="1.6" fill="none"/>',
    "save": '<rect x="4" y="4" width="16" height="16" rx="1.5" stroke="{c}" stroke-width="1.8" fill="none"/><rect x="7" y="4" width="8" height="5" fill="{c}"/><rect x="7" y="14" width="10" height="4" stroke="{c}" stroke-width="1.4" fill="none"/>',
    "search": '<circle cx="10" cy="10" r="6" stroke="{c}" stroke-width="2" fill="none"/><path d="M15 15l5 5" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "caution": '<path d="M12 3l10 18H2z" stroke="{c}" stroke-width="2" fill="none" stroke-linejoin="round"/><path d="M12 10v4" stroke="{c}" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="17" r="1.1" fill="{c}"/>',
    "check": '<path d="M4 13l5 5L20 6" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "chevron": '<path d="M9 6l6 6-6 6" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "mute": '<path d="M5 9v6h4l5 4V5l-5 4z" fill="{c}"/><path d="M17 9l5 6M22 9l-5 6" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "solo": '<circle cx="12" cy="12" r="8" stroke="{c}" stroke-width="2" fill="none"/><text x="12" y="16" font-size="9" fill="{c}" text-anchor="middle">S</text>',
    "zoom_in": '<circle cx="10" cy="10" r="6" stroke="{c}" stroke-width="2" fill="none"/><path d="M15 15l5 5M10 7v6M7 10h6" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "zoom_out": '<circle cx="10" cy="10" r="6" stroke="{c}" stroke-width="2" fill="none"/><path d="M15 15l5 5M7 10h6" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "drag": '<circle cx="9" cy="6" r="1.4" fill="{c}"/><circle cx="15" cy="6" r="1.4" fill="{c}"/><circle cx="9" cy="12" r="1.4" fill="{c}"/><circle cx="15" cy="12" r="1.4" fill="{c}"/><circle cx="9" cy="18" r="1.4" fill="{c}"/><circle cx="15" cy="18" r="1.4" fill="{c}"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3" fill="{c}"/><path d="M5 11a7 7 0 0014 0M12 18v4M8 22h8" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/>',
}

@lru_cache(maxsize=128)
def icon(name, color=None, size=40):
    color = QColor(color or TOKENS["text"])
    if name not in _ICONS or not color.isValid():
        raise ValueError("Unknown icon or invalid icon color.")
    size = max(8, min(128, int(size)))
    body = _ICONS[name].format(c=color.name())
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24">{body}</svg>'
    pixels = QPixmap()
    pixels.loadFromData(svg.encode(), "SVG")
    return QIcon(pixels)
