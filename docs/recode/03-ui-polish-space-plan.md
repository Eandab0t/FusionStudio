# FusionStudio UI polish and space plan

**Status:** design direction for the recode and for any urgent fixes in the current app, 20 December 2026. This pass changes no UI code and does not touch the in-progress work on #39 or #42.

## Next step and decisions (short)

**Do next**
- Adopt a **console layout with one job per region**: library on the left, timeline in the centre, inspector on the right, transport directly above the timeline, and one top bar for project actions. The exact 1280 × 720 budget is in [section 3](#3-layout-at-1280--720).
- Make **Export mix** the only filled blue action in Studio. Turn Library and Inspector into quiet show/hide toggles with text labels. Replace icon-only or abbreviated actions with **verb + object** labels ("Import audio", "Add clip", "Snap to beat", "Undo").
- Use the existing palette as roles: graphite surfaces, blue for the primary action, plum for current/selected/playing, amber for attention/cache. **Default to Icons + text**; offer Text only and Colour tags. Colour is never the only signal.
- Build the three hubs from #39 as **Settings**, **Performance** and **Extensions**. Extensions is empty on a fresh install; included tools such as Beat Lab, stems and downloadable extras live under **Tools**, not in Extensions.

**Needs Eandab0t's decision**
- Confirm the 64 / 256 / 652 / 300 px regions at 1280 × 720, including two 4 px splitter handles, or prefer a wider library (280 px) for a narrower timeline (628 px).
- Confirm **Icons + text** as the default button mode, with Text only and Colour tags as alternatives (#41).
- Confirm that Beat Lab and the other included optional tools sit under **Tools** instead of the **Extensions** hub (#39/#42).
- Confirm the public name. The rail and title bar in this plan still say "Fusion Studio"; the earlier research records a collision with Blackmagic Design's Fusion Studio.

**Evidence note:** this plan is based on the repository's existing 1280 × 720 captures, the Alpha 8 source and the measurements in issues #27, #29, #30, #37, #39, #41 and #42. The existing captures (`docs/bench/after.png`, `workspace-after.png`, `sample-mode.png`) show the older violet/teal accents, not the final blue/plum/amber tokens. A fresh capture on the cloud VM rendered without a working font configuration, so no new visual claim is made from it. The colour source of truth is `ui_design.py`; the live screenshot check belongs on the Surface.

---

## 1. Why the current UI reads as generated

These are observed problems, not a judgement about effort. They share one cause: every control is given similar weight, so the user has to read the whole screen to find the next step.

| Symptom | What is observed | Effect |
|---|---|---|
| Too many top bars | Two full toolbar rows, then a third row inside the editor, then library buttons. **Library** and **Inspector** are filled blue toggles next to the filled blue **Export** button. **[OBS, source and captures]** | Export no longer looks like the main action. The timeline starts around mid-screen and loses vertical space. |
| Abbreviations and vague verbs | Top bar has icon-only **Edit** and **Mix** menus; **Eco** is a bare checkbox; **Master dB**, **BPM**, **−/+**, **Pulse score**, **Status**, **Height** need interpretation. **Addons**, **Local Prefabs**, **Download Media**, **Separate stems** use four different nouns for optional features. **[OBS, captures; #29]** | Users cannot predict what a control will do from its label. |
| The library table is a spreadsheet | Eight columns in a 220 px pane; the first column is set to 144 px, so most of a song title is cut off. At 1280 px the pane shows only Title and Artist with little context. **[OBS, `fusion.py:869–882`, captures]** | The most useful facts — filename, BPM, key, whether analysis is usable — are hidden while Format and Status take space. |
| The inspector does not fit | At 1280 × 720 and 1366 × 768 the inspector panel is 270 px wide, viewport 258 px, content 267 px, so a horizontal scrollbar appears even when empty. **[OBS, #37]** | The panel looks broken and clips controls at the target size. |
| Everything is a bordered box | Buttons, inputs, lists and panels use similar dark fills and thin borders; spacing varies between 3, 4, 5 and 9 px. Twenty of 28 colour tokens are unused, while `stylesheet()` hardcodes raw colours and substitutes old accents. **[OBS, #30, `fusion.py:3130–3180`]** | No hierarchy: primary, secondary and tertiary controls look alike. |
| Features collide in navigation | Performance sits inside Settings; Add-ons mixes extension switches, downloader installation, worker count and the media queue; Beat Lab, Smart Sync, Visualizer, Prefabs and Media each add rail items. **[OBS, #39]** | Users have three places to look for one preference. The rail grows with optional tools instead of staying stable. |
| Beat Lab ignores the fold | The embedded Beat Lab opens with the full pad/scroller panel expanded; sequencer actions fall below 720 px. **[OBS, #15, #29]** | The most important actions are off-screen on the target tablet. |

The palette and graph-paper timeline are good foundations. Keep them. What changes is **hierarchy, wording and space allocation**.

---

## 2. Direction: a console, not a dashboard

1. **One primary action per screen.** A single filled blue button. In Studio it is **Export mix**; in the Library workspace it is **Add to timeline**; in a dialog it is **Apply** or **Send to timeline**. Everything else is a secondary outlined button, a quiet text/icon control, or a menu item. **[#29]**
2. **Label first, icon second.** Every action that is not a universal transport glyph shows a verb and an object. Icons support the label; they do not replace it. The few icon-only controls (Play/Pause, Stop, Zoom, overflow) have tooltips and accessible names.
3. **One job per region.** Library finds and selects media. Timeline arranges it. Inspector edits the current selection. Transport plays and controls tempo/master. Top bar saves/imports/exports. Nothing in one region repeats another region's job.
4. **The timeline is the hero.** At 1280 × 720 the timeline gets the largest single region and at least 500 px of height. Chrome is capped at 48 px top bar + 44 px edit bar + 56 px transport + 36 px timeline options + 28 px status = **212 px** outside the timeline.
5. **Progressive disclosure.** Basic controls are visible; advanced controls stay in the inspector, menus or dialogs. Optional tools are opened from **Tools**, not added to the rail by default.
6. **State is text + shape + colour.** "Selected", "Playing", "Low confidence", "Missing", "Cached" and "Error" are written or shaped differently as well as coloured. Colour alone never carries meaning. **[#29, #41]**
7. **Calm surfaces.** No gradients, glow, glass, decorative shadows or ambient animation. Use one raised surface for hover/selection, thin borders only where they separate regions, and background steps rather than boxes for grouping. This also keeps repaint cost down on the fanless target. **[ASSUME]**
8. **Touch is a layout, not a global scale-up.** The regular layout uses 32 px controls; the Touchscreen layout uses 44 px minimum targets and 11–12 pt body text. Do not make every desktop control large. **[#29]**

---

## 3. Layout at 1280 × 720

### 3.1 Display context

The Surface Pro 7 display is 2736 × 1824 at 3:2. At the common **200% Windows scaling** the logical desktop is **1368 × 912**. A 1280 × 720 window is therefore a conservative lower bound: it fits with room around it and is the size used by the existing captures and tests. The layout must also be checked at 1366 × 768 and at 1368 × 912. **[OBS/DOC; derived sizing]**

### 3.2 Wireframe (logical pixels)

```text
x=0        64              320                                      980             1280
           |<-- 256 -->|  |<-------------- 652 -------------->|  |<--- 300 --->|
           |  library   | 4|      centre (splitter 4 px)      | 4|  inspector  |
y=0  +------+----------------+------------------------------------------+-----------------+ 0
     |      | Project: Blue Hour Mix           ● Saved                  |                 |
     | Rail | [Import audio] [Undo] [Redo]              [ Export mix ]  |                 | 48
     +------+----------------+------------------------------------------+-----------------+
     |      | Library  256   | [Add clip] [Split] [Duplicate] [Delete] | Inspector  300  |
     | Stu  | [Search…      ] | [Snap to beat] [Snap to bar]            | Selected clip   | 92
     | dio  | Filter: All ▾  |------------------------------------------| ─────────────── |
     |      |----------------| [▶ Play] [■] 00:08.00 / 00:30.00   ▮▮▮  | Name / BPM      | 148
     | Lib  | Title          | Tempo 120.0    Master −3.0 dB            | Timing          |
     | rary | ────────────── |------------------------------------------| Envelope        | 184
     |      | Blue-Hour…     | Snap: Beat ▾ ☐ Loop ☑ Follow Library     | FX              |
     | Perf | 0:24 · 120 · 8A | Inspector  − Fit +                      |                 |
     | orm  | Ready          |------------------------------------------|                 |
     |      | Green Light…   | RULER: 00:00    00:04    00:08    00:12  | [scroll only    |
     | Ext  | 0:31 · 124 · 9B | ════════════════════════════════════════ |  vertically]    |
     |      | Check grid     | Lane 1  ░░░░░▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░  |                 |
     |      | …              | Lane 2        ░░░░░▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░  |                 |
     |      |                | Lane 3  ░░░░▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░  |                 |
     |      | (8 rows;       | Lane 4  ░░░░░░░░░░░▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░  |                 |
     |      |  empty state   | Lane 5  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  |                 |
     |      |  on first use) | Lane 6  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  |                 |
     | Help |                | Lane 7  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  |                 |
     +------+----------------+------------------------------------------+-----------------+ 692
     | Status: Ready · WASAPI · Battery saver off · Audio load 4%                      | 720
     +---------------------------------------------------------------------------------+
```

Not to scale in ASCII; the pixel budget below is the contract.

### 3.3 Pixel budget at 1280 × 720

| Region | Position and size | Contents |
|---|---|---|
| **Navigation rail** | `x=0..64`, full height, 64 px wide | Studio, Library, Performance, Extensions, Settings; Help at the bottom. 64 × 56 px items with a 22 px icon over a 10 pt label. Active item: plum left bar + raised panel; no filled blue. Beat Lab is **not** in the rail unless it is enabled as an optional tool. |
| **Top bar** | `x=64..1280`, `y=0..48`, 1216 × 48 | Left: project name and a small saved/unsaved status. Right: **Import audio**, **Undo**, **Redo**, **Export mix** (the only filled blue button). No Library/Inspector toggles here; they live in the timeline options row. |
| **Library** | `x=64..320`, `y=48..692`, 256 × 644 | Header "Library" + count (44 px), search field (40 px), compact filter/sort row (36 px), list header (28 px), 56 px rows (8 visible), 40 px footer for selection count and "Import audio" on empty. Collapsible to 0; collapsed state leaves a 32 px "Show library" handle on the left edge. |
| **Editor action bar** | `x=324..976`, `y=48..92`, 652 × 44 | Context actions for the selection: **Add clip**, **Split**, **Duplicate**, **Delete**, **Snap to beat**, **Snap to bar**. Disabled with a tooltip when no clip is selected; "Select a clip to edit" replaces dead buttons only in the empty state, not on every project. |
| **Transport** | `x=324..976`, `y=92..148`, 652 × 56 | Play/Pause (44 × 44, dynamic icon and label), Stop, timecode in monospace, output peak meter, **Tempo** spin box, **Master level** spin box. No other controls. |
| **Timeline options** | `x=324..976`, `y=148..184`, 652 × 36 | **Snap: Beat** dropdown (with current value visible), **Loop clip**, **Follow**, **Library** and **Inspector** quiet toggles, zoom out / **Fit** / zoom in. Selection count on the right when space allows. |
| **Timeline canvas** | `x=324..976`, `y=184..692`, 652 × 508 | Ruler 28 px pinned at top, lane headers 112 px pinned left, **68 px lane height** (7 lanes visible, scroll for lanes 8–16), horizontal + vertical scrolling only inside the canvas. Playhead is a 2 px plum line with a small drag handle in the ruler. |
| **Inspector** | `x=980..1280`, `y=48..692`, 300 × 644 | Header "Inspector" + selected clip name (44 px). Body 272 px usable width after the 12 px vertical scrollbar and 8 px padding; vertical scroll only. Sections in order: identity/timing, gain envelope, pitch/tempo, effects. Empty state: "Select a clip to edit it" plus a one-line hint, no disabled form. |
| **Status bar** | `x=0..1280`, `y=692..720`, 1280 × 28 | Current job/status text, audio backend, Battery saver state, Audio load, and a non-blocking **Cancel job** button while a job is active. |

**Total width check:** 64 (rail) + 256 (library) + 4 (splitter) + 652 (centre) + 4 (splitter) + 300 (inspector) = **1280**. The two 4 px splitter handles are explicit hit areas and collapse affordances, not extra hidden borders; use them instead of the current wider splitter chrome. **Total height check:** 48 + 44 + 56 + 36 + 508 + 28 = **720**.

**Why 300 px for the inspector:** issue #37 measured a 267 px minimum content width against a 258 px viewport at a 270 px panel: 270 − 12 px scrollbar = 258 px viewport. A 300 px panel gives 300 − 12 = 288 px viewport, and 288 − 16 px padding = **272 px content**, 5 px more than the widest current row. The horizontal scrollbar disappears without shrinking every button below a comfortable target. Reflow the quick-effects grid to two columns at this width. Do not rely on a horizontal scrollbar as a fallback.

### 3.4 Library pane

- **Primary label is the filename without extension**, with the full original filename in a tooltip/secondary line. Embedded tag title and artist are secondary metadata, not a replacement (#8). Example two-line row:
  - Line 1 (10 pt, bright): `Blue-Hour-Breaks`
  - Line 2 (8.5 pt, dim): `Artist · 0:24 · 120 BPM · 8A` with a small status word only when it is not Ready (`Analyzing…`, `Check grid`, `Missing`).
- **No eight-column spreadsheet inside Studio.** Sorting remains available via a compact "Sort: Name ▾" control in the filter row. The full Library workspace may show optional columns, but it must hide low-value columns first at narrow widths (#27).
- **Row height 56 px**; 8 rows visible at 720 height. Selected row gets the raised panel and a 3 px plum left bar. Playing/previewing row gets a small animated-equals glyph only during playback, with a text label in the row.
- **Empty state:** "No music yet" + **Import audio** + "or drop files onto the timeline". The search field and filter row hide when the library is empty.
- **Double-click adds to timeline; drag places at a time/lane; a visible kebab menu offers Preview, Add at playhead, Relink, Add to Beat Lab.** Do not use a popup button labelled only "Library actions" (the current `QToolButton` wording).

### 3.5 Timeline and inspector behaviour

- **Pinned ruler and lane headers.** Zooming or scrolling must not move them out of view. This is an existing known limit in `STATUS.md`; the recode must not carry it over.
- **Lane header (112 px):** lane number, colour bar, gain in dB, Mute (M) and Solo (S) as labelled text toggles. Show `Lane 1 · 0.0 dB` on two lines; gain is editable by double-click.
- **Clip block:** title line with clip name and BPM badge; waveform; optional gain curve. Selected clip has a 2 px plum outline, white title and visible trim handles. Dragging shows a snap guide and a small label `Beat 17` or `Bar 5`, implementing #44.
- **No horizontal scrollbar in the inspector at any supported size.** Long labels wrap; two-column rows have a minimum width below 130 px; the quick-effects grid uses two columns until the inspector is at least 320 px.
- **Zoom:** label the control **Zoom** with − / Fit / +; display the current grid unit near the snap value (`Snap: Beat · Bar lines every 4`).
- **Empty project:** timeline shows a centred drop zone: "Drop audio here to start a mix" with **Import audio** as a secondary button. Do not auto-zoom an empty timeline (#27).

### 3.6 Other window sizes

| Window | Behaviour |
|---|---|
| **1366 × 768** | Library 256, inspector 300, splitters 8; the extra 86 px goes to the centre (timeline 738 px). Height gets 48 px extra to the timeline canvas. |
| **1368 × 912** (Surface at 200%) | 88 px extra width goes to the centre (timeline 740 px); ~192 px extra height goes to the timeline (about 10 lanes) and list rows. |
| **Below 1180 px** | Library collapses to its 32 px handle by default; inspector stays open if a clip is selected, otherwise collapses to a 32 px "Inspector" handle. Do not shrink below the 267 px content minimum. |
| **Touchscreen layout** | Rail 72 px; controls at least 44 px high; body 11–12 pt; library row 64 px; lane height 80 px; fewer rows visible, not smaller controls. |
| **High contrast** | Text `#FFFFFF`, borders `#AAB1BD`, focus ring 2 px, all state labels remain text. Do not rely on subtle background differences. |

---

## 4. Clear labels and actions

### 4.1 Action rules

- **Primary** (filled blue, one per screen): Export mix; Add to timeline (Library workspace); Apply/Send to timeline (dialogs). White text on `#3D6BFF`.
- **Secondary** (outlined panel): Import audio, Add clip, Split, Duplicate, Snap to beat/bar, Undo, Redo, Play/Pause, Stop, dialog Cancel. Raised surface on hover, border `#383A44`.
- **Quiet** (icon + text or icon-only with tooltip): show/hide panels, zoom, overflow, info, open folder, copy diagnostics.
- **Destructive** (danger text/icon, never the filled blue): Delete clip, Remove extension, Clear cache, Reset layout. Destructive project edits remain undoable where possible; clear-cache/remove ask for confirmation with the exact consequence.
- **Disabled with a reason:** disable only when necessary and set the tooltip to why (`Select a clip first`, `Finish the current job`). Never show a disabled control without context.

### 4.2 Rename table

| Now | Change to | Why |
|---|---|---|
| Top-bar **Edit ▾ / Mix ▾** icon menus | **Edit** / **Mix** with visible text or move those actions into the editor bar/Inspector | Two mystery menus duplicate the menu bar. |
| **Addons…** / **Addons** | **Extensions** (hub) and **Tools** (included optional features) | One concept per name. |
| **Local Prefabs…** | **Samples & loops…** (or **Prefabs** consistently if the brand stays) | "Local Prefabs" is internal jargon; the #27 menu bug also opened the pad-assignment dialog. |
| **Download Media…** | **Download audio…** | Names the object; video/container detail belongs in the dialog. |
| **Separate stems** | **Separate stems…** under **Tools** | It is an optional long-running action, not a primary edit. |
| **Eco** | **Battery saver** (checkbox/switch with a short hint) | Says the benefit. The profile setting lives in Performance. |
| **BPM** (transport) | **Tempo** with unit `BPM` in the field/tooltip | Distinguishes project tempo from a clip's source BPM. |
| **Master dB** | **Master level** with `dB` suffix | Plain words plus unit. |
| **Pulse score** / **Status** columns | Confidence chip (`Beat 0.92`) / status word only when not Ready | Less jargon; explain "Pulse confidence" in a tooltip and the guide. |
| **− / +** zoom | **Zoom out / Fit / Zoom in** | Discoverable and keyboard-focusable. |
| **Play / Pause** | Dynamic **Play** / **Pause** | The label should state the next action. |
| **Height** | **Lane height** | Names what changes. |

### 4.3 Empty, loading and error states

| State | Pattern |
|---|---|
| Empty library | "No music yet" + **Import audio** + "or drop audio on the timeline". |
| No selection | Inspector: "Select a clip to edit it." Timeline: no dead outline. |
| Analyzing | Row shows `Analyzing…` and a small progress bar in the status bar; controls stay usable for loaded tracks. |
| Weak beat estimate | Row chip `Check grid` in amber; Inspector shows "Beat estimate may be off" with **Tap tempo**, **Use cursor**, **Snap to beat**. |
| Missing media | Row and clip show `Missing` in amber; Inspector shows the last known path and **Relink missing…**. The project still plays other lanes. |
| Job running | Status bar shows what is running, percentage when known, **Cancel job**; no modal unless the user must choose. |
| Error | Inline message naming the failed object and one next action (**Retry**, **Relink**, **Open folder**, **Report problem…**). Never only "Failed". |
| Unsaved | Small amber dot next to the project name plus `Unsaved changes`; Save is always reachable. |

---

## 5. Colour, icons and appearance modes

### 5.1 Token roles

The palette in `ui_design.py` is the source of truth. Bind the stylesheet/palette to these tokens; do not hardcode raw colours in widget code (#30). The existing bench captures predate the final palette and show old violet/teal accents; ignore those hues when reviewing colour.

| Token | Value | Role | Do not use for |
|---|---|---|---|
| `canvas` | `#1B1C21` | Deepest surface: timeline canvas, window background | Primary button; text |
| `panel` | `#202127` | Rail, top bar, inspector, library background | Selected row (use `raised`) |
| `panel_alt` | `#262730` | Alternating rows, input fields, secondary chips | Hover state (use `raised`) |
| `raised` | `#2E303A` | Hover, selected row, active nav item, menu hover | Primary button |
| `border` | `#383A44` | Panel and control borders | Focus ring |
| `border_soft` | `#2A2B32` | Dividers inside a panel | Active selection |
| `text` | `#EDEDF2` | Primary text and icons | Disabled text |
| `text_dim` | `#9497A6` | Secondary metadata, units, shortcut hints | Body copy on canvas at small sizes |
| `text_disabled` | `#5C5E68` | Disabled labels | Any text that must be read |
| `blue` | `#3D6BFF` | The one primary action per screen; keyboard focus ring | Selection, playing state, decorative bars, toggles |
| `plum` | `#9A6DB0` | Current/selected/playing: active rail bar, selected clip outline, playhead, selected row bar, loop/play state | Warnings, destructive actions |
| `amber` | `#E3A53D` | Attention: check grid, missing media, unsaved change, cache/usage warnings, low confidence | Primary action, normal selection |
| `danger` | `#E2615F` | Destructive labels/icons after confirmation, error text | Errors that are only informational |
| `good` | `#5FBF7A` | Completed/saved/ready confirmation, peak meter safe zone | Selection |
| `track_colors` | `#3D6BFF`, `#9A6DB0`, `#E3A53D`, `#4FB6C9`, `#E2615F`, `#7FCB8F` | Lane and clip identity; cycle all six and differentiate adjacent lanes by waveform/title, never colour alone | Meaning that is not also labelled |

**Rules**

- Every text/background pair must meet WCAG AA contrast at its font size; `text_dim` is for ≥9 pt on `panel`/`canvas`, never for small body text. Check focus indicators against `panel` and `raised` at 2 px.
- **Blue appears once as a filled control per screen.** If the screen's primary action is disabled, show it disabled; do not promote another button to blue just to fill the gap.
- **Plum is state, amber is attention, danger is destructive.** Do not swap them by screen.
- Use background steps (`canvas` → `panel` → `panel_alt` → `raised`) before adding a border. No shadows, gradients or glow.

### 5.2 Type, spacing and shape

| Property | Rule |
|---|---|
| UI font | Existing `DejaVu Sans` for beta (already packaged); do not add a new font licence in the rewrite without a reason. |
| Monospace | `DejaVu Sans Mono` for timecode, tempo, dB, milliseconds, semitones and bar/beat readouts; tabular alignment so values do not jump. |
| Sizes | Page title 13 pt, section title 10 pt semibold, body 9.5–10 pt, metadata 8.5 pt minimum, touchscreen body 11–12 pt. Do not go below 8.5 pt at 1280 × 720. |
| Weight | Two weights only: regular and semibold. No faux bold or all-caps sentences. |
| Spacing | 4 px base: 4 inside chips, 8 control padding/gap, 12 row gap, 16 section padding, 24 page margin. Replace the mixed 3/5/9/14 px values. |
| Shape | `radius` 5 px for panels, menus and chips; `radius_sm` 3 px for buttons and inputs. Do not mix 2 px hardcoded radii with 5 px tokens. |
| Density | 32 px controls in regular layout; 44 px in Touchscreen. Inspector rows align labels in a 96 px column and values in monospace. |

### 5.3 Icons

- One family, 24 × 24 design grid, 1.75 px stroke, round caps and joins. Default size **20 px**; dense lists 16 px; rail 22 px. No emoji, no mixed filled/outline styles.
- Extend `icon(name, color=None, size=20, state="normal")` from #30 with a cache keyed by name, colour, size and state. `TOKENS["text"]` is the default; dim, disabled, blue, plum and danger are explicit variants.
- Reuse the existing glyphs and add only what the layout needs: magnet (snap), trash (delete), copy/duplicate, more (kebab), panel-left, panel-right, trash/clear, info, open-folder, refresh. Do not leave nine unused glyphs in `_ICONS` without a call site (#30).
- **Universal icon-only controls:** Play/Pause, Stop, zoom in/out, kebab/overflow. Everything else keeps a visible label even when the icon is shown. Icon-only buttons are at least 32 × 32 px in regular layout and 44 × 44 px on touch, with tooltip and accessible name.
- Examples: Play = triangle, Pause = two bars, Stop = square, Import audio = down arrow into tray, Export mix = up arrow out of tray, Snap = magnet, Split = cut line, Undo/Redo = curved arrows, Missing = amber warning triangle, Extensions = puzzle piece.

### 5.4 Button style modes (implements #41)

Make this an **Appearance → Buttons** preference, persisted with the existing settings system:

| Mode | What buttons show | Default? |
|---|---|---|
| **Icons + text** | Icon at 18–20 px + visible label; grouped by section headings | **Yes** |
| **Text only** | Current-style text buttons, but with hierarchy (primary/secondary/quiet/destructive), consistent heights and no icon column | No |
| **Colour tags** | Icons + text plus a 3 px group stripe and subtle tinted hover: transport = plum, edit = blue, mix/FX = amber, destructive = danger | No |

Rules for all modes:
- The accessible name, tooltip and focus ring are identical in every mode. Colour tags never replace the label or icon.
- In the inspector, group headers already say **Timing**, **Pitch & tempo**, **Gain**, **Effects**; colour tags only echo those groups. Do not colour every button with a different hue.
- Switching modes restyles in place without rebuilding the timeline or restarting playback. Target: under 16 ms on the UI thread or deferred to idle; do not reapply a full stylesheet synchronously on every change (the current accent reapply measured 35 ms on the cloud VM).

### 5.5 Focus, hover and keyboard

- Focus ring: **2 px blue `#3D6BFF`** (or white in high contrast) with a 2 px offset; visible on every button, checkbox, radio, combo box, table row, rail item and timeline clip. The current missing nav/comb focus ring is #26.
- Hover: raised surface or border change only; no movement animation. Pressed: darker fill. Checked: plum bar/glyph plus text/checked mark; unchecked checkbox uses the visible field background and a 1 px border (#6).
- Tab order follows regions: rail → top bar → library → editor bar → transport → timeline options → timeline → inspector → status. Arrow keys move within lists/tables/grids. **Space** is Play/Pause unless focus is in a text field or a control that uses Space. `Esc` closes menus/dialogs without committing.
- Touch: 44 px minimum target in Touchscreen layout, 8 px spacing between adjacent targets, no hover-only information.

---

## 6. Settings, Performance and Extensions hubs

This follows #39 and #42. The current app has a Settings page and a separate Add-ons dialog; the rewrite should not merge them back together. **If #39/#42 land differently in the current app, their resulting structure wins for the current code; this is the target information architecture for the rewrite.**

### 6.1 Navigation

Rail, top to bottom: **Studio**, **Library**, **Performance**, **Extensions**, **Settings**, then **Help** at the bottom. Beat Lab and other included tools open from the **Tools** menu, not from the rail. The rail stays exactly the same on all five pages, so position becomes muscle memory.

On a hub page, the top bar is replaced by a simple page header: title, one-line purpose, and (for Settings) a search field. Content width is capped at about **760 px** and centred in the remaining space; at 1280 × 720 that leaves comfortable margins and a single column. Help text sits beside or under the control in 8.5–9 pt dim text, never inside a tooltip only.

### 6.2 Where each control lives

| Control | Hub | Section | Notes |
|---|---|---|---|
| Font size, contrast, accent, theme | **Settings** | Appearance | Existing keys preserved. |
| Button style: Icons + text / Text only / Colour tags (#41) | **Settings** | Appearance → Buttons | Preview strip of four sample buttons; default Icons + text. |
| Layout preset, reset/manage layouts | **Settings** | Workspace | Studio, Timeline Focus, Compact, Touchscreen; the number of presets should be small and named by purpose. |
| Analysis cache limit, usage, clear | **Settings** | Storage & cache | One owner for the cache limit. Show used / limit and a **Clear analysis cache** action with confirmation. |
| Stem cache usage/clear | **Settings** | Storage & cache | Opt-in block; separate from analysis cache. Never clears sources or projects. |
| Keyboard shortcuts, command palette binding | **Settings** | Keyboard | Keep the shortcut editor and JSON import/export. |
| Diagnostics capture, privacy text, export bundle, update check | **Settings** | Diagnostics & updates | Surface battery/thermal instructions live here; **Open performance issue** is in the diagnostics dialog, not the hub. |
| Preview profile: Balanced / Battery saver / High quality | **Performance** | Profile | Replaces the bare **Eco** checkbox in the top bar; status bar shows the active profile. |
| Preview quality: Low / Balanced / High (preview only) | **Performance** | Preview | Low reduces preview sample rate/channel layout or stretch quality; export never changes (#40). |
| Scrub audio while dragging | **Performance** | Preview | Off by default; hint explains it restarts short previews and costs more CPU (#40). |
| Media worker limit | **Performance** | Background work | 1–4, with current analysis/decode queue count. Battery saver caps at 1. |
| Audio output device, buffer size, sample rate | **Performance** | Audio | Device names from the OS; show backend; test button plays a short original tone/sample. |
| Live Audio load and peak meter | **Performance** | Status strip | Updates only while the page is visible and audio is playing; no always-on background polling. |
| Extension list, enable/disable, remove | **Extensions** | Installed extensions | Empty on fresh install. |
| Open extensions folder, author guide, permissions explanation | **Extensions** | Header/empty state | No marketplace or auto-install in beta. |
| Included tools: Beat Lab, Smart Sync, Audio visualizer, Separate stems, Download audio, Convert local files, Prefabs | **Tools menu** | — | Each tool opens its own view/setup flow. They do not appear as extensions. Downloader/stem setup instructions live inside the tool. |

**No duplicate controls.** Performance may show "Analysis cache: 412 MB of 2 GB — Manage in Settings → Storage", but the editable limit lives only in Settings → Storage & cache.

### 6.3 Settings hub

```text
Settings                                            [Search settings…]
Appearance · Workspace · Storage & cache · Keyboard · Diagnostics & updates

APPEARANCE
  Font size                 [ 9.5 pt ▾ ]       Applies immediately.
  Contrast                  [ Normal ▾ ]       High contrast raises text and border contrast.
  Accent                    [ #3D6BFF ] [Reset]
  Theme                     Default  [Load theme…] [Reset]
  Buttons                   (•) Icons + text  ( ) Text only  ( ) Colour tags
                            Preview: [Import audio] [Split] [Export mix] [Delete]
  ── button rule preview: one filled primary; icon + label; delete uses danger text ──
```

Each section is a flat group separated by a 1 px `border_soft` divider, not a stack of boxed cards. Only one section is open at a time on narrow panes if space is tight; at 1280 px, all five groups fit in a single scrollable column.

### 6.4 Performance hub

```text
Performance                                     Audio load 4%  ·  Peak −8.2 dBFS
PROFILE
  ( ) Balanced    (•) Battery saver    ( ) High quality
  Battery saver: one background worker, 30 Hz timeline, pauses background analysis during playback.
PREVIEW
  Preview quality            [ Balanced ▾ ]     Applies to preview only. Export uses full quality.
  Scrub audio while dragging [ Off ]            Off by default. Restarts preview audio while dragging.
BACKGROUND WORK
  Media workers              [ 2 ▾ ]            Analysis, import and conversion; 1 in Battery saver.
  Stem separation            Not installed       Set up from Tools → Separate stems…
AUDIO OUTPUT
  Device                     [ Speakers (Realtek…) ▾ ]   Backend: WASAPI shared
  Buffer                     [ 512 frames (11.6 ms) ▾ ]  [Play test tone]
STORAGE (read-only summary)
  Analysis cache 412 MB / 2 GB  [Manage in Settings → Storage & cache]
```

The controls in this wireframe are the source for the #40 work: preview quality and scrub live here, not inside general Settings.

### 6.5 Extensions hub (empty on fresh install)

```text
Extensions
Extensions add optional views or commands. They are not included with Fusion Studio.
[ Open extensions folder ]   [ Extension author guide ]   [ Permissions ]

INSTALLED EXTENSIONS (0)
  ┌──────────────────────────────────────────────────────────────────────────┐
  │  No extensions installed                                                 │
  │  Put an extension folder in the extensions directory, then return here.  │
  │  Fusion Studio will list it as Disabled until you choose Enable.         │
  │  [ Open extensions folder ]                                              │
  └──────────────────────────────────────────────────────────────────────────┘

INCLUDED TOOLS are separate from extensions. Open them from the Tools menu.
```

When an extension is present, its row replaces the empty state:

```text
  Set Notes                          v1.0.0  ·  by Example        [ Enabled ▾ ]
  Shows cue notes in a side panel.
  Permissions: Project (read), Side panel view                         [Details] [Remove]
```

- States are written: **Disabled**, **Enabled**, **Error**. An error row shows the reason and **Open folder** / **Disable**; Studio remains usable and audio keeps playing.
- Enable is never implicit. Newly discovered extensions are listed as Disabled until the user enables them.
- No third-party extension is installed by the package, and the hub has no download or marketplace button in beta. This is the UI half of the extension contract in [the recode draft](02-recode-draft.md#8-extension-system-empty-on-fresh-install).

---

## 7. What happens to Library and Beat Lab

**Library workspace:** uses the same filename-first row design as the Studio pane, but can use the full width: primary name + secondary artist/BPM/key/status, plus a details pane on the right when a row is selected. The only filled blue button is **Add to timeline** (or **Preview** in quiet style). Low-value columns (Format, Status) move into Details. The "Local Prefabs…" menu bug and the 8-column overflow from #27 are removed by rebuilding the menu and narrowing the default columns. **[#27]**

**Beat Lab (optional tool, not beta core):**
- Use the #29 split: **Perform** (pads + transport + pattern, sticky footer) and **Edit** (waveform/chopping, piano roll, hit settings) as two explicit tabs, not one long scroll.
- The Perform view must fit 1280 × 720 including the footer; pads size to available space rather than a fixed panel. **Send to timeline** is the single filled action; **Test / Jam** stays the pre-commit mode (#45).
- Pad names/roles and the active bank appear on the selected lane/block. This is part of #45 and is deferred until after the editor beta gate.
- Smart Sync, Visualizer, stem separation, download and Prefabs use the same hub/dialog grammar: page title, short purpose line, one primary action, progress and cancel in the status bar.

---

## 8. Rollout order and acceptance checks

### 8.1 Order

1. **Token binding and controls:** make `TOKENS` the only colour source; extend `icon(name, color, size, state)`; fix checkbox/radio contrast and focus rings (#6, #26, #30, #41).
2. **Studio layout:** top bar, editor bar, transport, timeline options, 256 px library, 300 px inspector, pinned ruler/lane headers. Fix #37 before adding any new inspector controls.
3. **Copy and actions:** rename table, disabled reasons, empty states, one primary action, row design, library menu fix (#27, #29).
4. **Hubs:** Settings, Performance and Extensions pages with preserved settings keys and no duplicated controls (#39, #42). Add preview quality and scrub controls when the audio engine supports them (#40).
5. **Modes and touch:** Icons + text default, Text only, Colour tags; Touchscreen targets and 200% scaling check (#41).
6. **Beat Lab pass:** Perform/Edit split and footer visibility after the Studio layout is stable.

### 8.2 Pass criteria

| Check | Pass condition |
|---|---|
| 1280 × 720, default layout, clip selected | No horizontal scrollbar in the inspector; 7 full lanes and the ruler visible; transport visible; **Export mix** is the only filled blue button. |
| 1280 × 720, fresh profile | Library and Inspector show useful empty states; no enabled extension is listed; rail has five stable items plus Help. |
| 1368 × 912 at 200% and 1366 × 768 | Nothing clips; timeline absorbs extra space; font rendering is checked on the Surface. |
| Button modes | Switching Icons + text / Text only / Colour tags changes the buttons in place; all labels, tooltips, focus rings and accessible names remain; no playback restart. |
| Keyboard only | Import → add clip → select → edit value → play/pause → snap → undo → export dialog opens, with a visible focus ring at every step. |
| Screen reader / accessible names | Every icon-only control, field and timeline clip has a name; state (`selected`, `playing`, `missing`) is exposed, not only coloured. |
| Touchscreen layout | All targets at least 44 × 44 px; no hover-only action; inspector still has no horizontal scrollbar. |
| Performance | Opening a hub, changing button mode or toggling a panel does not start audio work, add a timer while idle, or block playback. A full stylesheet reapply is not on the interaction path. |
| Visual review | A person checks fresh 1280 × 720 captures with real fonts and tracks before #39/#41 are called done. The cloud VM could not provide that check. |

### 8.3 Not changing in this pass

- No widgets, styles or layout code are modified in this branch.
- No new colours, gradients, animation timers, web views or extra dependencies are proposed.
- No decision is taken here about the in-progress issue branches for #39 or #42; this document describes the target they should converge on.
