# EPUB to Markdown Chapter Splitter

This repository contains a small reusable CLI for turning an `.epub` book into
chapter-oriented Markdown files.

The converter prefers the EPUB table of contents as the chapter map. If the TOC
is missing or unusable, it falls back to the EPUB spine reading order.

## Usage

```bash
python3 epub_to_markdown.py path/to/book.epub
```

This writes:

```text
book-markdown/
├── index.md
└── chapters/
    ├── 001-introduction.md
    ├── 002-chapter-one.md
    └── ...
```

Useful options:

```bash
python3 epub_to_markdown.py book.epub -o output/book-map --overwrite
python3 epub_to_markdown.py book.epub --split-by spine
python3 epub_to_markdown.py book.epub --toc-depth 2
```

- `--split-by toc`: split by top-level table-of-contents entries. This is the
  default and is closest to chapter-level reading maps.
- `--split-by spine`: split by raw EPUB spine files when you want the physical
  book files instead of logical chapters.
- `--toc-depth`: use deeper TOC levels as split anchors. The default is `0`
  for auto mode: use top-level entries, but expand common part/chapter nesting.
  Use `1` for only top-level entries, or `2` when you explicitly want one
  deeper level.
- `--overwrite`: replace the output directory if it already exists.

Each chapter Markdown file includes frontmatter and a `Source Files` section so
the generated map remains traceable to the original EPUB internals.

## Alfred

The easiest Alfred setup is a **File Action**:

1. Open Alfred Preferences.
2. Go to `Workflows` and create a blank workflow.
3. Add `Inputs > File Action`.
4. Set `File Types` to `public.epub`.
5. Add `Actions > Run Script`.
6. Use `/bin/zsh`, set input to `as argv`, and paste:

```zsh
/Users/qiuyuchen/Documents/New\ project/bin/epub2md "$@"
```

Then use Alfred on any `.epub`, choose the file action, and it will write the
Markdown output to:

```text
~/Documents/Book Markdown/<book-name>-markdown/
```

You can change the output root in the Alfred script:

```zsh
EPUB_MD_OUTPUT_ROOT="$HOME/Documents/Reading Maps" \
  /Users/qiuyuchen/Documents/New\ project/bin/epub2md "$@"
```

## Shareable macOS App

For people who do not use Alfred, build a small windowed drag-and-drop app:

```bash
macos/build_app.sh
```

This creates:

```text
dist/Epub2md.app
```

Usage:

- Double-click `Epub2md.app`, then drag one or more `.epub` files into the
  window.
- Or click `Choose EPUB Files`.
- Dragging EPUB files onto the app icon also works.

The output goes to:

```text
~/Documents/Book Markdown/
```

The app requires `python3` to be available on the Mac.

If macOS says the downloaded app is damaged, remove the download quarantine
after unzipping:

```bash
xattr -dr com.apple.quarantine ~/Downloads/Epub2md.app
```

If you moved the app elsewhere, replace the path with the actual app path. For
frictionless public distribution, the app needs to be signed and notarized with
an Apple Developer ID.

## GitHub Pages Web App

The `docs/` folder contains a browser version that avoids macOS Gatekeeper
entirely:

```text
docs/index.html
```

To publish it:

1. Push this repository to GitHub.
2. Open the repository settings.
3. Go to `Pages`.
4. Set `Source` to `Deploy from a branch`.
5. Choose the branch and `/docs` folder.

People can then open the GitHub Pages URL, drop EPUB files into the page, and
download a Markdown zip. The conversion runs in the browser; the EPUB is not
uploaded to a server. The page uses JSZip from jsDelivr.
