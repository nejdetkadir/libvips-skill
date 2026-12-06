# Colour management, ICC profiles and HDR (UltraHDR, CICP)

Sources: "Operator index > By section > Colour", "Using > Processing UltraHDR images",
"Using > Processing CICP images", `vips_icc_transform()`, `vips_thumbnail()`. The
` ```python ` block is executed by the tests; HDR snippets (` ```py `) quote the docs and are not
run (no HDR sample files in the suite).

## Colour spaces and how to move between them

`image.colourspace(target)` finds the conversion path. Colour operations touch the first
bands only and pass extra bands (alpha) through; moving to/from 16-bit RGB rescales alpha.

| Interpretation | Meaning |
|---|---|
| `srgb` / `rgb16` | standard sRGB, 8 / 16 bit |
| `b-w` / `grey16` | monochrome; computed in linear light with 0.2126/0.7152/0.0722 weights |
| `scrgb` | linear light float with sRGB primaries (0–1, HDR above 1) |
| `lab` (float), `labs`, `labq` | CIELAB D65 |
| `lch` | LAB in polar form, hue in degrees |
| `oklab`, `oklch` | Oklab D65 |
| `xyz`, `yxy` | CIE XYZ |
| `cmyk` | device CMYK (needs a profile to be meaningful) |
| `hsv` | sRGB in polar form ("LCh is much better, only use HSV if you have to" — docs) |
| `cmc` | CMC(1:1)-uniform space |

## ICC profiles

```python
import pyvips
# requires: arg:thumbnail.output_profile
cmyk = pyvips.Image.new_from_file("cmyk.jpg")
print(cmyk.interpretation, cmyk.bands, cmyk.get_typeof("icc-profile-data") != 0)
srgb = cmyk.icc_transform("srgb", embedded=True)       # embedded profile -> built-in sRGB profile
assert srgb.interpretation == "srgb" and srgb.bands == 3
p3 = pyvips.Image.new_from_file("in.jpg").icc_transform("p3")          # built-in Display P3
back = p3.icc_transform("srgb", embedded=True, intent="perceptual")
untagged = pyvips.Image.new_from_file("in.jpg").icc_import(input_profile="srgb")   # to PCS (Lab)
print(untagged.interpretation)
thumb = pyvips.Image.thumbnail("cmyk.jpg", 200, output_profile="srgb")           # one step
noprofile = thumb.copy()
noprofile.remove("icc-profile-data")                    # sRGB + no profile = what browsers assume
noprofile.write_to_file("web.jpg", keep="none")
```

Built-in profile names accepted wherever a profile path is: `srgb`, `p3`, `cmyk` (verified:
`icc_transform("cmyk")` is how the test suite builds its CMYK sample). Input-profile search order
for `icc_transform`: embedded profile (with `embedded=True`), then `input_profile`, then
"a compatible profile from the set of built-in profiles". Intents: `perceptual`, `relative`
(default), `saturation`, `absolute`, `auto`. `black_point_compensation=True` enables LCMS BPC.

Why strip profiles on the web: "All web browsers assume that images without an ICC profile are
in sRGB colourspace, so if you move your thumbnails to sRGB, you can strip all the embedded
profiles. This can save several kb per thumbnail." (vipsthumbnail docs). Measured there:
7295 → 4229 bytes.

## UltraHDR (JPEG + gain map)

libvips loads JPEGs with an embedded gain map through `uhdrload` (automatic): the image is the
SDR rendition, the gain map is metadata `gainmap-data` plus `gainmap-*` fields. Saving such an
image as JPEG writes UltraHDR again (`uhdrsave`).

- `thumbnail()` and `dzsave()` update the gain map for you (`dzsave` needs `keep="gainmap"`).
- Any other geometry change (crop, rotate, resize by hand) leaves the gain map **stale**: update
  it yourself. From the docs (ruby-vips, same logic in Python):

```py
before = image                                 # scale factors come from the pre-crop size
image = image.crop(left, top, width, height)
gainmap = image.get_gainmap()                  # pyvips: Image.get_gainmap()
if gainmap is not None:
    hs, vs = gainmap.width / before.width, gainmap.height / before.height
    new_gm = gainmap.crop(left * hs, top * vs, width * hs, height * vs)
    image = image.copy()
    image.set_type(pyvips.GValue.image_type, "gainmap", new_gm)
```

- Full HDR instead: `image.UHDR2scRGB()` (8.19; the operation is `uhdr2scRGB` in 8.18 — renamed
  in 8.19.0 per the ChangeLog) gives scRGB float (values > 1 are HDR). Saving scRGB as
  JPEG writes UltraJPEG with a new tone-mapped gain map (original tone map is lost).

## CICP (AVIF / JXL / PNG HDR tags)

CICP images load as 16-bit with `cicp-colour-primaries`, `cicp-transfer-characteristics`,
`cicp-matrix-coefficients`, `cicp-full-range-flag` and optional `clli-*` light levels.

- Leave them as they are and let savers convert: saving to JPEG writes UltraHDR, to AVIF keeps CICP.
- `thumbnail()` uses CICP for `linear` and `output_profile`.
- Own processing (8.19; the CICP operations are absent in 8.18 and 8.15): `image.CICP2scRGB()` → linear float (1.0 = 203-nit reference white), back with
  `scRGB2CICP()`. **Remove the CICP tags once converted** or savers convert twice.
- `percent_lum()` (8.19) computes new `clli-*` values efficiently.

## Colour difference

`dE76`, `dE00` (CIEDE2000), `dECMC` take two images in Lab (`colourspace("lab")` first).
`compare.py` reports mean/max CIEDE2000 between two images.
