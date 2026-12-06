# Recipes: real tasks in pyvips and the `vips` CLI

The long form of SKILL.md's "Writing code". Every ` ```python ` and ` ```bash ` block in this file
is **executed by `tests/test_docs.py`** in a directory holding `in.jpg` (600×400 photo),
`rotated.jpg` (EXIF orientation 6), `logo.png` (RGBA), `cmyk.jpg`, `anim.gif` (4 frames),
`doc.pdf` (3 A4 pages), `icon.svg`, `a.jpg`/`b.jpg` (two slightly different photos).
` ```py ` / ` ```sh ` blocks are illustrations and are not run.

Each Python block starts from `import pyvips`. In your own code, wrap work in
`try: … except pyvips.Error as e:` — libvips reports errors as `pyvips.Error`, often at save
time (pixels are computed lazily, see concepts.md).

Contents: [load & save](#load-and-save) · [thumbnails](#thumbnails) · [resize & crop](#resize-and-crop) ·
[rotate & orientation](#rotate-and-orientation) · [formats for the web](#formats-for-the-web) ·
[metadata](#metadata) · [colour](#colour) · [alpha & compositing](#alpha-and-compositing) ·
[text & watermarks](#text-and-watermarks) · [canvas, padding, borders](#canvas-padding-borders) ·
[filters](#filters) · [animation](#animation) · [PDF & SVG](#pdf-and-svg) · [pyramids](#pyramids) ·
[analysis](#analysis) · [numpy & PIL](#numpy-and-pil) · [memory & speed](#memory-and-speed) ·
[untrusted input](#untrusted-input) · [buffers & streams](#buffers-and-streams)

## Load and save

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg")                 # header only: fast, no pixels yet
print(im.width, im.height, im.bands, im.format, im.interpretation)
im.write_to_file("out.png")                                # format from the suffix
im.write_to_file("out.webp", Q=80)                         # saver options as kwargs
im.write_to_file("out2.jpg[Q=85,optimize_coding]")         # or in brackets, like the CLI
data = im.write_to_buffer(".webp", Q=75)                   # bytes in memory
back = pyvips.Image.new_from_buffer(data, "")              # "" = sniff the format
assert back.width == im.width
```

```bash
vips copy in.jpg out.png
vips copy in.jpg 'out.webp[Q=80]'          # quote: zsh treats [..] as a glob
vipsheader in.jpg                           # one-line summary
vipsheader -a in.jpg | head -5              # every field
vips jpegsave in.jpg out.jpg --Q 85 --optimize-coding --keep none   # call a saver directly
```

## Thumbnails

`thumbnail` is the fastest, lowest-memory resize path (shrink-on-load, auto-rotate,
colour management). Use it whenever the input is a file or a buffer.

```python
import pyvips
from pathlib import Path
t = pyvips.Image.thumbnail("in.jpg", 300)                              # fit in 300x300
t = pyvips.Image.thumbnail("in.jpg", 300, height=200, crop="attention")  # fill 300x200, smart crop
t = pyvips.Image.thumbnail("in.jpg", 1200, size="down")                # never upscale
t = pyvips.Image.thumbnail("in.jpg", 10_000_000, height=150)           # height only
t = pyvips.Image.thumbnail("rotated.jpg", 300)                         # EXIF applied: 200x300
assert (t.width, t.height) == (200, 300)
data = Path("in.jpg").read_bytes()
t = pyvips.Image.thumbnail_buffer(data, 128)                           # from bytes (uploads)
t.write_to_file("thumb.jpg", Q=82, keep="none")
```

Colour-manage while thumbnailing (CMYK or any ICC-tagged input → sRGB). The argument was
renamed: libvips 8.15 calls it `export_profile` (and `import_profile` for the fallback input
profile); 8.18 and 8.19 call it `output_profile` / `input_profile`. Ask libvips which one exists:

```python
import pyvips
# requires: arg:thumbnail.output_profile
t = pyvips.Image.thumbnail("cmyk.jpg", 300, output_profile="srgb")      # 8.18+
assert t.interpretation == "srgb"
```

```python
import pyvips
args = pyvips.Introspect.get("thumbnail").optional_input
name = "output_profile" if "output_profile" in args else "export_profile"
t = pyvips.Image.thumbnail("cmyk.jpg", 300, **{name: "srgb"})            # any version
```

```bash
vipsthumbnail in.jpg --size 300                       # writes tn_in.jpg next to the input
vipsthumbnail in.jpg --size 300x200 --smartcrop attention -o 'thumb_%s.webp[Q=80]'
vipsthumbnail cmyk.jpg --size 256 --export-profile srgb -o 'web_%s.jpg[keep=none]'
vips thumbnail in.jpg small.png 200 --height 200 --crop centre
```

```bash
# requires: libvips>=8.19
vipsthumbnail in.jpg --size 1000@ -o area.jpg          # total area just under 1000 px
```

`--size` suffixes (vipsthumbnail): `200x` width only, `x200` height only, `<` only enlarge,
`>` only shrink, `!` ignore aspect ratio, `@` area (rejected by 8.18.0 with "bad geometry
spec", accepted by 8.19.0). `-o` substitutes `%s` (stem), `%d` (input dir), `%c` (cwd); default
`%d/tn_%s.jpg`. **Portable flags:** `-o`/`--output`, `--export-profile`, `--import-profile` work in
8.15 and 8.19; the newer spellings `--path`, `--output-profile`, `--input-profile` do not exist in
8.15 (verified).

## Resize and crop

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg")
half = im.resize(0.5)                                  # lanczos3 by default
wide = im.resize(2, kernel="nearest")                  # pixel-art upscale
exact = im.resize(300 / im.width, vscale=100 / im.height)   # exact 300x100, aspect broken
box = im.crop(100, 50, 200, 150)                       # left, top, width, height
centre = im.smartcrop(300, 300, interesting="centre")
focus = im.smartcrop(300, 300, interesting="attention")
left, top = -focus.xoffset, -focus.yoffset             # where the crop came from
assert (box.width, box.height) == (200, 150) and (focus.width, focus.height) == (300, 300)
# crop to an aspect ratio (16:9) at maximum size, smart
w = im.width; h = round(w * 9 / 16)
if h > im.height:
    h = im.height; w = round(h * 16 / 9)
banner = im.smartcrop(w, h, interesting="attention")
```

```bash
vips resize in.jpg half.jpg 0.5
vips resize in.jpg big.png 3 --kernel nearest
vips crop in.jpg box.jpg 100 50 200 150
vips smartcrop in.jpg sq.jpg 300 300 --interesting attention
```

Kernels: `nearest`, `linear`, `cubic`, `mitchell`, `lanczos2`, `lanczos3` (default),
`mks2013`, `mks2021`. Strategies for smartcrop/thumbnail crop: `none`, `centre`, `entropy`,
`attention`, `low`, `high`, `all`, and from 8.19 `specific` (crop around `interesting_x`/
`interesting_y`) — see gotchas.md#version-differences.

Trim a flat border (scanned documents, product shots on white):

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg").embed(30, 20, 660, 440, extend="white")
left, top, width, height = im.find_trim(threshold=10, background=[255, 255, 255])
trimmed = im.crop(left, top, width, height)
assert (trimmed.width, trimmed.height) == (600, 400)
```

## Rotate and orientation

```python
import pyvips
im = pyvips.Image.new_from_file("rotated.jpg")       # 600x400 stored, orientation=6
up = im.autorot()                                     # 400x600, orientation tag removed
assert (up.width, up.height) == (400, 600) and "orientation" not in up.get_fields()
r90 = up.rot90()                                      # also rot180(), rot270(), rot("d90")
tilt = up.rotate(12, background=[255, 255, 255])      # any angle; canvas grows
mirror = up.fliphor()                                 # flipver() for vertical
```

```bash
vips autorot rotated.jpg upright.jpg
vips rot in.jpg r.jpg d90
vips rotate in.jpg tilt.jpg 12 --background "255 255 255"
vips flip in.jpg m.jpg horizontal
```

## Formats for the web

```python
import pyvips
# requires: encode:avif
im = pyvips.Image.thumbnail("in.jpg", 1200, size="down").copy_memory()   # saved 8 times: render once
im.write_to_file("w.jpg", Q=82, optimize_coding=True, keep="icc")
im.write_to_file("w.webp", Q=80, effort=4)
im.write_to_file("w-lossless.webp", lossless=True)
im.write_to_file("w.avif", Q=55, effort=4)             # AVIF goes through heifsave
im.write_to_file("w.jxl", Q=80)
im.write_to_file("w.png", compression=9)
im.write_to_file("w8.png", palette=True, Q=90)        # 8-bit palette PNG (libimagequant)
im.write_to_file("p.jpg", Q=85, interlace=True)       # progressive JPEG (more memory to decode)
```

Fit under a byte budget (largest quality that fits):

```python
import pyvips
from pathlib import Path
im = pyvips.Image.thumbnail("in.jpg", 600).copy_memory()   # decode once, encode many times
lo, hi, best = 30, 95, None
while lo <= hi:
    q = (lo + hi) // 2
    buf = im.write_to_buffer(".webp", Q=q)
    if len(buf) <= 40_000:
        best, lo = (q, buf), q + 1
    else:
        hi = q - 1
assert best is not None
Path("budget.webp").write_bytes(best[1])
```

```bash
# requires: encode:avif
vips webpsave in.jpg out.webp --Q 80 --effort 4
vips heifsave in.jpg out.avif --Q 55 --compression av1
vips copy in.jpg 'out.jxl[Q=80]'
vips pngsave in.jpg out.png --compression 9 --palette
```

Saver options worth knowing are in [formats.md](formats.md); exact lists: `vips jpegsave`,
`vips webpsave`, `vips heifsave`, … (or grep [operations-full.md](operations-full.md)).

## Metadata

```python
import pyvips
im = pyvips.Image.new_from_file("rotated.jpg")
print(im.get_fields())                                  # names of every header/metadata item
orient = im.get("orientation") if "orientation" in im.get_fields() else 1
has_icc = im.get_typeof("icc-profile-data") != 0        # 0 = field absent
im.write_to_file("clean.jpg", keep="none")              # strip everything
im.write_to_file("icc-only.jpg", keep="icc")            # keep colour profile only
tagged = im.copy()                                      # copy before set (metadata is shared)
tagged.set_type(pyvips.GValue.gstr_type, "exif-ifd0-Artist", "Jane Doe")
tagged.set_type(pyvips.GValue.gint_type, "orientation", 1)
dpi300 = im.copy(xres=300 / 25.4, yres=300 / 25.4)       # resolution is pixels per millimetre
dpi300.write_to_file("print.tif")
assert round(pyvips.Image.new_from_file("print.tif").xres * 25.4) == 300
```

```bash
vipsheader -f orientation rotated.jpg
vipsheader -a rotated.jpg | grep exif-ifd0
vips copy rotated.jpg 'clean.jpg[keep=none]'
vips copy rotated.jpg 'some.jpg[keep=icc:exif]'
```

## Colour

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg")
grey = im.colourspace("b-w")                            # luminance-correct greyscale
srgb = pyvips.Image.new_from_file("cmyk.jpg").icc_transform("srgb", embedded=True)
lab = im.colourspace("lab")                             # L 0..100, a/b roughly -128..127
lch = im.colourspace("lch")
vivid = (lch * [1, 1.3, 1]).colourspace("srgb")         # +30% chroma, hue preserved
shifted = (lch + [0, 0, 40]).colourspace("srgb")        # rotate hue by 40 degrees
linear = im.colourspace("scrgb")                        # linear light float, for physics-correct maths
sepia = im.recomb(pyvips.Image.new_from_array([[0.393, 0.769, 0.189],
                                                [0.349, 0.686, 0.168],
                                                [0.272, 0.534, 0.131]])).cast("uchar")
brighter = im.linear(1.2, 0).cast("uchar")              # x * 1.2, clipped to 8 bit
contrast = im.linear(1.4, 128 * (1 - 1.4)).cast("uchar")
gamma = im.gamma(exponent=1.8)                          # in ** (1/1.8): brightens mid-tones
de = im.colourspace("lab").dE00(srgb.colourspace("lab")).avg()   # mean CIEDE2000 difference
```

```bash
vips colourspace in.jpg grey.jpg b-w
vips icc_transform cmyk.jpg rgb.jpg srgb --embedded
vips linear in.jpg bright.jpg 1.2 0 --uchar
```

Colour spaces: `srgb`, `rgb16`, `b-w`, `grey16`, `scrgb`, `cmyk`, `lab`, `labs`, `labq`, `lch`,
`cmc`, `xyz`, `yxy`, `hsv`, `oklab`, `oklch`. `colourspace()` finds the conversion path.
HDR (UltraHDR gain maps, CICP) → [color.md](color.md).

## Alpha and compositing

```python
import pyvips
base = pyvips.Image.new_from_file("in.jpg")
logo = pyvips.Image.new_from_file("logo.png")          # RGBA
print(logo.hasalpha())
out = base.composite(logo, "over", x=base.width - logo.width - 20, y=base.height - logo.height - 20)
out = out.flatten()                                     # back to RGB (composite returned RGBA)
half = logo.extract_band(0, n=3).bandjoin((logo.extract_band(3) * 0.5).cast("uchar"))  # 50% opacity
over = base.composite(half, "over", x=20, y=20).flatten()
on_white = logo.flatten(background=[255, 255, 255])   # remove transparency
rgba = base.addalpha()                                  # opaque alpha channel
# many layers at once: composite(list, modes)
layers = base.composite([logo, half], ["over", "multiply"], x=[10, 200], y=[10, 200])
```

```bash
vips composite2 in.jpg logo.png over.png over --x 20 --y 20
vips flatten logo.png flat.jpg --background "255 255 255"
```

Blend modes: `clear source over in out atop dest dest-over dest-in dest-out dest-atop xor add
saturate multiply screen overlay darken lighten colour-dodge colour-burn hard-light soft-light
difference exclusion`, and from 8.19 the non-separable modes `hue saturation colour
luminosity` (`vips composite2` lists them on 8.19, not on 8.18).

Round corners / circle mask with a signed distance field (`sdf` exists in 8.18 and 8.19, not in 8.15 — verified):

```python
import pyvips
# requires: op:sdf
im = pyvips.Image.thumbnail("in.jpg", 256, height=256, crop="attention")
d = pyvips.Image.sdf(im.width, im.height, "circle", a=[(im.width - 1) / 2, (im.height - 1) / 2], r=im.width / 2)
mask = ((0.5 - d).clamp(min=0, max=1) * 255).cast("uchar")   # negative inside -> opaque, 1 px AA edge
im.bandjoin(mask).write_to_file("avatar.png")
rb = pyvips.Image.sdf(400, 250, "rounded-box", a=[-0.5, -0.5], b=[399.5, 249.5], corners=[32] * 4)
```

Without `sdf` (older libvips), render the mask from SVG:

```python
import pyvips
svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><circle cx="128" cy="128" r="128" fill="#fff"/></svg>'
mask = pyvips.Image.svgload_buffer(svg).extract_band(3)
```

## Text and watermarks

```python
import pyvips
from html import escape
base = pyvips.Image.new_from_file("in.jpg")
mask = pyvips.Image.text(escape("© ACME & Co"), font="sans bold 40", dpi=72)  # 1-band 0..255
ink = mask.new_from_image([255, 255, 255]).copy(interpretation="srgb").bandjoin(mask)  # white RGBA
x = base.width - ink.width - 16
y = base.height - ink.height - 16
marked = base.composite(ink, "over", x=x, y=y).flatten()
# fit text into a box: width + height (and no dpi) searches the dpi
fitted = pyvips.Image.text("Fits in 300x60", width=300, height=60, font="sans")
# colour and markup straight from Pango
red = pyvips.Image.text('<span foreground="red">SALE</span>', rgba=True, dpi=200)
# repeated (tiled) diagonal watermark
tile = ink.rotate(-30, background=[0, 0, 0, 0]).embed(40, 40, ink.width + 200, ink.height + 200)
layer = tile.replicate(base.width // tile.width + 1, base.height // tile.height + 1).crop(0, 0, base.width, base.height)
alpha = (layer.extract_band(3) * 0.25).cast("uchar")
tiled = base.composite(layer.extract_band(0, n=3).bandjoin(alpha), "over").flatten()
```

```bash
vips text t.png "Hello <b>world</b>" --dpi 300 --font "sans 12"
vips text t2.png "Wrapped text that fits" --width 400 --height 100
```

Load a font file: `pyvips.Image.text("Hi", fontfile="Inter-Bold.ttf", font="Inter Bold 40")`.

## Canvas, padding, borders

```python
import pyvips
im = pyvips.Image.thumbnail("in.jpg", 500, height=500)                # fit inside 500x500
square = im.gravity("centre", 500, 500, extend="background", background=[255, 255, 255])
top = im.gravity("north", 500, 500, extend="background", background=[0, 0, 0])
border = im.embed(10, 10, im.width + 20, im.height + 20, extend="background", background=[255, 0, 0])
mirror_pad = im.embed(50, 0, im.width + 100, im.height, extend="mirror")
blank = (pyvips.Image.black(1200, 630, bands=3) + [24, 32, 48]).cast("uchar").copy(interpretation="srgb")
og = blank.composite(im, "over", x=(1200 - im.width) // 2, y=(630 - im.height) // 2).flatten()
assert (square.width, square.height) == (500, 500) and (og.width, og.height) == (1200, 630)
# letterbox over a blurred copy of itself (social video/story style)
bg = pyvips.Image.thumbnail("in.jpg", 1080, height=1920, crop="centre").gaussblur(30)
story = bg.composite(pyvips.Image.thumbnail("in.jpg", 1080), "over", x=0, y=(1920 - 720) // 2).flatten()
```

```bash
vips gravity in.jpg sq.jpg centre 800 800 --extend background --background "255 255 255"
vips embed in.jpg bordered.jpg 10 10 620 420 --extend white
```

Contact sheet / grid:

```python
import pyvips
ims = [pyvips.Image.thumbnail(f, 200, height=200) for f in ["in.jpg", "a.jpg", "b.jpg", "rotated.jpg"]]
ims = [i.gravity("centre", 200, 200, extend="background", background=[40, 40, 40]) for i in ims]
sheet = pyvips.Image.arrayjoin(ims, across=2, shim=10, background=[40, 40, 40])
assert (sheet.width, sheet.height) == (410, 410)
```

## Filters

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg")
blur = im.gaussblur(4)                     # sigma in pixels
sharp = im.sharpen(sigma=1)                # unsharp mask in LabS, for screen output
median = im.median(5)                      # despeckle
edges = im.colourspace("b-w").canny(sigma=1.5)
sobel = im.colourspace("b-w").sobel()
small = im.resize(1 / 16, kernel="linear")
pixelated = small.resize(16, kernel="nearest")          # pixelate / censor
k = pyvips.Image.new_from_array([[-1, -1, -1], [-1, 9, -1], [-1, -1, -1]])
custom = im.conv(k, precision="integer").cast("uchar")  # any convolution kernel
eq = im.colourspace("b-w").hist_equal()                 # histogram equalisation
dilated = (im.colourspace("b-w") > 128).dilate(pyvips.Image.new_from_array([[255] * 3] * 3))
```

Blur only a region (faces, licence plates):

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg")
x, y, w, h = 100, 80, 160, 120
patch = im.crop(x, y, w, h).gaussblur(12)
redacted = im.insert(patch, x, y)
```

## Animation

Animated and multipage images are one tall strip of frames plus metadata `page-height`,
`n-pages`, `delay` (ms per frame) and `loop` (0 = forever). Load with `n=-1`.

```python
import pyvips
anim = pyvips.Image.new_from_file("anim.gif", n=-1)
print(anim.get_n_pages(), anim.get_page_height(), anim.get("delay"), anim.get("loop"))
anim.write_to_file("anim.webp", Q=75)                   # keeps delay and loop
frames = anim.pagesplit()                               # list of single-frame images
frames[0].write_to_file("frame0.png")
again = frames[0].pagejoin(frames[1:])                  # instance method; sets page-height
again.set_type(pyvips.GValue.array_int_type, "delay", [80] * len(frames))
again.set_type(pyvips.GValue.gint_type, "loop", 0)
again.write_to_file("faster.gif")
small = pyvips.Image.thumbnail("anim.gif[n=-1]", 60)    # thumbnail keeps frames and page-height
assert small.get_n_pages() == 4 and small.get_page_height() == 60
# frames from separate files
pngs = [pyvips.Image.thumbnail(f, 100, height=100, crop="centre") for f in ["in.jpg", "a.jpg", "b.jpg"]]
built = pngs[0].pagejoin(pngs[1:])
built.set_type(pyvips.GValue.array_int_type, "delay", [500] * 3)
built.write_to_file("slideshow.gif")
```

```bash
vips copy 'anim.gif[n=-1]' anim2.webp
vipsheader -a 'anim.gif[n=-1]' | grep -E 'n-pages|page-height|delay|loop'
vips gifsave 'anim.gif[n=-1]' small.gif --effort 7 --bitdepth 6
```

Never `resize()` a strip without fixing `page-height` → [gotchas.md#animated-resize](gotchas.md#animated-resize).

## PDF and SVG

```python
import pyvips
page = pyvips.Image.new_from_file("doc.pdf", dpi=150)          # first page, 1240x1754
assert (page.width, page.height) == (1240, 1754)
third = pyvips.Image.new_from_file("doc.pdf", page=2, dpi=100) # page is 0-based
n = page.get("n-pages")                                         # total pages in the file
for i in range(n):
    p = pyvips.Image.new_from_file("doc.pdf", page=i, dpi=72)
    p.flatten(background=[255, 255, 255]).write_to_file(f"page-{i + 1}.jpg")
cover = pyvips.Image.thumbnail("doc.pdf", 300)                  # renders at the right size directly
svg = pyvips.Image.new_from_file("icon.svg", scale=4)           # 100x100 SVG -> 400x400
icon = pyvips.Image.thumbnail("icon.svg", 512)                  # vector rendered at 512, sharp
png = pyvips.Image.svgload_buffer(b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
```

```bash
vips copy 'doc.pdf[dpi=150,page=1]' p2.png
vipsthumbnail doc.pdf --size 300 -o cover.jpg
vips copy 'icon.svg[scale=3]' icon.png
```

pdfload options: `page`, `n`, `dpi`, `scale`, `background`, `password`, `page-box`
(`media crop trim bleed art`). Both loaders are *untrusted* (blocked by `VIPS_BLOCK_UNTRUSTED`).

## Pyramids

```bash
vips dzsave in.jpg dz                                      # dz.dzi + dz_files/ (DeepZoom, tile 254, overlap 1)
vips dzsave in.jpg tiles --layout google                   # tiles/{z}/{y}/{x}.jpg + blank.png (Leaflet)
vips dzsave in.jpg iiif --layout iiif3 --id https://example.com/iiif
vips dzsave in.jpg zipped.zip                              # same pyramid inside a zip
vips dzsave in.jpg flat --depth one --tile-size 256 --overlap 0   # just slice into tiles
vips tiffsave in.jpg pyr.tif --tile --pyramid --compression jpeg --Q 85 --tile-width 256 --tile-height 256
vipsheader 'pyr.tif[page=1]'                               # each pyramid level is a page
```

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg")
im.dzsave("pyr", suffix=".webp[Q=80]", layout="dz")
im.tiffsave("cog.tif", tile=True, pyramid=True, compression="deflate", predictor="horizontal")
```

## Analysis

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg")
print(im.avg(), im.min(), im.max(), im.deviate())          # all bands together
stats = im.stats()            # rows: all bands, then each band; cols: min max sum sum2 mean stddev xmin ymin xmax ymax
mean_r = stats(4, 1)[0]
r, g, b = im(10, 20)                                        # pixel value (same as getpoint)
hist = im.colourspace("b-w").hist_find()                    # 256x1 histogram
print(hist(255, 0))
ent = im.colourspace("b-w").hist_find().hist_entropy()
small = pyvips.Image.thumbnail("in.jpg", 64).copy_memory()          # read 3 times below
avg_colour = [round(small.extract_band(i).avg()) for i in range(3)]      # average RGB
a = pyvips.Image.new_from_file("a.jpg"); b = pyvips.Image.new_from_file("b.jpg")
diff = (a - b).abs()
changed = (diff.bandor() > 30).avg() / 255 * 100           # % of pixels that changed visibly
mse = (diff * diff).avg()
de00 = a.colourspace("lab").dE00(b.colourspace("lab"))
print(round(changed, 2), de00.avg(), de00.max())
```

```bash
vips avg in.jpg
vips stats in.jpg st.v && vips getpoint st.v 4 0
vips max in.jpg
```

## numpy and PIL

```python
import pyvips
import numpy as np
im = pyvips.Image.new_from_file("in.jpg")
arr = im.numpy()                         # (height, width, bands) uint8
assert arr.shape == (400, 600, 3)
back = pyvips.Image.new_from_array(arr)  # numpy -> vips (interpretation guessed; set it if it matters)
back = back.copy(interpretation="srgb")
mem = im.write_to_memory()               # raw band-interleaved bytes
raw = pyvips.Image.new_from_memory(mem, im.width, im.height, im.bands, "uchar")
```

`numpy` is optional (`pip install numpy`); `image.pil()` / `Image.new_from_array(pil_image)`
need Pillow.

## Memory and speed

```python
import pyvips
pyvips.cache_set_max(0)                 # services: don't cache operations between requests
pyvips.concurrency_set(2)               # threads per pipeline (default: all cores)
im = pyvips.Image.new_from_file("in.jpg", access="sequential")   # stream top-to-bottom, low memory
im.resize(0.5).write_to_file("seq.jpg")
reused = pyvips.Image.thumbnail("in.jpg", 800).copy_memory()     # render once, reuse many times
for q in (60, 80):
    reused.write_to_file(f"q{q}.webp", Q=q)
```

Order inside a pipeline (docs checklist): big shrink first (ideally in `thumbnail`),
then area filters (blur/sharpen), then point operations (colour). Environment knobs and
the reasons behind them → [concepts.md](concepts.md).

## Untrusted input

```python
import pyvips
pyvips.block_untrusted_set(True)                      # pdf, svg, jxl, magick, ... blocked
head = pyvips.Image.new_from_file("in.jpg")           # header only
assert head.get("vips-loader") in ("jpegload", "pngload", "webpload", "gifload", "heifload")
assert head.width * head.height <= 50_000_000         # decompression-bomb guard before pixels
progressive = head.get_typeof("interlaced") != 0     # route these to a slow queue (memory heavy)
safe = pyvips.Image.thumbnail("in.jpg", 1024, fail_on="error")   # strict decode
safe.write_to_file("safe.jpg", keep="none")
pyvips.block_untrusted_set(False)
```

Truncated/corrupt files decode partially by default (`fail_on="none"`); pass
`fail_on="error"` (or `"truncated"`, `"warning"`) to reject them. More in
[security-performance.md](security-performance.md).

## Buffers and streams

```python
import pyvips
from pathlib import Path
data = Path("in.jpg").read_bytes()
im = pyvips.Image.new_from_buffer(data, "", access="sequential")
out_bytes = im.write_to_buffer(".webp", Q=80)
src = pyvips.Source.new_from_file("in.jpg")               # or Source.new_from_descriptor(fd)
streamed = pyvips.Image.new_from_source(src, "", access="sequential")
target = pyvips.Target.new_to_file("streamed.png")
streamed.write_to_target(target, ".png")
```

```bash
cat in.jpg | vips thumbnail_source '[descriptor=0]' '.jpg[Q=90]' 128 > piped.jpg
```
