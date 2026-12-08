#!/usr/bin/env python3
"""Генератор HTML-шпаргалок для защиты лабораторных работ («код слева — объяснение справа»).

Использует только стандартную библиотеку Python.
Подсветка синтаксиса в итоговом HTML подключается через highlight.js (CDN).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HIGHLIGHT_JS_VERSION = "11.9.0"
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")


class GuideValidationError(Exception):
    """Ошибка валидации входных файлов или структуры JSON."""


@dataclass(frozen=True)
class Complexity:
    time: str
    space: str
    comment: str


@dataclass(frozen=True)
class CodeBlock:
    start_line: int
    end_line: int
    title: str
    what: str
    why: str
    is_gap: bool = False


@dataclass(frozen=True)
class QAItem:
    question: str
    answer: str


@dataclass(frozen=True)
class GuideData:
    title: str
    tldr: str
    complexity: Complexity | None
    blocks: list[CodeBlock]
    qa: list[QAItem]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Собирает единый HTML-файл (шпаргалку для защиты лабораторной) "
            "из исходного кода и JSON-файла с разбором."
        )
    )
    parser.add_argument(
        "--code",
        required=True,
        type=Path,
        help="Путь к файлу с исходным кодом.",
    )
    parser.add_argument(
        "--data",
        required=True,
        type=Path,
        help="Путь к JSON-файлу с объяснениями.",
    )
    parser.add_argument(
        "--out",
        default=Path("guide.html"),
        type=Path,
        help="Путь к итоговому HTML-файлу (по умолчанию: guide.html).",
    )
    parser.add_argument(
        "--lang",
        default=None,
        help="Язык программирования для подсветки highlight.js (например: cpp, python, java).",
    )
    return parser.parse_args(argv)


def read_source_code(path: Path) -> list[str]:
    if not path.exists():
        raise GuideValidationError(f"Файл с исходным кодом не найден: {path}")
    if not path.is_file():
        raise GuideValidationError(f"Указанный путь к коду не является файлом: {path}")
    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise GuideValidationError(
            f"Не удалось прочитать файл с кодом '{path}' в кодировке UTF-8: {exc}"
        ) from exc
    except OSError as exc:
        raise GuideValidationError(f"Ошибка чтения файла с кодом '{path}': {exc}") from exc

    return content.splitlines()


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_str(value: Any, field_name: str, default: str = "") -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise GuideValidationError(
            f"Поле '{field_name}' должно быть строкой, получено: {type(value).__name__}"
        )
    return value


def load_and_validate_json(
    path: Path, total_lines: int, fallback_title: str
) -> GuideData:
    if not path.exists():
        raise GuideValidationError(f"JSON-файл с разбором не найден: {path}")
    if not path.is_file():
        raise GuideValidationError(f"Указанный путь к JSON не является файлом: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise GuideValidationError(
            f"Не удалось прочитать JSON-файл '{path}' в кодировке UTF-8: {exc}"
        ) from exc
    except OSError as exc:
        raise GuideValidationError(f"Ошибка чтения JSON-файла '{path}': {exc}") from exc

    return parse_and_validate_json_str(
        raw_text=raw_text,
        total_lines=total_lines,
        fallback_title=fallback_title,
        source_label=f"в файле '{path}'",
    )


def parse_and_validate_json_str(
    raw_text: str,
    total_lines: int,
    fallback_title: str,
    source_label: str = "",
) -> GuideData:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        where = f" {source_label}" if source_label else ""
        raise GuideValidationError(
            f"Битый JSON{where} (строка {exc.lineno}, столбец {exc.colno}): {exc.msg}"
        ) from exc

    if not isinstance(payload, dict):
        raise GuideValidationError("Корневой элемент JSON должен быть объектом ({...}).")

    title = _require_str(payload.get("title"), "title", default="").strip() or fallback_title
    tldr = _require_str(payload.get("tldr"), "tldr", default="").strip()

    complexity: Complexity | None = None
    raw_complexity = payload.get("complexity")
    if raw_complexity is not None:
        if not isinstance(raw_complexity, dict):
            raise GuideValidationError("Поле 'complexity' должно быть JSON-объектом.")
        c_time = _require_str(raw_complexity.get("time"), "complexity.time", default="").strip()
        c_space = _require_str(raw_complexity.get("space"), "complexity.space", default="").strip()
        c_comment = _require_str(
            raw_complexity.get("comment"), "complexity.comment", default=""
        ).strip()
        if c_time or c_space or c_comment:
            complexity = Complexity(time=c_time, space=c_space, comment=c_comment)

    raw_blocks = payload.get("blocks", [])
    if not isinstance(raw_blocks, list):
        raise GuideValidationError("Поле 'blocks' должно быть массивом объектов.")

    blocks: list[CodeBlock] = []
    for idx, item in enumerate(raw_blocks, start=1):
        if not isinstance(item, dict):
            raise GuideValidationError(f"Элемент blocks[{idx - 1}] должен быть JSON-объектом.")

        start_line = item.get("start_line")
        end_line = item.get("end_line")
        block_title = _require_str(
            item.get("title"), f"blocks[{idx - 1}].title", default=f"Блок {idx}"
        ).strip() or f"Блок {idx}"

        if not _is_strict_int(start_line):
            raise GuideValidationError(
                f"Блок #{idx} ('{block_title}'): поле 'start_line' должно быть целым числом."
            )
        if not _is_strict_int(end_line):
            raise GuideValidationError(
                f"Блок #{idx} ('{block_title}'): поле 'end_line' должно быть целым числом."
            )

        if start_line < 1:
            raise GuideValidationError(
                f"Блок #{idx} ('{block_title}'): start_line ({start_line}) не может быть меньше 1."
            )
        if end_line < start_line:
            raise GuideValidationError(
                f"Блок #{idx} ('{block_title}'): end_line ({end_line}) меньше start_line ({start_line})."
            )
        if end_line > total_lines:
            raise GuideValidationError(
                f"Блок #{idx} ('{block_title}'): end_line ({end_line}) выходит за пределы файла "
                f"(всего строк в коде: {total_lines})."
            )

        what = _require_str(item.get("what"), f"blocks[{idx - 1}].what", default="").strip()
        why = _require_str(item.get("why"), f"blocks[{idx - 1}].why", default="").strip()

        blocks.append(
            CodeBlock(
                start_line=start_line,
                end_line=end_line,
                title=block_title,
                what=what,
                why=why,
                is_gap=False,
            )
        )

    raw_qa = payload.get("qa", [])
    if not isinstance(raw_qa, list):
        raise GuideValidationError("Поле 'qa' должно быть массивом объектов.")

    qa_items: list[QAItem] = []
    for idx, item in enumerate(raw_qa, start=1):
        if not isinstance(item, dict):
            raise GuideValidationError(f"Элемент qa[{idx - 1}] должен быть JSON-объектом.")
        q_text = _require_str(item.get("q"), f"qa[{idx - 1}].q", default="").strip()
        a_text = _require_str(item.get("a"), f"qa[{idx - 1}].a", default="").strip()
        if not q_text and not a_text:
            continue
        if not q_text or not a_text:
            raise GuideValidationError(
                f"Элемент qa[{idx - 1}] должен содержать непустые поля 'q' и 'a'."
            )
        qa_items.append(QAItem(question=q_text, answer=a_text))

    ordered_segments = build_ordered_segments(blocks, total_lines)
    return GuideData(
        title=title,
        tldr=tldr,
        complexity=complexity,
        blocks=ordered_segments,
        qa=qa_items,
    )


def build_ordered_segments(blocks: list[CodeBlock], total_lines: int) -> list[CodeBlock]:
    """Сортирует блоки по номеру строки, проверяет пересечения и заполняет зазоры."""
    sorted_blocks = sorted(blocks, key=lambda b: (b.start_line, b.end_line))

    for prev, curr in zip(sorted_blocks, sorted_blocks[1:]):
        if curr.start_line <= prev.end_line:
            raise GuideValidationError(
                f"Обнаружено пересечение блоков: '{prev.title}' (строки {prev.start_line}–{prev.end_line}) "
                f"и '{curr.title}' (строки {curr.start_line}–{curr.end_line})."
            )

    if total_lines == 0:
        return []

    segments: list[CodeBlock] = []
    cursor = 1

    for block in sorted_blocks:
        if block.start_line > cursor:
            segments.append(
                CodeBlock(
                    start_line=cursor,
                    end_line=block.start_line - 1,
                    title="",
                    what="",
                    why="",
                    is_gap=True,
                )
            )
        segments.append(block)
        cursor = block.end_line + 1

    if cursor <= total_lines:
        segments.append(
            CodeBlock(
                start_line=cursor,
                end_line=total_lines,
                title="",
                what="",
                why="",
                is_gap=True,
            )
        )

    return segments


def format_rich_text(text: str) -> str:
    """Экранирует HTML, оформляет инлайн-код в обратных кавычках и сохраняет переносы строк."""
    escaped = html.escape(text, quote=True)
    escaped = INLINE_CODE_RE.sub(r'<code class="inline-code">\1</code>', escaped)
    return escaped.replace("\n", "<br>")


def format_line_range(start_line: int, end_line: int) -> str:
    if start_line == end_line:
        return f"Строка {start_line}"
    return f"Строки {start_line}–{end_line}"


def render_header(
    guide: GuideData, source_name: str, total_lines: int, lang: str | None
) -> str:
    title_html = html.escape(guide.title, quote=True)
    source_html = html.escape(source_name, quote=True)
    lang_badge = (
        f'<span class="meta-pill meta-pill--lang">{html.escape(lang, quote=True)}</span>'
        if lang
        else '<span class="meta-pill meta-pill--lang" id="detected-lang-badge">auto</span>'
    )

    tldr_html = ""
    if guide.tldr:
        tldr_html = f"""
      <div class="tldr-box">
        <div class="tldr-label">TL;DR — Суть программы</div>
        <div class="tldr-text">{format_rich_text(guide.tldr)}</div>
      </div>"""

    complexity_html = ""
    if guide.complexity:
        pills: list[str] = []
        if guide.complexity.time:
            pills.append(
                f"""
          <div class="complexity-pill complexity-pill--time">
            <span class="complexity-pill__label">Time</span>
            <code class="complexity-pill__value">{html.escape(guide.complexity.time, quote=True)}</code>
          </div>"""
            )
        if guide.complexity.space:
            pills.append(
                f"""
          <div class="complexity-pill complexity-pill--space">
            <span class="complexity-pill__label">Space</span>
            <code class="complexity-pill__value">{html.escape(guide.complexity.space, quote=True)}</code>
          </div>"""
            )
        comment_html = (
            f'<p class="complexity-comment">{format_rich_text(guide.complexity.comment)}</p>'
            if guide.complexity.comment
            else ""
        )
        complexity_html = f"""
      <div class="complexity-section">
        <div class="complexity-pills">{''.join(pills)}
        </div>
        {comment_html}
      </div>"""

    return f"""  <header class="header-card">
    <div class="header-top">
      <div class="header-meta">
        <span class="meta-pill">{source_html}</span>
        <span class="meta-pill">{total_lines} строк</span>
        {lang_badge}
      </div>
      <button type="button" class="action-btn no-print" onclick="window.print()">
        Печать / PDF
      </button>
    </div>
    <h1 class="guide-title">{title_html}</h1>{tldr_html}{complexity_html}
  </header>"""


def render_code_row(block: CodeBlock, lines: list[str], lang: str | None) -> str:
    block_lines = lines[block.start_line - 1 : block.end_line]
    escaped_code = html.escape("\n".join(block_lines), quote=True)
    line_numbers_html = "".join(
        f"<span>{num}</span>" for num in range(block.start_line, block.end_line + 1)
    )

    code_class = f' class="language-{html.escape(lang, quote=True)}"' if lang else ""
    row_class = "guide-row guide-row--gap" if block.is_gap else "guide-row"

    code_cell = f"""      <div class="code-cell">
        <div class="code-scroll" data-start-line="{block.start_line}">
          <div class="line-numbers" aria-hidden="true">{line_numbers_html}</div>
          <pre class="code-pre"><code{code_class}>{escaped_code}</code></pre>
        </div>
      </div>"""

    if block.is_gap:
        explain_cell = '      <div class="explain-cell explain-cell--empty" aria-hidden="true"></div>'
    else:
        sections: list[str] = []
        if block.what:
            sections.append(
                f"""          <div class="explain-part explain-part--what">
            <div class="explain-part__label">Что делает</div>
            <div class="explain-part__body">{format_rich_text(block.what)}</div>
          </div>"""
            )
        if block.why:
            sections.append(
                f"""          <div class="explain-part explain-part--why">
            <div class="explain-part__label">Зачем нужно</div>
            <div class="explain-part__body">{format_rich_text(block.why)}</div>
          </div>"""
            )

        explain_cell = f"""      <div class="explain-cell">
        <div class="explain-header">
          <h2 class="explain-title">{html.escape(block.title, quote=True)}</h2>
          <span class="line-range-badge">{format_line_range(block.start_line, block.end_line)}</span>
        </div>
        <div class="explain-parts">{''.join(sections)}
        </div>
      </div>"""

    return f"""    <section class="{row_class}">
{code_cell}
{explain_cell}
    </section>"""


def render_qa_section(qa_items: list[QAItem]) -> str:
    if not qa_items:
        return ""

    cards: list[str] = []
    for idx, item in enumerate(qa_items, start=1):
        cards.append(
            f"""      <details class="qa-card">
        <summary class="qa-summary">
          <span class="qa-badge qa-badge--q">Q{idx}</span>
          <span class="qa-question">{format_rich_text(item.question)}</span>
          <span class="qa-chevron" aria-hidden="true"></span>
        </summary>
        <div class="qa-answer-wrap">
          <span class="qa-badge qa-badge--a">Ответ</span>
          <div class="qa-answer">{format_rich_text(item.answer)}</div>
        </div>
      </details>"""
        )

    return f"""  <section class="qa-section" aria-labelledby="qa-heading">
    <div class="qa-section-header">
      <div class="qa-heading-group">
        <h2 id="qa-heading" class="qa-heading">Вопросы на засыпку</h2>
        <span class="meta-pill">{len(qa_items)}</span>
      </div>
      <button type="button" class="action-btn no-print" id="toggle-qa-btn" data-expanded="false">
        Раскрыть все
      </button>
    </div>
    <div class="qa-list">
{chr(10).join(cards)}
    </div>
  </section>"""


def render_html(
    guide: GuideData, lines: list[str], source_name: str, lang: str | None
) -> str:
    header_html = render_header(guide, source_name, len(lines), lang)
    rows_html = "\n".join(render_code_row(block, lines, lang) for block in guide.blocks)
    if not rows_html:
        rows_html = """    <section class="guide-row">
      <div class="code-cell"><div class="empty-code-notice">Файл с исходным кодом пуст.</div></div>
      <div class="explain-cell explain-cell--empty"></div>
    </section>"""
    qa_html = render_qa_section(guide.qa)

    page_title = html.escape(guide.title, quote=True)
    lang_attr = html.escape(lang, quote=True) if lang else ""

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{page_title} — Шпаргалка для защиты</title>
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/{HIGHLIGHT_JS_VERSION}/styles/github-dark.min.css" media="screen">
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/{HIGHLIGHT_JS_VERSION}/styles/github.min.css" media="print">
  <style>
    :root {{
      --bg-page: #f1f5f9;
      --bg-surface: #ffffff;
      --bg-subtle: #f8fafc;
      --bg-code: #0d1117;
      --bg-code-gutter: #0d1117;
      --border-light: #e2e8f0;
      --border-code: #21262d;
      --text-primary: #0f172a;
      --text-secondary: #334155;
      --text-muted: #64748b;
      --text-code: #e6edf3;
      --text-gutter: #6e7681;
      --accent-blue: #2563eb;
      --accent-blue-bg: #eff6ff;
      --accent-amber: #d97706;
      --accent-amber-bg: #fffbeb;
      --accent-emerald: #059669;
      --accent-emerald-bg: #ecfdf5;
      --radius-lg: 14px;
      --radius-md: 10px;
      --radius-sm: 6px;
      --shadow-card: 0 1px 3px rgba(15, 23, 42, 0.06), 0 4px 16px rgba(15, 23, 42, 0.04);
      --font-sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --font-mono: "JetBrains Mono", "Fira Code", "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
      --code-font-size: 13.5px;
      --code-line-height: 1.6;
    }}

    *, *::before, *::after {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      padding: 24px 18px 56px;
      background: var(--bg-page);
      color: var(--text-primary);
      font-family: var(--font-sans);
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }}

    .page-container {{
      max-width: 1440px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 24px;
    }}

    /* ===== Header ===== */
    .header-card {{
      background: var(--bg-surface);
      border: 1px solid var(--border-light);
      border-top: 4px solid var(--accent-blue);
      border-radius: var(--radius-lg);
      padding: 24px 28px;
      box-shadow: var(--shadow-card);
    }}

    .header-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }}

    .header-meta {{
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .meta-pill {{
      display: inline-flex;
      align-items: center;
      padding: 3px 10px;
      border-radius: 999px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-light);
      color: var(--text-muted);
      font-size: 12.5px;
      font-weight: 600;
      font-family: var(--font-mono);
    }}

    .meta-pill--lang {{
      color: var(--accent-blue);
      background: var(--accent-blue-bg);
      border-color: #bfdbfe;
      text-transform: lowercase;
    }}

    .action-btn {{
      appearance: none;
      border: 1px solid var(--border-light);
      background: var(--bg-surface);
      color: var(--text-secondary);
      border-radius: var(--radius-sm);
      padding: 6px 13px;
      font-size: 13px;
      font-weight: 600;
      font-family: var(--font-sans);
      cursor: pointer;
      transition: background 0.15s ease, border-color 0.15s ease, color 0.15s ease;
    }}

    .action-btn:hover {{
      background: var(--bg-subtle);
      border-color: #cbd5e1;
      color: var(--text-primary);
    }}

    .guide-title {{
      margin: 0;
      font-size: clamp(1.5rem, 2.6vw, 2.05rem);
      font-weight: 800;
      letter-spacing: -0.02em;
      color: var(--text-primary);
      line-height: 1.25;
    }}

    .tldr-box {{
      margin-top: 18px;
      padding: 14px 18px;
      border-radius: var(--radius-md);
      background: var(--accent-blue-bg);
      border-left: 4px solid var(--accent-blue);
    }}

    .tldr-label {{
      font-size: 11.5px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--accent-blue);
      margin-bottom: 4px;
    }}

    .tldr-text {{
      color: var(--text-primary);
      font-size: 15px;
    }}

    .complexity-section {{
      margin-top: 18px;
      padding-top: 16px;
      border-top: 1px solid var(--border-light);
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}

    .complexity-pills {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }}

    .complexity-pill {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 6px 12px;
      border-radius: var(--radius-sm);
      border: 1px solid var(--border-light);
      font-size: 13.5px;
    }}

    .complexity-pill--time {{
      background: #eef2ff;
      border-color: #c7d2fe;
      color: #3730a3;
    }}

    .complexity-pill--space {{
      background: var(--accent-emerald-bg);
      border-color: #a7f3d0;
      color: #065f46;
    }}

    .complexity-pill__label {{
      font-size: 11.5px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      opacity: 0.85;
    }}

    .complexity-pill__value {{
      font-family: var(--font-mono);
      font-weight: 700;
      font-size: 13.5px;
    }}

    .complexity-comment {{
      margin: 0;
      color: var(--text-secondary);
      font-size: 14px;
    }}

    /* ===== Main 2-Column Grid ===== */
    .guide-body {{
      background: var(--bg-surface);
      border: 1px solid var(--border-light);
      border-radius: var(--radius-lg);
      overflow: hidden;
      box-shadow: var(--shadow-card);
    }}

    .guide-columns-head {{
      display: grid;
      grid-template-columns: minmax(0, 55%) minmax(0, 45%);
      border-bottom: 1px solid var(--border-light);
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }}

    .guide-columns-head__code {{
      background: #161b22;
      color: #8b949e;
      padding: 10px 18px;
      border-bottom: 1px solid var(--border-code);
    }}

    .guide-columns-head__explain {{
      background: var(--bg-subtle);
      color: var(--text-muted);
      padding: 10px 22px;
    }}

    .guide-row {{
      display: grid;
      grid-template-columns: minmax(0, 55%) minmax(0, 45%);
      align-items: stretch;
    }}

    .guide-row + .guide-row .code-cell {{
      border-top: 1px solid var(--border-code);
    }}

    .guide-row + .guide-row .explain-cell {{
      border-top: 1px solid var(--border-light);
    }}

    .guide-row--gap .code-cell {{
      border-top-style: dashed;
    }}

    /* ===== Left Column: Code ===== */
    .code-cell {{
      background: var(--bg-code);
      color: var(--text-code);
      min-width: 0;
      display: flex;
      flex-direction: column;
    }}

    .code-scroll {{
      display: flex;
      align-items: stretch;
      overflow-x: auto;
      padding: 14px 0;
      font-family: var(--font-mono);
      font-size: var(--code-font-size);
      line-height: var(--code-line-height);
      tab-size: 4;
    }}

    /* Static fallback (before JS / no JS) */
    .line-numbers {{
      flex: 0 0 auto;
      display: flex;
      flex-direction: column;
      align-items: flex-end;
      padding: 0 14px 0 16px;
      color: var(--text-gutter);
      background: var(--bg-code-gutter);
      border-right: 1px solid var(--border-code);
      user-select: none;
      -webkit-user-select: none;
      min-width: 52px;
    }}

    .code-pre {{
      margin: 0;
      padding: 0 18px 0 16px;
      flex: 1 1 auto;
      min-width: 0;
      font-family: inherit;
      font-size: inherit;
      line-height: inherit;
      white-space: pre;
      background: transparent;
    }}

    .code-pre code,
    .code-pre code.hljs {{
      font-family: inherit;
      font-size: inherit;
      line-height: inherit;
      padding: 0;
      background: transparent;
      color: inherit;
      display: block;
    }}

    /* Enhanced line-by-line view rendered by JS */
    .code-lines,
    .code-lines.hljs {{
      display: table;
      width: 100%;
      border-collapse: collapse;
      background: transparent;
      padding: 0;
      color: inherit;
    }}

    .code-line {{
      display: table-row;
    }}

    .code-line:hover {{
      background: rgba(148, 163, 184, 0.08);
    }}

    .ln {{
      display: table-cell;
      width: 1%;
      min-width: 52px;
      padding: 0 14px 0 16px;
      text-align: right;
      vertical-align: top;
      color: var(--text-gutter);
      background: var(--bg-code-gutter);
      border-right: 1px solid var(--border-code);
      user-select: none;
      -webkit-user-select: none;
      position: sticky;
      left: 0;
    }}

    .lc {{
      display: table-cell;
      padding: 0 18px 0 16px;
      white-space: pre;
      vertical-align: top;
      min-height: calc(var(--code-font-size) * var(--code-line-height));
    }}

    .empty-code-notice {{
      padding: 20px;
      color: var(--text-gutter);
      font-family: var(--font-mono);
      font-size: 13px;
    }}

    /* ===== Right Column: Explanation ===== */
    .explain-cell {{
      background: var(--bg-surface);
      padding: 18px 22px;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}

    .explain-cell--empty {{
      background: var(--bg-subtle);
      padding: 0;
    }}

    .explain-header {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 10px;
    }}

    .explain-title {{
      margin: 0;
      font-size: 16px;
      font-weight: 750;
      color: var(--text-primary);
      line-height: 1.35;
    }}

    .line-range-badge {{
      flex: 0 0 auto;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-light);
      color: var(--text-muted);
      font-family: var(--font-mono);
      font-size: 11.5px;
      font-weight: 600;
      white-space: nowrap;
    }}

    .explain-parts {{
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}

    .explain-part {{
      padding: 10px 13px;
      border-radius: var(--radius-sm);
      border-left: 3px solid transparent;
      font-size: 14px;
      color: var(--text-secondary);
    }}

    .explain-part--what {{
      background: #f8fafc;
      border-left-color: var(--accent-blue);
    }}

    .explain-part--why {{
      background: var(--accent-amber-bg);
      border-left-color: var(--accent-amber);
    }}

    .explain-part__label {{
      font-size: 11px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      margin-bottom: 4px;
    }}

    .explain-part--what .explain-part__label {{
      color: var(--accent-blue);
    }}

    .explain-part--why .explain-part__label {{
      color: #b45309;
    }}

    .explain-part__body {{
      color: var(--text-primary);
      overflow-wrap: break-word;
    }}

    .inline-code {{
      font-family: var(--font-mono);
      font-size: 0.88em;
      padding: 1px 5px;
      border-radius: 4px;
      background: rgba(15, 23, 42, 0.07);
      color: #0f172a;
      border: 1px solid rgba(15, 23, 42, 0.08);
    }}

    /* ===== Q&A Section ===== */
    .qa-section {{
      background: var(--bg-surface);
      border: 1px solid var(--border-light);
      border-radius: var(--radius-lg);
      padding: 24px 28px;
      box-shadow: var(--shadow-card);
    }}

    .qa-section-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }}

    .qa-heading-group {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}

    .qa-heading {{
      margin: 0;
      font-size: 1.25rem;
      font-weight: 800;
      color: var(--text-primary);
    }}

    .qa-list {{
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}

    .qa-card {{
      border: 1px solid var(--border-light);
      border-radius: var(--radius-md);
      background: var(--bg-surface);
      overflow: hidden;
      transition: border-color 0.15s ease;
    }}

    .qa-card[open] {{
      border-color: #bfdbfe;
    }}

    .qa-summary {{
      list-style: none;
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 14px 16px;
      cursor: pointer;
      font-weight: 650;
      color: var(--text-primary);
      background: var(--bg-subtle);
      user-select: none;
    }}

    .qa-summary::-webkit-details-marker {{
      display: none;
    }}

    .qa-summary:hover {{
      background: #f1f5f9;
    }}

    .qa-question {{
      flex: 1 1 auto;
      font-size: 14.5px;
    }}

    .qa-chevron {{
      flex: 0 0 auto;
      width: 9px;
      height: 9px;
      border-right: 2px solid var(--text-muted);
      border-bottom: 2px solid var(--text-muted);
      transform: rotate(45deg);
      transition: transform 0.18s ease;
      margin-right: 4px;
    }}

    .qa-card[open] .qa-chevron {{
      transform: rotate(-135deg);
    }}

    .qa-badge {{
      flex: 0 0 auto;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 2px 8px;
      border-radius: var(--radius-sm);
      font-size: 11.5px;
      font-weight: 800;
      font-family: var(--font-mono);
    }}

    .qa-badge--q {{
      background: var(--accent-blue-bg);
      color: var(--accent-blue);
      border: 1px solid #bfdbfe;
    }}

    .qa-badge--a {{
      background: var(--accent-emerald-bg);
      color: var(--accent-emerald);
      border: 1px solid #a7f3d0;
      align-self: flex-start;
      margin-top: 2px;
    }}

    .qa-answer-wrap {{
      display: flex;
      gap: 12px;
      padding: 14px 16px;
      border-top: 1px solid var(--border-light);
      background: var(--bg-surface);
      font-size: 14.5px;
      color: var(--text-secondary);
    }}

    .qa-answer {{
      flex: 1 1 auto;
      color: var(--text-primary);
    }}

    /* ===== Responsive (< 768px) ===== */
    @media (max-width: 768px) {{
      body {{
        padding: 12px 10px 36px;
      }}

      .header-card,
      .qa-section {{
        padding: 18px 16px;
      }}

      .guide-columns-head {{
        display: none;
      }}

      .guide-row {{
        grid-template-columns: 1fr;
      }}

      .guide-row + .guide-row {{
        border-top: 2px solid var(--border-light);
      }}

      .guide-row + .guide-row .explain-cell {{
        border-top: 1px solid var(--border-light);
      }}

      .guide-row--gap .explain-cell--empty {{
        display: none;
      }}

      .explain-cell {{
        padding: 16px;
      }}

      .qa-answer-wrap {{
        flex-direction: column;
        gap: 8px;
      }}
    }}

    /* ===== Print / PDF Styles ===== */
    @media print {{
      @page {{
        size: A4;
        margin: 10mm;
      }}

      * {{
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
      }}

      body {{
        background: #ffffff;
        color: #0f172a;
        padding: 0;
        font-size: 9.5pt;
        line-height: 1.45;
      }}

      .no-print {{
        display: none !important;
      }}

      .page-container {{
        max-width: 100%;
        gap: 12px;
      }}

      .header-card,
      .guide-body,
      .qa-section {{
        box-shadow: none;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
      }}

      .header-card,
      .qa-section {{
        padding: 14px 16px;
        break-inside: avoid;
        page-break-inside: avoid;
      }}

      .guide-body {{
        overflow: visible;
      }}

      .guide-columns-head {{
        display: grid !important;
        grid-template-columns: minmax(0, 55%) minmax(0, 45%) !important;
        font-size: 8pt;
      }}

      .guide-columns-head__code {{
        background: #f1f5f9;
        color: #334155;
        border-right: 1px solid #cbd5e1;
        border-bottom: none;
        padding: 6px 10px;
      }}

      .guide-columns-head__explain {{
        background: #f8fafc;
        color: #334155;
        padding: 6px 12px;
      }}

      .guide-row {{
        display: grid !important;
        grid-template-columns: minmax(0, 55%) minmax(0, 45%) !important;
        break-inside: avoid;
        page-break-inside: avoid;
      }}

      .guide-row + .guide-row .code-cell,
      .guide-row + .guide-row .explain-cell {{
        border-top: 1px solid #cbd5e1;
      }}

      .code-cell {{
        background: #ffffff !important;
        color: #1e293b !important;
        border-right: 1px solid #cbd5e1;
      }}

      .code-scroll {{
        overflow: visible;
        padding: 8px 0;
        font-size: 8pt;
        line-height: 1.45;
      }}

      .line-numbers,
      .ln {{
        background: #f8fafc !important;
        color: #64748b !important;
        border-right: 1px solid #e2e8f0 !important;
        min-width: 34px;
        padding: 0 8px 0 8px;
        position: static;
      }}

      .code-pre,
      .lc {{
        padding: 0 10px 0 8px;
        white-space: pre-wrap !important;
        overflow-wrap: anywhere;
        word-break: break-word;
      }}

      .code-line:hover {{
        background: transparent;
      }}

      .explain-cell {{
        padding: 10px 12px;
        gap: 8px;
        background: #ffffff !important;
      }}

      .explain-cell--empty {{
        display: block !important;
        background: #fafafa !important;
      }}

      .explain-title {{
        font-size: 10pt;
      }}

      .explain-part {{
        padding: 6px 9px;
        font-size: 8.8pt;
      }}

      .qa-section {{
        break-inside: auto;
        page-break-inside: auto;
      }}

      .qa-card {{
        break-inside: avoid;
        page-break-inside: avoid;
        border-color: #cbd5e1;
      }}

      .qa-summary {{
        padding: 8px 12px;
        background: #f8fafc;
      }}

      .qa-chevron {{
        display: none;
      }}

      .qa-answer-wrap {{
        padding: 8px 12px;
        font-size: 9pt;
      }}
    }}
  </style>
</head>
<body>
  <div class="page-container" id="guide-root" data-lang="{lang_attr}">
{header_html}

  <main class="guide-body" aria-label="Построчный разбор кода">
    <div class="guide-columns-head" aria-hidden="true">
      <div class="guide-columns-head__code">Исходный код</div>
      <div class="guide-columns-head__explain">Разбор и объяснение</div>
    </div>
{rows_html}
  </main>
{qa_html}
  </div>

  <script src="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/{HIGHLIGHT_JS_VERSION}/highlight.min.js"></script>
  <script>
    (function () {{
      function splitHighlightedLines(htmlStr) {{
        const rawLines = htmlStr.split('\\n');
        const openTags = [];
        const tagRegex = /<\\/?span(?:\\s+[^>]*)?>/gi;

        return rawLines.map(function (line) {{
          const prefix = openTags.join('');
          tagRegex.lastIndex = 0;
          let match;
          while ((match = tagRegex.exec(line)) !== null) {{
            if (match[0].startsWith('</')) {{
              openTags.pop();
            }} else {{
              openTags.push(match[0]);
            }}
          }}
          const suffix = '</span>'.repeat(openTags.length);
          return prefix + line + suffix;
        }});
      }}

      const root = document.getElementById('guide-root');
      const explicitLang = root ? (root.dataset.lang || '').trim() : '';
      const containers = Array.from(document.querySelectorAll('.code-scroll'));

      let resolvedLang = explicitLang;
      if (window.hljs && !resolvedLang && containers.length > 0) {{
        const fullCode = containers
          .map(function (el) {{
            const codeEl = el.querySelector('code');
            return codeEl ? codeEl.textContent : '';
          }})
          .join('\\n');

        if (fullCode.trim()) {{
          const detected = window.hljs.highlightAuto(fullCode);
          if (detected && detected.language) {{
            resolvedLang = detected.language;
            const badge = document.getElementById('detected-lang-badge');
            if (badge) {{
              badge.textContent = resolvedLang;
            }}
          }}
        }}
      }}

      containers.forEach(function (container) {{
        const codeEl = container.querySelector('code');
        if (!codeEl) return;

        const startLine = parseInt(container.dataset.startLine || '1', 10);
        const rawCode = codeEl.textContent || '';
        let highlightedHtml = codeEl.innerHTML;

        if (window.hljs) {{
          try {{
            if (resolvedLang && window.hljs.getLanguage(resolvedLang)) {{
              highlightedHtml = window.hljs.highlight(rawCode, {{
                language: resolvedLang,
                ignoreIllegals: true
              }}).value;
            }} else {{
              highlightedHtml = window.hljs.highlightAuto(rawCode).value;
            }}
          }} catch (err) {{
            highlightedHtml = codeEl.innerHTML;
          }}
        }}

        const linesHtml = splitHighlightedLines(highlightedHtml);
        const table = document.createElement('div');
        table.className = 'code-lines hljs';

        linesHtml.forEach(function (lineHtml, index) {{
          const row = document.createElement('div');
          row.className = 'code-line';

          const ln = document.createElement('span');
          ln.className = 'ln';
          ln.setAttribute('aria-hidden', 'true');
          ln.textContent = String(startLine + index);

          const lc = document.createElement('span');
          lc.className = 'lc';
          lc.innerHTML = lineHtml;
          if (lc.textContent.length === 0) {{
            lc.textContent = ' ';
          }}

          row.appendChild(ln);
          row.appendChild(lc);
          table.appendChild(row);
        }});

        container.innerHTML = '';
        container.appendChild(table);
      }});

      const toggleBtn = document.getElementById('toggle-qa-btn');
      const detailsList = Array.from(document.querySelectorAll('.qa-card'));
      if (toggleBtn && detailsList.length > 0) {{
        toggleBtn.addEventListener('click', function () {{
          const expanded = toggleBtn.dataset.expanded === 'true';
          const nextState = !expanded;
          detailsList.forEach(function (d) {{
            d.open = nextState;
          }});
          toggleBtn.dataset.expanded = String(nextState);
          toggleBtn.textContent = nextState ? 'Свернуть все' : 'Раскрыть все';
        }});
      }}

      let prevOpenStates = null;
      window.addEventListener('beforeprint', function () {{
        prevOpenStates = detailsList.map(function (d) {{ return d.open; }});
        detailsList.forEach(function (d) {{ d.open = true; }});
      }});
      window.addEventListener('afterprint', function () {{
        if (!prevOpenStates) return;
        detailsList.forEach(function (d, i) {{ d.open = Boolean(prevOpenStates[i]); }});
        prevOpenStates = null;
      }});
    }})();
  </script>
</body>
</html>
"""


def build_html_from_strings(
    code_text: str,
    json_text: str,
    source_name: str = "snippet",
    lang: str | None = None,
) -> str:
    """Генерирует итоговый HTML напрямую из строк кода и JSON (используется в GUI)."""
    lines = code_text.splitlines()
    if not json_text.strip():
        guide = GuideData(
            title=source_name,
            tldr="",
            complexity=None,
            blocks=build_ordered_segments([], len(lines)),
            qa=[],
        )
    else:
        guide = parse_and_validate_json_str(
            raw_text=json_text,
            total_lines=len(lines),
            fallback_title=source_name,
        )
    return render_html(guide=guide, lines=lines, source_name=source_name, lang=lang)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        lines = read_source_code(args.code)
        guide = load_and_validate_json(
            path=args.data,
            total_lines=len(lines),
            fallback_title=args.code.name,
        )
        html_output = render_html(
            guide=guide,
            lines=lines,
            source_name=args.code.name,
            lang=args.lang,
        )

        out_path: Path = args.out
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_output, encoding="utf-8")
    except GuideValidationError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Ошибка записи итогового файла '{args.out}': {exc}", file=sys.stderr)
        return 1

    print(f"Готово! Шпаргалка сохранена в: {args.out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
