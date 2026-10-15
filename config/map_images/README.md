# Map images (blueprints) for the web app

Drop map images (PNG/JPG/WEBP/SVG) into this folder, then calibrate them under
**Settings → Map images** in the web app. The canvas views (Replay Viewer, Tactical
Map, Heatmaps, Compare) draw a calibrated image behind the paths.

The app ships no images: blueprints from community sites (e.g. r6strats.com) are
their authors' work. Download them only for your own use and respect the site's
terms; nothing in this folder is committed (`.gitignore`).

## Calibration

Each image needs the world coordinates (metres, the game's own frame used by the
position decoder) of its edges:

| Field | Meaning |
|---|---|
| `map` | map name as the replays report it (e.g. `Bank`, `Lair`) |
| `floor` | free label (`B`, `1F`, `2F`, …) |
| `x_left`, `x_right` | world x of the image's left and right edge |
| `y_top`, `y_bottom` | world y of the top and bottom edge (y grows upwards on the canvas) |
| `z_min`, `z_max` | optional: absolute world z range (metres; the tooltip in the viewer shows z) in which the image is shown; without them the image is shown on every level |

How to get the numbers: open the Tactical Map for the map, switch "show paths"
on, note two landmarks whose world coordinates you can read from the grid or the
tooltip (spawns are good anchors: the ring at the start of a path), find the same
landmarks on the image, and solve the linear mapping. The calibration form shows
the image live under the paths of one round, so adjusting the numbers until the
paths follow corridors works well in practice.

Calibrations are stored in the app's database (`settings` table, key `map_images`),
not in this folder, so the images can be replaced without losing the numbers as
long as the file names stay the same.

## Rooms

Settings → Rooms: pick the map, click the vertices of a room on the canvas (paths of
a round and the calibrated image as guidance), name it, give it a z range when the
map has several floors at that spot, press "finish room" and then "save". Rooms are
stored in the database (`settings` key `rooms`) and can be exported/imported as JSON
to share them. Once drawn, room names appear in the text protocol ("Kitchen: near
site (12 m, site level)", kills "from Kitchen"), in the viewer's player list, in
Positioning (room column + seconds per room) and in the Event Timeline.

## Why this is not automatic

The replays contain no map geometry, only world coordinates. Room names used to be
HUD labels in older builds (Y10S1) and are not recorded by the current build, so the
polygons have to be drawn once per map by hand (about 10-20 minutes per map). The
app does not try to extract them from the images automatically.
