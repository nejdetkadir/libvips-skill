# Which libvips operation does that?

A task-oriented index of the ~340 operations in libvips 8.19. Exact arguments, defaults and enum
values for every one: [operations-full.md](operations-full.md) (grep it: `grep -n -A30 '`smartcrop`'
references/operations-full.md`) or run `vips <name>`. Names are the same in every binding
(Python/Ruby methods, C `vips_<name>()`).

| Task | Operations |
|---|---|
| Load / save | `new_from_file`, `new_from_buffer`, `new_from_source`, `thumbnail*`, `*load`, `*save` (see formats.md) |
| Resize | `thumbnail`, `thumbnail_buffer`, `thumbnail_source`, `resize`, `reduce`, `shrink`, `zoom`, `subsample` |
| Crop / trim | `crop` (= `extract_area`), `smartcrop`, `find_trim` |
| Rotate / flip / geometry | `autorot`, `rot`, `rot45`, `rotate`, `flip`, `affine`, `similarity`, `mapim`, `quadratic`, `transpose3d`, `wrap` |
| Canvas / layout | `embed`, `gravity`, `insert`, `join`, `arrayjoin`, `replicate`, `grid`, `copy` |
| Bands / alpha | `extract_band`, `bandjoin`, `bandjoin_const`, `addalpha`, `flatten`, `premultiply`, `unpremultiply`, `bandmean`, `bandbool`, `bandfold`, `bandunfold`, `bandrank` |
| Compositing | `composite`, `composite2`, `ifthenelse`, `case`, `switch` |
| Format / numbers | `cast`, `scale`, `msb`, `byteswap`, `linear`, `clamp`, `round`, `abs`, `sign`, `invert`, `math`, `math2`, `complex*` |
| Arithmetic | `add`, `subtract`, `multiply`, `divide`, `remainder`, `minpair`, `maxpair`, `sum`, `relational`, `boolean` (+ `_const` forms) |
| Statistics | `avg`, `min`, `max`, `deviate`, `stats`, `getpoint`, `hist_find`, `hist_find_ndim`, `hist_find_indexed`, `project`, `profile`, `measure`, `percent`, `percent_lum` (8.19), `countlines` |
| Histograms / tone | `hist_equal`, `hist_local`, `hist_match`, `hist_norm`, `hist_cum`, `hist_plot`, `hist_entropy`, `maplut`, `buildlut`, `invertlut`, `tonelut`, `gamma` |
| Colour | `colourspace`, `icc_transform`, `icc_import`, `icc_export`, `profile_load`, `recomb`, `dE00`, `dE76`, `dECMC`, `falsecolour`, `sRGB2scRGB`, `UHDR2scRGB` (8.19; `uhdr2scRGB` in 8.18), `CICP2scRGB` (8.19), … |
| Blur / sharpen / convolution | `gaussblur`, `sharpen`, `conv`, `convf`, `convi`, `conva`, `convsep`, `convasep`, `compass`, `gaussmat`, `logmat` |
| Edges / features | `canny`, `sobel`, `scharr`, `prewitt`, `hough_line`, `hough_circle`, `labelregions`, `fill_nearest` |
| Rank / morphology | `median`, `rank`, `morph` (`dilate`/`erode` in pyvips), `countlines` |
| Correlation / matching | `fastcor`, `spcor`, `phasecor`, `match`, `mosaic`, `mosaic1`, `merge`, `globalbalance`, `remosaic` |
| Frequency domain | `fwfft`, `invfft`, `freqmult`, `spectrum`, `mask_*` (ideal, gaussian, butterworth, fractal) |
| Draw (in place) | `draw_rect`, `draw_circle`, `draw_line`, `draw_flood`, `draw_image`, `draw_mask`, `draw_smudge` |
| Create images | `black`, `grey`, `xyz`, `identity`, `text`, `sdf`, `gaussnoise`, `perlin`, `worley`, `fractsurf`, `zone`, `sines`, `eye`, `new_from_array`, `new_from_memory`, `new_from_image` |
| Pyramids / tiles | `dzsave`, `tiffsave` (`tile`, `pyramid`), `tilecache`, `linecache` |
| Animation / pages | load with `n=-1`; `pagesplit`, `pagejoin` (pyvips), metadata `page-height`, `delay`, `loop` |
| Matrices | `matrixload`, `matrixsave`, `matrixprint`, `matrixinvert`, `matrixmultiply` |
| Misc | `system` (run a command), `sequential`, `copy_memory` (binding), `invalidate` |

Rule of thumb from the resample docs: `thumbnail` (load+resize, fastest) → `resize` (general
quality resizer built from `shrink` + `reduce` + `affine`) → `reduce` (shrink only, adaptive
kernel) → `shrink` (integer block shrink, aliasing on small reductions) → `affine` (any 2-D
transform, aliasing on big shrinks).
