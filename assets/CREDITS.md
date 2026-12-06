# Asset credits and licenses

## demo-source.jpg

The photo behind the README demo (`assets/demo.jpg`). Every derived image in `demo.jpg` is
produced from it by `tools/build_demo.py` with this skill's own tools.

| | |
|---|---|
| Title | Tabby cat with blue eyes-3336579 — "Portrait of a black tabby and white cat with Dominant Blue Eyes (DBE)" |
| Author | AdinaVoicu (https://pixabay.com/en/users/AdinaVoicu-485024/) |
| Original source | https://pixabay.com/en/cat-blue-eyes-about-pet-3336579/ (Wayback copy 2019-01-18: https://web.archive.org/web/20190118142851/https://pixabay.com/en/cat-blue-eyes-pet-feline-3336579/) |
| Wikimedia Commons | https://commons.wikimedia.org/wiki/File:Tabby_cat_with_blue_eyes-3336579.jpg (uploaded 2018-04-27; Commons featured picture) |
| License | **CC0 1.0 Universal (Public Domain Dedication)** — https://creativecommons.org/publicdomain/zero/1.0/ |
| License review | Commons template `{{Pixabay|3336579|status=confirmed|reviewer=Yasu|date=2018-04-30}}`: the CC0 status was reviewed and confirmed on Commons on 2018-04-30 |
| Attribution | not required by CC0 (Commons metadata `AttributionRequired: false`); given here anyway |
| Checked | 2026-12-08 via the Commons API (`prop=imageinfo&iiprop=extmetadata`: `LicenseShortName: CC0`, `Restrictions:` empty) and the file page wikitext |
| Original file SHA-1 (Commons) | `181ba96777ca30bd43b6d49e1a794ebabc649d3a` (2877×3456) |
| `demo-source.jpg` SHA-256 | `ba482c3b8c7d8f8297686d6f3aeb5c6c6bfa8596df35095adff51364a6e65c4c` (the file in this repo) |
| Changes made here | downloaded Commons' 1920 px rendition, resized to 1166×1400 with `scripts/thumbnail.py --size x1400 --keep none -q 88` (metadata removed) |

The picture shows an animal only: no people, logos or trademarks (CC0 does not cover third-party
rights such as a person's likeness or trademarks — CC0 legal code §4(a) and §4(c)).

## demo.jpg

Derived from `demo-source.jpg` (above) by `tools/build_demo.py`.

## wordmark-light.png, wordmark-dark.png, icon.png

Set in **Fraunces** by Undercase Type — "Copyright 2018 The Fraunces Project Authors
(https://github.com/undercasetype/Fraunces)", licensed under the **SIL Open Font License,
Version 1.1** (https://openfontlicense.org). Rendered by `tools/build_brand.py`, which downloads the
font from the official google/fonts repository (`ofl/fraunces/`) and checks its `OFL.txt` before
use; the font file itself is not redistributed here. OFL 1.1: "The requirement for fonts to remain
under this license does not apply to any document created using the fonts or their derivatives." The artwork (wordmark layout, colours, `lv` monogram) is covered by this
repository's MIT license.
