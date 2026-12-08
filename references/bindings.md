# Using libvips from Python, Ruby (and Rails), C and other languages

Official bindings exist for "C, C++, command-line, Ruby, PHP, Lua, Python, Crystal, Elixir, and
JavaScript (Node.js)" (docs: Advanced > Writing bindings). Every binding maps operations by
**nickname**: what `vips -l` / [operations-full.md](operations-full.md) calls `smartcrop` is
`image.smartcrop()` in Python and Ruby, `vips_smartcrop()` in C, `vips smartcrop` on the CLI.
CLI argument names use `-`, bindings use `_` (`no-rotate` → `no_rotate`).

` ```python `, ` ```ruby ` and ` ```c ` blocks here are executed by `tests/test_docs.py` (Ruby
blocks need the `ruby-vips` gem, C blocks need `pkg-config vips` and a C compiler).

## Python (pyvips)

Install: `pip install pyvips` inside a virtualenv or project (uses the system libvips), or
`pip install "pyvips[binary]"` (bundles a libvips build — verified: libvips 8.18.8, fewer optional
formats than Homebrew's). Outside a venv, Ubuntu/Debian and Homebrew Pythons refuse `pip install`
(PEP 668, see [gotchas.md#pip-pep668](gotchas.md#pip-pep668)).
macOS + Homebrew: see [gotchas.md#macos-pyvips-dylib](gotchas.md#macos-pyvips-dylib).

```python
import pyvips
im = pyvips.Image.new_from_file("in.jpg", access="sequential")
out = im.resize(0.5).sharpen()
out.write_to_file("out.webp", Q=80)
print(pyvips.version(0), pyvips.version(1), pyvips.API_mode)    # libvips major/minor, cffi mode
print(pyvips.at_least_libvips(8, 15))
# options either as kwargs or inside the filename string
pyvips.Image.new_from_file("doc.pdf", dpi=100, page=0)
pyvips.Image.new_from_file("doc.pdf[dpi=100,page=0]")
# operator overloads: + - * / ** abs, comparisons give 0/255 masks, [] picks bands
mask = im > 128
red = im[0]
avg = (im[0] + im[1] + im[2]) / 3
# operations returning several values: pass the optional output names as True
# (smartcrop needs random access: a sequential image would fail with "out of order read")
full = pyvips.Image.new_from_file("in.jpg")
crop, extra = full.smartcrop(200, 200, attention_x=True, attention_y=True)
print(extra["attention_x"], extra["attention_y"])
# introspection
print(pyvips.Operation.generate_docstring("thumbnail")[:80])
try:
    pyvips.Image.new_from_file("missing.jpg")
except pyvips.Error as e:
    print("libvips said:", e.message.strip()[:60])
```

More task code: [recipes.md](recipes.md).

## Ruby (ruby-vips) and Rails

Install: `gem install ruby-vips` (verified 2.3.0 with libvips 8.19; it finds Homebrew's libvips
on macOS without any environment variables).

```ruby
require "vips"
im = Vips::Image.new_from_file("in.jpg", access: :sequential)
im.resize(0.5).write_to_file("out.webp", Q: 80)
t = Vips::Image.thumbnail("rotated.jpg", 300, height: 300, crop: :attention)
raise "unexpected size" unless [t.width, t.height] == [300, 300]
t.write_to_file("thumb.jpg", Q: 82, keep: :none)
puts Vips.version_string
# metadata: images are immutable, change a copy inside mutate
tagged = im.mutate { |m| m.set_type!(GObject::GINT_TYPE, "orientation", 1) }
puts tagged.get("orientation")
# composite and alpha
logo = Vips::Image.new_from_file("logo.png")
out = Vips::Image.new_from_file("in.jpg").composite(logo, :over, x: 20, y: 20).flatten
out.write_to_file("marked.jpg")
begin
  Vips::Image.new_from_file("missing.jpg")
rescue Vips::Error => e
  puts "libvips said: #{e.message.lines.first}"
end
```

### Rails: Active Storage and image_processing

Rails' Active Storage variants use the `image_processing` gem, which drives libvips when
`config.active_storage.variant_processor = :vips` (default since `config.load_defaults 7.0`, per the Rails configuring guide). Verified
with image_processing 2.3.1: `resize_to_limit` auto-rotates by EXIF (a 3000×2000 orientation-6
JPEG became 533×800).

```ruby
require "image_processing/vips"
ImageProcessing::Vips.source("rotated.jpg")
  .resize_to_limit(800, 800)
  .convert("webp")
  .saver(quality: 80, strip: true)
  .call(destination: "ip.webp")
fill = ImageProcessing::Vips.source("in.jpg").resize_to_fill(300, 300, crop: :attention).call(destination: "fill.jpg")
puts Vips::Image.new_from_file("ip.webp").size.inspect
```

In a model / view (illustration, needs a Rails app):

```rb
class User < ApplicationRecord
  has_one_attached :avatar do |a|
    a.variant :thumb, resize_to_fill: [256, 256, { crop: :attention }], format: :webp, saver: { quality: 80, strip: true }
  end
end
# <%= image_tag user.avatar.variant(:thumb) %>
```

image_processing methods include `resize_to_limit`, `resize_to_fit`, `resize_to_fill`, `resize_and_pad`,
`crop`, `rotate`, `convert`, `saver`, `loader`, `composite`, plus any libvips operation by name
(`.sharpen`, `.gaussblur(2)`), which is passed straight to ruby-vips.

## C

```c
/* cc demo.c $(pkg-config vips --cflags --libs) */
#include <vips/vips.h>

int
main(int argc, char **argv)
{
	VipsImage *in, *out;

	if (VIPS_INIT(argv[0]))
		vips_error_exit(NULL);
	if (!(in = vips_image_new_from_file("in.jpg", "access", VIPS_ACCESS_SEQUENTIAL, NULL)))
		vips_error_exit(NULL);
	if (vips_resize(in, &out, 0.5, NULL))
		vips_error_exit(NULL);
	g_object_unref(in);
	if (vips_image_write_to_file(out, "c-out.png", NULL))
		vips_error_exit(NULL);
	printf("%dx%d\n", vips_image_get_width(out), vips_image_get_height(out));
	g_object_unref(out);
	vips_shutdown();
	return 0;
}
```

C rules from the docs: call `VIPS_INIT()` once, single-threaded, before anything else; every
function returns 0/non-NULL on success and -1/NULL on error with the message in a global buffer
(`vips_error_buffer()`, `vips_error_exit()`); optional arguments are `NULL`-terminated
name/value pairs; unref every image you own (`g_object_unref`, or `g_autoptr(VipsImage)` with
libvips ≥ 8.16); `vips_thumbnail()` instead of `vips_resize()` whenever you start from a file.
C++: `#include <vips/vips8>`, `vips::VImage::new_from_file(...)`, methods named like the operations.

## Other languages

The libvips README's list of full bindings (fetched 2026-12-07,
https://github.com/libvips/libvips#readme):

| Language | Binding |
|---|---|
| Ruby | ruby-vips |
| Python | pyvips |
| PHP | php-vips |
| C# / .NET | NetVips |
| Go | vipsgen |
| Lua | lua-vips |
| Crystal | crystal-vips |
| Elixir | vix |
| Java | vips-ffm |
| Nim | libvips-nim |
| Rust | vips-rs |

The same README lists projects built on libvips, among them sharp (Node.js), imgproxy, Ruby on
Rails (Active Storage) and CarrierWave. sharp has its own API, not the libvips one. This skill's
tools and tests cover Python, Ruby, C and the CLI only.
