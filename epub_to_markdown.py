#!/usr/bin/env python3
"""
Split an EPUB into chapter-oriented Markdown files.

The tool prefers the EPUB table of contents as the chapter map. If the book has
no usable TOC, it falls back to the spine reading order.
"""

from __future__ import annotations

import argparse
import html
import posixpath
import re
import shutil
import sys
import textwrap
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.parse import unquote, urldefrag
from xml.etree import ElementTree as ET


CONTAINER_PATH = "META-INF/container.xml"
XHTML_MEDIA_TYPES = {
    "application/xhtml+xml",
    "text/html",
}


@dataclass(frozen=True)
class ManifestItem:
    id: str
    href: str
    media_type: str
    properties: str = ""


@dataclass(frozen=True)
class TocEntry:
    title: str
    href: str
    children: tuple["TocEntry", ...] = ()


@dataclass(frozen=True)
class Chapter:
    index: int
    title: str
    href: str
    markdown: str
    source_files: tuple[str, ...]


@dataclass
class OpfPackage:
    opf_path: str
    manifest: dict[str, ManifestItem]
    spine_ids: list[str]
    toc_id: str | None = None

    @property
    def base_dir(self) -> str:
        return posixpath.dirname(self.opf_path)


def strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def norm_zip_path(base_dir: str, href: str) -> str:
    path, frag = urldefrag(href)
    path = unquote(path)
    joined = posixpath.normpath(posixpath.join(base_dir, path))
    if joined.startswith("../"):
        raise ValueError(f"Path escapes EPUB root: {href}")
    return f"{joined}#{frag}" if frag else joined


def split_href(href: str) -> tuple[str, str]:
    path, frag = urldefrag(href)
    return unquote(path), unquote(frag)


def read_xml(epub: zipfile.ZipFile, path: str) -> ET.Element:
    try:
        data = epub.read(path)
    except KeyError as exc:
        raise FileNotFoundError(f"Missing EPUB file: {path}") from exc
    return ET.fromstring(data)


def find_opf_path(epub: zipfile.ZipFile) -> str:
    root = read_xml(epub, CONTAINER_PATH)
    for elem in root.iter():
        if strip_ns(elem.tag) == "rootfile":
            full_path = elem.attrib.get("full-path")
            if full_path:
                return full_path
    raise ValueError("Could not find OPF package path in META-INF/container.xml")


def parse_opf(epub: zipfile.ZipFile, opf_path: str) -> OpfPackage:
    root = read_xml(epub, opf_path)
    manifest: dict[str, ManifestItem] = {}
    spine_ids: list[str] = []
    toc_id: str | None = None

    for elem in root.iter():
        name = strip_ns(elem.tag)
        if name == "manifest":
            for item in elem:
                if strip_ns(item.tag) != "item":
                    continue
                item_id = item.attrib.get("id")
                href = item.attrib.get("href")
                media_type = item.attrib.get("media-type", "")
                if not item_id or not href:
                    continue
                manifest[item_id] = ManifestItem(
                    id=item_id,
                    href=href,
                    media_type=media_type,
                    properties=item.attrib.get("properties", ""),
                )
        elif name == "spine":
            toc_id = elem.attrib.get("toc")
            for itemref in elem:
                if strip_ns(itemref.tag) == "itemref" and itemref.attrib.get("idref"):
                    spine_ids.append(itemref.attrib["idref"])

    if not manifest:
        raise ValueError("OPF manifest is empty")
    if not spine_ids:
        raise ValueError("OPF spine is empty")
    return OpfPackage(opf_path=opf_path, manifest=manifest, spine_ids=spine_ids, toc_id=toc_id)


def parse_epub3_nav(epub: zipfile.ZipFile, package: OpfPackage) -> list[TocEntry]:
    nav_items = [
        item for item in package.manifest.values()
        if "nav" in item.properties.split() and item.media_type in XHTML_MEDIA_TYPES
    ]
    if not nav_items:
        return []

    nav_path = norm_zip_path(package.base_dir, nav_items[0].href)
    nav_path, _ = split_href(nav_path)
    root = read_xml(epub, nav_path)

    toc_nav = None
    for elem in root.iter():
        if strip_ns(elem.tag) != "nav":
            continue
        nav_type = elem.attrib.get("{http://www.idpf.org/2007/ops}type", "")
        nav_type = nav_type or elem.attrib.get("type", "")
        if "toc" in nav_type.split():
            toc_nav = elem
            break
    if toc_nav is None:
        return []

    first_ol = next((child for child in toc_nav.iter() if strip_ns(child.tag) == "ol"), None)
    if first_ol is None:
        return []
    return parse_nav_ol(first_ol, posixpath.dirname(nav_path))


def parse_nav_ol(ol: ET.Element, base_dir: str) -> list[TocEntry]:
    entries: list[TocEntry] = []
    for li in [child for child in ol if strip_ns(child.tag) == "li"]:
        link = None
        child_ol = None
        for child in li:
            child_name = strip_ns(child.tag)
            if child_name in {"a", "span"} and link is None:
                link = child
            elif child_name == "ol" and child_ol is None:
                child_ol = child
        if link is None:
            continue
        title = text_content(link).strip() or "Untitled"
        href = link.attrib.get("href", "")
        children = tuple(parse_nav_ol(child_ol, base_dir)) if child_ol is not None else ()
        if href:
            entries.append(TocEntry(title=title, href=norm_zip_path(base_dir, href), children=children))
        elif children:
            entries.extend(children)
    return entries


def parse_epub2_ncx(epub: zipfile.ZipFile, package: OpfPackage) -> list[TocEntry]:
    ncx_item = package.manifest.get(package.toc_id or "")
    if ncx_item is None:
        ncx_item = next(
            (item for item in package.manifest.values() if item.media_type == "application/x-dtbncx+xml"),
            None,
        )
    if ncx_item is None:
        return []

    ncx_path = norm_zip_path(package.base_dir, ncx_item.href)
    ncx_path, _ = split_href(ncx_path)
    root = read_xml(epub, ncx_path)
    nav_map = next((elem for elem in root.iter() if strip_ns(elem.tag) == "navMap"), None)
    if nav_map is None:
        return []
    return parse_ncx_points(nav_map, posixpath.dirname(ncx_path))


def parse_ncx_points(parent: ET.Element, base_dir: str) -> list[TocEntry]:
    entries: list[TocEntry] = []
    for point in [child for child in parent if strip_ns(child.tag) == "navPoint"]:
        title = "Untitled"
        href = ""
        children: list[TocEntry] = []
        for child in point:
            name = strip_ns(child.tag)
            if name == "navLabel":
                text_elem = next((sub for sub in child.iter() if strip_ns(sub.tag) == "text"), None)
                if text_elem is not None and text_elem.text:
                    title = text_elem.text.strip()
            elif name == "content":
                href = child.attrib.get("src", "")
            elif name == "navPoint":
                children.extend(parse_ncx_points(point, base_dir))
                break
        if href:
            entries.append(TocEntry(title=title, href=norm_zip_path(base_dir, href), children=tuple(children)))
        elif children:
            entries.extend(children)
    return entries


def text_content(elem: ET.Element) -> str:
    parts: list[str] = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        parts.append(text_content(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def flatten_toc(entries: Iterable[TocEntry], max_depth: int, depth: int = 1) -> list[TocEntry]:
    flat: list[TocEntry] = []
    for entry in entries:
        flat.append(entry)
        if depth < max_depth:
            flat.extend(flatten_toc(entry.children, max_depth, depth + 1))
    return flat


def auto_split_toc(entries: Iterable[TocEntry]) -> list[TocEntry]:
    flat: list[TocEntry] = []
    for entry in entries:
        flat.append(entry)
        if entry.children and re.match(r"^\s*(part|book|section)\b", entry.title, flags=re.IGNORECASE):
            flat.extend(TocEntry(child.title, child.href) for child in entry.children)
    return flat


def spine_paths(package: OpfPackage) -> list[str]:
    paths: list[str] = []
    for idref in package.spine_ids:
        item = package.manifest.get(idref)
        if item and item.media_type in XHTML_MEDIA_TYPES:
            path = norm_zip_path(package.base_dir, item.href)
            path, _ = split_href(path)
            paths.append(path)
    return paths


class MarkdownHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_stack: list[str] = []
        self.list_stack: list[str] = []
        self.link_stack: list[str | None] = []
        self.heading_level: int | None = None
        self.blockquote_depth = 0
        self.li_depth = 0
        self.in_pre = False
        self.in_td = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {key.lower(): value or "" for key, value in attrs}
        tag = tag.lower()
        if tag in {"head", "script", "style", "svg", "math"}:
            self.skip_stack.append(tag)
            return
        if self.skip_stack:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_level = int(tag[1])
            self.parts.append("\n\n" + "#" * self.heading_level + " ")
        elif tag == "p":
            if self.li_depth:
                self.parts.append(" ")
            elif self.blockquote_depth:
                self.parts.append("\n\n> ")
            else:
                self.parts.append("\n\n")
        elif tag == "br":
            self.parts.append("  \n")
        elif tag in {"em", "i"}:
            self.parts.append("*")
        elif tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag == "blockquote":
            self.blockquote_depth += 1
            self.parts.append("\n\n")
        elif tag in {"ul", "ol"}:
            self.list_stack.append(tag)
            self.parts.append("\n")
        elif tag == "li":
            self.li_depth += 1
            indent = "  " * max(0, len(self.list_stack) - 1)
            marker = "1." if self.list_stack and self.list_stack[-1] == "ol" else "-"
            self.parts.append(f"\n{indent}{marker} ")
        elif tag == "a":
            href = attrs_dict.get("href")
            self.link_stack.append(href if href else None)
            if href:
                self.parts.append("[")
        elif tag == "img":
            alt = attrs_dict.get("alt", "").strip()
            src = attrs_dict.get("src", "").strip()
            if src:
                self.parts.append(f"![{escape_markdown(alt)}]({src})")
        elif tag == "pre":
            self.in_pre = True
            self.parts.append("\n\n```\n")
        elif tag == "code" and not self.in_pre:
            self.parts.append("`")
        elif tag == "tr":
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            if self.in_td:
                self.parts.append(" ")
            self.parts.append("| ")
            self.in_td = True

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.skip_stack:
            if tag == self.skip_stack[-1]:
                self.skip_stack.pop()
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_level = None
            self.parts.append("\n\n")
        elif tag in {"em", "i"}:
            self.parts.append("*")
        elif tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag == "blockquote":
            self.blockquote_depth = max(0, self.blockquote_depth - 1)
        elif tag in {"ul", "ol"}:
            if self.list_stack:
                self.list_stack.pop()
            self.parts.append("\n")
        elif tag == "li":
            self.li_depth = max(0, self.li_depth - 1)
        elif tag == "a":
            href = self.link_stack.pop() if self.link_stack else None
            if href is None:
                return
            self.parts.append("]")
            if href:
                self.parts.append(f"({href})")
        elif tag == "pre":
            self.in_pre = False
            self.parts.append("\n```\n\n")
        elif tag == "code" and not self.in_pre:
            self.parts.append("`")
        elif tag in {"td", "th"}:
            self.parts.append(" ")
            self.in_td = False
        elif tag == "tr":
            self.parts.append("|")

    def handle_data(self, data: str) -> None:
        if self.skip_stack:
            return
        if self.in_pre:
            self.parts.append(data)
        else:
            collapsed = re.sub(r"\s+", " ", data)
            self.parts.append(collapsed)

    def markdown(self) -> str:
        text = "".join(self.parts)
        text = html.unescape(text)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"(?m)^> +", "> ", text)
        return text.strip() + "\n"


def escape_markdown(text: str) -> str:
    return text.replace("[", "\\[").replace("]", "\\]")


def html_to_markdown(source: bytes) -> str:
    parser = MarkdownHTMLParser()
    parser.feed(source.decode("utf-8", errors="replace"))
    parser.close()
    return parser.markdown()


def html_text(epub: zipfile.ZipFile, path: str) -> str:
    return epub.read(path).decode("utf-8", errors="replace")


def anchor_offset(source: str, fragment: str | None) -> int:
    if not fragment:
        return 0
    escaped = re.escape(fragment)
    pattern = re.compile(
        rf"<[^>]+\s(?:id|name)\s*=\s*(['\"]){escaped}\1[^>]*>",
        flags=re.IGNORECASE,
    )
    match = pattern.search(source)
    return match.start() if match else 0


def html_slice(source: str, start_fragment: str | None, end_fragment: str | None) -> str:
    start = anchor_offset(source, start_fragment)
    end = anchor_offset(source, end_fragment) if end_fragment else len(source)
    if end <= start:
        end = len(source)
    return source[start:end]


def markdown_for_html_range(
    epub: zipfile.ZipFile,
    spine: list[str],
    spine_index: dict[str, int],
    start_path: str,
    start_fragment: str,
    end_path: str | None,
    end_fragment: str,
) -> tuple[str, tuple[str, ...]]:
    start_idx = spine_index[start_path]
    end_idx = spine_index[end_path] if end_path else len(spine) - 1
    source_files = tuple(spine[start_idx:end_idx + 1])
    parts: list[str] = []

    if end_path == start_path:
        source = html_text(epub, start_path)
        parts.append(html_to_markdown(html_slice(source, start_fragment, end_fragment).encode("utf-8")))
    else:
        start_source = html_text(epub, start_path)
        parts.append(html_to_markdown(html_slice(start_source, start_fragment, None).encode("utf-8")))

        for path in spine[start_idx + 1:end_idx]:
            parts.append(html_to_markdown(epub.read(path)))

        if end_path:
            end_source = html_text(epub, end_path)
            prefix = html_slice(end_source, None, end_fragment)
            if prefix.strip():
                parts.append(html_to_markdown(prefix.encode("utf-8")))

    markdown = "\n\n".join(part.strip() for part in parts if part.strip()).strip()
    return (markdown + "\n" if markdown else ""), source_files


def fallback_title(path: str) -> str:
    stem = Path(split_href(path)[0]).stem
    stem = re.sub(r"[_-]+", " ", stem).strip()
    return stem.title() if stem else "Untitled"


def slugify(value: str, fallback: str) -> str:
    value = html.unescape(value).strip().lower()
    value = re.sub(r"[^\w\s.-]+", "", value, flags=re.UNICODE)
    value = re.sub(r"\s+", "-", value)
    value = value.strip(".-_")
    return value or fallback


def yaml_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def toc_title_markdown(entries: list[TocEntry], max_depth: int, depth: int = 0) -> str:
    lines: list[str] = []
    for entry in entries:
        indent = "  " * depth
        lines.append(f"{indent}- {entry.title} ({entry.href})")
        if entry.children and depth + 1 < max_depth:
            lines.extend(toc_title_markdown(entry.children, max_depth, depth + 1).splitlines())
    return "\n".join(lines)


def build_chapters(
    epub: zipfile.ZipFile,
    package: OpfPackage,
    toc_entries: list[TocEntry],
    toc_depth: int,
    split_by: str,
) -> tuple[list[Chapter], list[TocEntry]]:
    spine = spine_paths(package)
    if not spine:
        raise ValueError("No XHTML/HTML files found in spine")

    if split_by == "spine" or not toc_entries:
        chapters = []
        for idx, path in enumerate(spine, start=1):
            markdown = html_to_markdown(epub.read(path))
            chapters.append(Chapter(idx, fallback_title(path), path, markdown, (path,)))
        return chapters, []

    spine_set = set(spine)
    split_candidates = flatten_toc(toc_entries, toc_depth) if toc_depth > 0 else auto_split_toc(toc_entries)
    flat_toc = [
        entry for entry in split_candidates
        if split_href(entry.href)[0] in spine_set
    ]
    if not flat_toc:
        chapters = []
        for idx, path in enumerate(spine, start=1):
            markdown = html_to_markdown(epub.read(path))
            chapters.append(Chapter(idx, fallback_title(path), path, markdown, (path,)))
        return chapters, []

    spine_index = {path: idx for idx, path in enumerate(spine)}
    seen_starts: set[tuple[str, str]] = set()
    unique_entries: list[TocEntry] = []
    for entry in flat_toc:
        path, fragment = split_href(entry.href)
        key = (path, fragment)
        if key not in seen_starts:
            unique_entries.append(entry)
            seen_starts.add(key)

    chapters: list[Chapter] = []
    used_files: set[str] = set()

    first_path, _ = split_href(unique_entries[0].href)
    for path in spine[:spine_index[first_path]]:
        idx = len(chapters) + 1
        markdown = html_to_markdown(epub.read(path))
        chapters.append(Chapter(idx, fallback_title(path), path, markdown, (path,)))
        used_files.add(path)

    for idx, entry in enumerate(unique_entries, start=1):
        start_path, start_fragment = split_href(entry.href)
        if idx < len(unique_entries):
            next_path, next_fragment = split_href(unique_entries[idx].href)
        else:
            next_path, next_fragment = None, ""
        markdown, files = markdown_for_html_range(
            epub=epub,
            spine=spine,
            spine_index=spine_index,
            start_path=start_path,
            start_fragment=start_fragment,
            end_path=next_path,
            end_fragment=next_fragment,
        )
        used_files.update(files)
        chapter_index = len(chapters) + 1
        chapters.append(Chapter(chapter_index, entry.title, entry.href, markdown, files))

    toc_paths = {split_href(entry.href)[0] for entry in unique_entries}
    orphan_files = [path for path in spine if path not in used_files and path not in toc_paths]
    if orphan_files:
        for path in orphan_files:
            idx = len(chapters) + 1
            chapters.append(Chapter(idx, fallback_title(path), path, html_to_markdown(epub.read(path)), (path,)))
        chapters.sort(key=lambda chapter: spine_index[chapter.source_files[0]])
        chapters = [
            Chapter(i, chapter.title, chapter.href, chapter.markdown, chapter.source_files)
            for i, chapter in enumerate(chapters, start=1)
        ]
    split_entries = [TocEntry(entry.title, entry.href) for entry in unique_entries]
    return chapters, split_entries


def write_outputs(
    output_dir: Path,
    book_name: str,
    chapters: list[Chapter],
    toc_entries: list[TocEntry],
    toc_depth: int,
    overwrite: bool,
) -> None:
    if output_dir.exists() and overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    chapters_dir = output_dir / "chapters"
    chapters_dir.mkdir(exist_ok=True)

    index_lines = [
        f"# {book_name}",
        "",
        "## Chapters",
        "",
    ]
    for chapter in chapters:
        filename = chapter_filename(chapter)
        index_lines.append(f"- [{chapter.title}](chapters/{filename})")
    index_lines.extend(["", "## Source TOC", ""])
    if toc_entries:
        index_lines.append(toc_title_markdown(toc_entries, toc_depth))
    else:
        index_lines.append("_No usable EPUB TOC found; chapters follow spine order._")
    (output_dir / "index.md").write_text("\n".join(index_lines).strip() + "\n", encoding="utf-8")

    for chapter in chapters:
        filename = chapter_filename(chapter)
        source_list = "\n".join(f"- `{path}`" for path in chapter.source_files)
        title_yaml = yaml_string(chapter.title)
        href_yaml = yaml_string(chapter.href)
        frontmatter = textwrap.dedent(
            f"""\
            ---
            title: {title_yaml}
            index: {chapter.index}
            source_href: {href_yaml}
            ---

            # {chapter.title}

            ## Source Files

            {source_list}

            ## Text

            """
        )
        (chapters_dir / filename).write_text(frontmatter + chapter.markdown, encoding="utf-8")


def chapter_filename(chapter: Chapter) -> str:
    return f"{chapter.index:03d}-{slugify(chapter.title, f'chapter-{chapter.index:03d}')}.md"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Split an EPUB into Markdown files anchored to chapters/TOC entries.",
    )
    parser.add_argument("epub", type=Path, help="Path to the input .epub file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output directory. Defaults to ./<epub-name>-markdown",
    )
    parser.add_argument(
        "--split-by",
        choices=("toc", "spine"),
        default="toc",
        help="Use EPUB TOC entries or raw spine files as chapter boundaries.",
    )
    parser.add_argument(
        "--toc-depth",
        type=int,
        default=0,
        help="TOC depth to use as split anchors. 0 means auto; 1 means top-level entries.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Delete the output directory before writing.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    epub_path: Path = args.epub
    if not epub_path.exists():
        print(f"EPUB not found: {epub_path}", file=sys.stderr)
        return 2
    if args.toc_depth < 0:
        print("--toc-depth must be >= 0", file=sys.stderr)
        return 2

    output_dir = args.output or Path(f"{epub_path.stem}-markdown")
    book_name = epub_path.stem

    try:
        with zipfile.ZipFile(epub_path) as epub:
            opf_path = find_opf_path(epub)
            package = parse_opf(epub, opf_path)
            toc_entries = parse_epub3_nav(epub, package) or parse_epub2_ncx(epub, package)
            chapters, effective_toc = build_chapters(
                epub=epub,
                package=package,
                toc_entries=toc_entries,
                toc_depth=args.toc_depth,
                split_by=args.split_by,
            )
        write_outputs(
            output_dir=output_dir,
            book_name=book_name,
            chapters=chapters,
            toc_entries=effective_toc or toc_entries,
            toc_depth=args.toc_depth,
            overwrite=args.overwrite,
        )
    except (zipfile.BadZipFile, ET.ParseError, OSError, ValueError) as exc:
        print(f"Failed to convert EPUB: {exc}", file=sys.stderr)
        return 1

    print(f"Wrote {len(chapters)} chapter files to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
