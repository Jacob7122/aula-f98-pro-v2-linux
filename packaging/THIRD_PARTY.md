# Third-party notices

F98 Control builds on protocol facts published by these projects. Where the app contains code from one of the MIT projects, that project's copyright notice below and the MIT terms apply to that code.

| Project | Notice |
| --- | --- |
| [b-goose/aula-f98pro-linux](https://github.com/b-goose/aula-f98pro-linux) | MIT, Copyright (c) 2026 Goose |
| [thibaultmiclo/aula-driver](https://github.com/thibaultmiclo/aula-driver) | MIT, Copyright (c) 2026 aula-driver contributors |
| [WangPeng3215/keylight-studio](https://github.com/WangPeng3215/keylight-studio) | MIT, Copyright (c) 2026 Mayn; it credits Keysim in its own THIRD_PARTY_NOTICES.md |
| [Dahuum/aula-studio](https://github.com/Dahuum/aula-studio) | MIT, Copyright (c) 2026 AULA Studio contributors |
| [hello-nexus/openrgb-headless](https://github.com/hello-nexus/openrgb-headless) | GPL-2.0; used for facts only, no code is included |

MIT terms:

> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## Bundled in the AppImage

These components are unmodified, but unused files are left out. Licence texts are in `usr/share/licenses` and beside each component.

- CPython 3.13.18, from [python-build-standalone](https://github.com/astral-sh/python-build-standalone) (PSF licence; the libraries built into it are listed there with their licences)
- PySide6 Essentials and Shiboken6 6.12.1 (LGPL-3.0; source: <https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.12.1>) and Qt 6.12.1 (LGPL-3.0; source: <https://download.qt.io/official_releases/qt/6.12/6.12.1/single/>)
- NumPy 2.6.0 (BSD-3-Clause, with parts under other permissive licences)
- Pillow 13.0.0 (MIT-CMU)
- libxcb, xcb-util libraries and libxkbcommon from Ubuntu 22.04 (MIT/X11)
- the [AppImage type 2 runtime](https://github.com/AppImage/type2-runtime) (MIT)

The Qt libraries are separate files: run the AppImage with `--appimage-extract` to inspect or replace them.
