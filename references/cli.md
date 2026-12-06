# The libvips command-line tools

libvips ships `vips` (run any operation), `vipsheader` (print header/metadata),
`vipsthumbnail` (batch thumbnailer) and `vipsedit` (edit `.v` headers in place).
Source: "Using > At the command-line" and "Using > vipsthumbnail" in the official docs; every
` ```bash ` block below is executed by the test suite.

Install: macOS `brew install vips` · Debian/Ubuntu `apt install libvips-tools` (CLI; it pulls in
the library: `libvips42t64` on Ubuntu 24.04+/Debian 13, `libvips42` on Debian 12 — package names
checked on packages.ubuntu.com / packages.debian.org and with `apt-cache policy`) · Alpine `apk add vips-tools` · Windows: binaries from
https://github.com/libvips/build-win64-mxe/releases.

## vips: one operation per call

```bash
vips --version
vips rot in.jpg r.jpg d90                    # operation, inputs, outputs, required args in order
vips rot                                     # no args: usage, every argument, defaults, enums
vips -l | grep -i thumbnail                  # list operations (class, nickname, description)
vips -l foreign | grep -c load               # loaders/savers in this build
vips gamma in.jpg g.jpg --exponent 1.8       # optional arguments as --name value
vips affine in.jpg a.jpg "2 0 0 1"           # arrays: one quoted, space-separated argument
vips bandjoin "in.jpg a.jpg" six.v           # image arrays the same way
vips avg in.jpg                              # operations with a number result print it
```

Options for the implicit loader/saver go in brackets after the filename — **quote them**
(zsh otherwise fails with `no matches found`):

```bash
vips copy in.jpg 'out.jpg[Q=90,optimize_coding,keep=none]'
vips copy 'doc.pdf[page=1,dpi=150]' page2.png
vips copy 'anim.gif[n=-1]' anim.webp
vips copy in.jpg 'out.webp[Q=75,effort=6]'
```

Each `vips` call is a separate process, so pipelines can't stream between calls. Use the fast
native `.v` format for intermediates (no compression, keeps all metadata):

```bash
vips invert in.jpg t1.v
vips affine t1.v out.jpg "0.5 0 0 0.5"
rm t1.v
```

Useful flags: `--vips-progress` (progress), `--vips-leak` (leak check + peak memory),
`--vips-concurrency N`, `--vips-cache-trace`, `--vips-info`; `G_MESSAGES_DEBUG=VIPS` for debug
logging. All `VIPS_*` environment variables are in [concepts.md](concepts.md).

## vipsheader

```bash
vipsheader in.jpg                            # in.jpg: 600x400 uchar, 3 bands, srgb, jpegload
vipsheader -f width in.jpg                   # one field
vipsheader -f orientation rotated.jpg
vipsheader -a 'anim.gif[n=-1]' | grep -E 'n-pages|page-height|delay|loop'
```

## vipsthumbnail

```bash
vipsthumbnail in.jpg                                     # 128 px box -> tn_in.jpg beside the input
vipsthumbnail in.jpg a.jpg b.jpg --size 200              # many files in one call
vipsthumbnail in.jpg --size 300x200 --smartcrop attention -o 'sq_%s.jpg'
vipsthumbnail in.jpg --size 400x -o 'w_%s.webp[Q=80]'    # width only
vipsthumbnail in.jpg --size '800>' -o 'shrunk_%s.jpg'    # only shrink
vipsthumbnail cmyk.jpg --size 256 --export-profile srgb -o 'web_%s.jpg[optimize_coding,keep=none]'
vipsthumbnail in.jpg --size 256 --linear -o 'lin_%s.jpg' # linear light: better, much slower
```

`--size`: `N`, `WxH`, `Wx`, `xH`, suffix `<` (only enlarge) `>` (only shrink) `!` (exact,
aspect broken) `@` (area; 8.19 accepts it, 8.18.0 rejects it with "bad geometry spec").
`-o`: `%s` input stem, `%d` input dir, `%c` cwd; default `%d/tn_%s.jpg`.
`--smartcrop none|centre|entropy|attention|low|high|all` (8.19 adds `specific`), `--no-rotate`, `--intent`,
`--linear` (`-a`). Full list: `vipsthumbnail --help`. Run several in parallel with GNU parallel
(`parallel vipsthumbnail ::: *.jpg`).

**Flag names changed between versions** (verified on 8.15.1, 8.18.0 and 8.19.0):

| 8.15 | 8.18 / 8.19 | Works in all three? |
|---|---|---|
| `-o`, `--output` | `--path` (`-o` still accepted, hidden) | use `-o` |
| `-e`, `--export-profile` | `--output-profile` (`--export-profile` still accepted, hidden) | use `--export-profile` |
| `-i`, `--import-profile` | `--input-profile` (`-i` still accepted, hidden) | use `--import-profile` / `-i` |
| — | `--vips-unlimited` (disables loader DoS limits; never for untrusted files) | 8.19 only (absent in 8.18.0) |

The docs' "sensible set of options", in the portable spelling:

```bash
vipsthumbnail in.jpg --size 128 --export-profile srgb -o 'tn_%s.jpg[optimize_coding,keep=none]'
```

## Pipes

`thumbnail_source` and the `_source`/`_target` loaders and savers read stdin/write stdout:

```bash
cat in.jpg | vips thumbnail_source '[descriptor=0]' '.jpg[Q=90]' 128 > piped.jpg
cat in.jpg | vips jpegload_source '[descriptor=0]' out.png
```

## vipsedit

Destructively edits fields of a `.v` file (e.g. fix resolution or interpretation without
re-encoding):

```bash
vips copy in.jpg e.v
vipsedit --xres 11.811 --yres 11.811 e.v       # 300 dpi = 11.811 pixels/mm
vipsheader -f xres e.v
```
