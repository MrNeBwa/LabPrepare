#!/usr/bin/env python3
"""Minimal desktop GUI for LabPrepare.

Paste source code (and optionally an AI-generated JSON breakdown) to build a
side-by-side HTML study guide and open it directly in your browser.
"""

from __future__ import annotations

import json
import sys
import tempfile
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from build_guide import GuideValidationError, build_html_from_strings

LANGUAGES = (
    "auto",
    "java",
    "cpp",
    "python",
    "c",
    "csharp",
    "javascript",
    "typescript",
    "go",
    "rust",
    "kotlin",
    "sql",
    "bash",
)

EXT_TO_LANG = {
    ".java": "java",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".h": "c",
    ".c": "c",
    ".py": "python",
    ".cs": "csharp",
    ".js": "javascript",
    ".mjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".sql": "sql",
    ".sh": "bash",
}

DEMO_CODE = """import java.util.Arrays;

public class BinarySearch {
    public static int search(int[] arr, int target) {
        int left = 0;
        int right = arr.length - 1;

        while (left <= right) {
            int mid = left + (right - left) / 2;
            if (arr[mid] == target) {
                return mid;
            } else if (arr[mid] < target) {
                left = mid + 1;
            } else {
                right = mid - 1;
            }
        }
        return -1;
    }

    public static void main(String[] args) {
        int[] data = {2, 5, 8, 12, 16, 23, 38};
        Arrays.sort(data);
        System.out.println("Index: " + search(data, 16));
    }
}
"""

DEMO_JSON = json.dumps(
    {
        "title": "Binary Search in Java",
        "tldr": "Finds a target element in a sorted array by halving the search interval on each iteration.",
        "complexity": {
            "time": "O(log N)",
            "space": "O(1)",
            "comment": "Iterative approach uses only constant extra memory for three index variables.",
        },
        "blocks": [
            {
                "start_line": 4,
                "end_line": 6,
                "title": "Search boundaries initialization",
                "what": "Initializes `left` to `0` and `right` to `arr.length - 1`.",
                "why": "Defines the inclusive search range `[left, right]` covering the whole array.",
            },
            {
                "start_line": 8,
                "end_line": 17,
                "title": "Halving loop",
                "what": "Computes `mid = left + (right - left) / 2`, compares `arr[mid]` with `target`, and shifts `left` or `right`.",
                "why": "Using `left + (right - left) / 2` avoids integer overflow; `left <= right` ensures the last single-element interval is checked.",
            },
            {
                "start_line": 21,
                "end_line": 25,
                "title": "Entry point & sanity check",
                "what": "Creates a sample array, ensures it is sorted via `Arrays.sort(data)`, and prints the found index.",
                "why": "Binary search requires a sorted array; otherwise the halving invariant breaks.",
            },
        ],
        "qa": [
            {
                "q": "Why use `left + (right - left) / 2` instead of `(left + right) / 2`?",
                "a": "When `left + right` exceeds `Integer.MAX_VALUE`, `(left + right) / 2` overflows into a negative number.",
            },
            {
                "q": "What happens if the array is not sorted?",
                "a": "The algorithm can discard the half containing `target` and return `-1` even when the element exists.",
            },
        ],
    },
    ensure_ascii=False,
    indent=2,
)

AI_PROMPT_TEMPLATE = """Analyze the following source code and return ONLY valid JSON matching this exact schema (line numbers are 1-based and inclusive):

{{
  "title": "Algorithm or lab title",
  "tldr": "Brief summary of what the program does",
  "complexity": {{
    "time": "O(...)",
    "space": "O(...)",
    "comment": "Short justification"
  }},
  "blocks": [
    {{
      "start_line": 1,
      "end_line": 5,
      "title": "Logical block title",
      "what": "What this block does technically",
      "why": "Why it is needed and what breaks without it"
    }}
  ],
  "qa": [
    {{
      "q": "Tricky defense question",
      "a": "Clear, confident short answer"
    }}
  ]
}}

Numbered source code:
```
{numbered_code}
```
"""


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _bind_cyrillic_shortcuts(widget: tk.Text) -> None:
    """Allow Ctrl+C / Ctrl+V / Ctrl+X / Ctrl+A to work even on Russian keyboard layout."""

    def on_ctrl_key(event: tk.Event) -> str | None:
        if not (event.state & 0x4):
            return None
        mapping = {
            "Cyrillic_ve": "<<Paste>>",
            "Cyrillic_es": "<<Copy>>",
            "Cyrillic_che": "<<Cut>>",
            "Cyrillic_ef": "<<SelectAll>>",
        }
        virtual_event = mapping.get(event.keysym)
        if virtual_event == "<<SelectAll>>":
            widget.tag_add("sel", "1.0", "end-1c")
            return "break"
        if virtual_event:
            widget.event_generate(virtual_event)
            return "break"
        return None

    widget.bind("<KeyPress>", on_ctrl_key, add="+")
    widget.bind(
        "<Control-a>",
        lambda e: (widget.tag_add("sel", "1.0", "end-1c"), "break")[1],
    )


class LabPrepareApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("LabPrepare — Code Study Guide Builder")
        self.geometry("1120x720")
        self.minsize(760, 500)

        self.source_name = "snippet"
        self.preview_path = Path(tempfile.gettempdir()) / "labprepare_preview.html"
        self.lang_var = tk.StringVar(value="auto")
        self.status_var = tk.StringVar(
            value="Paste your code (and optional JSON breakdown), then click Generate & Open."
        )
        self.line_count_var = tk.StringVar(value="0 lines")

        self._configure_styles()
        self._build_ui()
        self._bind_shortcuts()

    def _configure_styles(self) -> None:
        self.configure(bg="#f1f5f9")
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure("App.TFrame", background="#f1f5f9")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure(
            "Title.TLabel",
            background="#f1f5f9",
            foreground="#0f172a",
            font=("Segoe UI", 13, "bold"),
        )
        style.configure(
            "PaneTitle.TLabel",
            background="#ffffff",
            foreground="#0f172a",
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "Muted.TLabel",
            background="#ffffff",
            foreground="#64748b",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Status.TLabel",
            background="#f1f5f9",
            foreground="#334155",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Error.TLabel",
            background="#f1f5f9",
            foreground="#dc2626",
            font=("Segoe UI", 9, "bold"),
        )
        style.configure(
            "Primary.TButton",
            background="#2563eb",
            foreground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            padding=(16, 8),
            borderwidth=0,
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#1d4ed8"), ("pressed", "#1e40af")],
            foreground=[("active", "#ffffff")],
        )
        style.configure(
            "Secondary.TButton",
            background="#ffffff",
            foreground="#1e293b",
            font=("Segoe UI", 9),
            padding=(10, 6),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#e2e8f0")],
        )

    def _build_ui(self) -> None:
        root_frame = ttk.Frame(self, style="App.TFrame", padding=14)
        root_frame.pack(fill=tk.BOTH, expand=True)

        # Top toolbar
        top_bar = ttk.Frame(root_frame, style="App.TFrame")
        top_bar.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(top_bar, text="LabPrepare", style="Title.TLabel").pack(side=tk.LEFT)

        right_controls = ttk.Frame(top_bar, style="App.TFrame")
        right_controls.pack(side=tk.RIGHT)

        ttk.Label(
            right_controls,
            text="Language:",
            background="#f1f5f9",
            foreground="#334155",
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT, padx=(0, 6))

        lang_combo = ttk.Combobox(
            right_controls,
            textvariable=self.lang_var,
            values=LANGUAGES,
            state="readonly",
            width=12,
        )
        lang_combo.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(
            right_controls,
            text="Copy AI Prompt",
            style="Secondary.TButton",
            command=self._copy_ai_prompt,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            right_controls,
            text="Load Example",
            style="Secondary.TButton",
            command=self._load_example,
        ).pack(side=tk.LEFT)

        # Split panes
        paned = ttk.PanedWindow(root_frame, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)

        # Left pane: Source Code
        code_card = ttk.Frame(paned, style="Card.TFrame", padding=10)
        code_head = ttk.Frame(code_card, style="Card.TFrame")
        code_head.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(code_head, text="Source Code", style="PaneTitle.TLabel").pack(side=tk.LEFT)
        ttk.Label(
            code_head, textvariable=self.line_count_var, style="Muted.TLabel"
        ).pack(side=tk.LEFT, padx=(10, 0))

        ttk.Button(
            code_head,
            text="Clear",
            style="Secondary.TButton",
            command=self._clear_code,
        ).pack(side=tk.RIGHT)
        ttk.Button(
            code_head,
            text="Load File...",
            style="Secondary.TButton",
            command=self._load_code_file,
        ).pack(side=tk.RIGHT, padx=(0, 6))

        self.code_text = self._create_editor(
            code_card,
            bg="#0d1117",
            fg="#e6edf3",
            insert_bg="#58a6ff",
            select_bg="#264f78",
        )
        self.code_text.bind("<KeyRelease>", self._update_line_count)
        self.code_text.bind("<<Paste>>", lambda _e: self.after(10, self._update_line_count))

        # Right pane: JSON Explanation
        json_card = ttk.Frame(paned, style="Card.TFrame", padding=10)
        json_head = ttk.Frame(json_card, style="Card.TFrame")
        json_head.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(
            json_head, text="Explanation JSON (optional)", style="PaneTitle.TLabel"
        ).pack(side=tk.LEFT)

        ttk.Button(
            json_head,
            text="Clear",
            style="Secondary.TButton",
            command=self._clear_json,
        ).pack(side=tk.RIGHT)
        ttk.Button(
            json_head,
            text="Load JSON...",
            style="Secondary.TButton",
            command=self._load_json_file,
        ).pack(side=tk.RIGHT, padx=(0, 6))

        self.json_text = self._create_editor(
            json_card,
            bg="#f8fafc",
            fg="#0f172a",
            insert_bg="#2563eb",
            select_bg="#bfdbfe",
        )

        paned.add(code_card, weight=55)
        paned.add(json_card, weight=45)

        # Bottom action bar
        bottom_bar = ttk.Frame(root_frame, style="App.TFrame")
        bottom_bar.pack(fill=tk.X, pady=(12, 0))

        self.status_label = ttk.Label(
            bottom_bar, textvariable=self.status_var, style="Status.TLabel"
        )
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12))

        ttk.Button(
            bottom_bar,
            text="Save HTML As...",
            style="Secondary.TButton",
            command=self._save_html_as,
        ).pack(side=tk.RIGHT, padx=(8, 0))

        ttk.Button(
            bottom_bar,
            text="Generate & Open in Browser",
            style="Primary.TButton",
            command=self._generate_and_open,
        ).pack(side=tk.RIGHT)

    def _create_editor(
        self,
        parent: ttk.Frame,
        bg: str,
        fg: str,
        insert_bg: str,
        select_bg: str,
    ) -> tk.Text:
        container = ttk.Frame(parent, style="Card.TFrame")
        container.pack(fill=tk.BOTH, expand=True)

        y_scroll = ttk.Scrollbar(container, orient=tk.VERTICAL)
        x_scroll = ttk.Scrollbar(container, orient=tk.HORIZONTAL)

        editor = tk.Text(
            container,
            wrap=tk.NONE,
            undo=True,
            font=("Consolas" if sys.platform == "win32" else "Monospace", 10),
            bg=bg,
            fg=fg,
            insertbackground=insert_bg,
            selectbackground=select_bg,
            relief=tk.FLAT,
            borderwidth=0,
            padx=10,
            pady=10,
            yscrollcommand=y_scroll.set,
            xscrollcommand=x_scroll.set,
        )

        y_scroll.config(command=editor.yview)
        x_scroll.config(command=editor.xview)

        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        x_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        editor.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        _bind_cyrillic_shortcuts(editor)
        return editor

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-Return>", lambda _e: self._generate_and_open())
        self.bind("<Control-s>", lambda _e: self._save_html_as())

    def _set_status(self, message: str, is_error: bool = False) -> None:
        self.status_var.set(message)
        self.status_label.configure(style="Error.TLabel" if is_error else "Status.TLabel")

    def _get_code(self) -> str:
        return self.code_text.get("1.0", "end-1c")

    def _get_json(self) -> str:
        return self.json_text.get("1.0", "end-1c")

    def _update_line_count(self, _event: tk.Event | None = None) -> None:
        raw = self._get_code()
        count = len(raw.splitlines()) if raw else 0
        self.line_count_var.set(f"{count} lines")

    def _clear_code(self) -> None:
        self.code_text.delete("1.0", tk.END)
        self.source_name = "snippet"
        self._update_line_count()
        self._set_status("Source code cleared.")

    def _clear_json(self) -> None:
        self.json_text.delete("1.0", tk.END)
        self._set_status("JSON cleared.")

    def _load_code_file(self) -> None:
        filepath = filedialog.askopenfilename(
            title="Select Source Code File",
            filetypes=[
                ("Source code", "*.java *.cpp *.c *.h *.hpp *.py *.js *.ts *.cs *.go *.rs *.kt"),
                ("All files", "*.*"),
            ],
        )
        if not filepath:
            return
        path = Path(filepath)
        try:
            content = path.read_text(encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("File Read Error", f"Failed to read {path.name}:\n{exc}")
            return

        self.code_text.delete("1.0", tk.END)
        self.code_text.insert("1.0", content)
        self.source_name = path.name
        detected = EXT_TO_LANG.get(path.suffix.lower())
        if detected:
            self.lang_var.set(detected)
        self._update_line_count()
        self._set_status(f"Loaded source file: {path.name}")

    def _load_json_file(self) -> None:
        filepath = filedialog.askopenfilename(
            title="Select JSON Analysis File",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not filepath:
            return
        path = Path(filepath)
        try:
            content = path.read_text(encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("File Read Error", f"Failed to read {path.name}:\n{exc}")
            return

        self.json_text.delete("1.0", tk.END)
        self.json_text.insert("1.0", content)
        self._set_status(f"Loaded JSON file: {path.name}")

    def _load_example(self) -> None:
        self.code_text.delete("1.0", tk.END)
        self.code_text.insert("1.0", DEMO_CODE)
        self.json_text.delete("1.0", tk.END)
        self.json_text.insert("1.0", DEMO_JSON)
        self.source_name = "BinarySearch.java"
        self.lang_var.set("java")
        self._update_line_count()
        self._set_status("Loaded Java example. Click 'Generate & Open in Browser' (Ctrl+Enter).")

    def _copy_ai_prompt(self) -> None:
        code = self._get_code()
        if not code.strip():
            self._set_status("Paste your source code first before copying the AI prompt.", is_error=True)
            return

        numbered = "\n".join(
            f"{idx}: {line}" for idx, line in enumerate(code.splitlines(), start=1)
        )
        prompt = AI_PROMPT_TEMPLATE.format(numbered_code=numbered)
        self.clipboard_clear()
        self.clipboard_append(prompt)
        self.update()
        self._set_status("AI prompt with numbered code copied to clipboard.")

    def _render_current(self) -> str | None:
        code = self._get_code()
        if not code.strip():
            self._set_status("Source code is empty. Paste code or load a file first.", is_error=True)
            return None

        lang = self.lang_var.get()
        resolved_lang = None if lang == "auto" else lang
        try:
            return build_html_from_strings(
                code_text=code,
                json_text=self._get_json(),
                source_name=self.source_name,
                lang=resolved_lang,
            )
        except GuideValidationError as exc:
            self._set_status(f"Validation error: {exc}", is_error=True)
            messagebox.showerror("Validation Error", str(exc))
            return None

    def _generate_and_open(self) -> None:
        html_content = self._render_current()
        if html_content is None:
            return
        try:
            self.preview_path.write_text(html_content, encoding="utf-8")
            webbrowser.open(self.preview_path.resolve().as_uri())
            self._set_status(f"Opened in browser: {self.preview_path}")
        except Exception as exc:
            self._set_status(f"Failed to open preview: {exc}", is_error=True)
            messagebox.showerror("Preview Error", str(exc))

    def _save_html_as(self) -> None:
        html_content = self._render_current()
        if html_content is None:
            return
        default_name = f"{Path(self.source_name).stem}_guide.html"
        filepath = filedialog.asksaveasfilename(
            title="Save Study Guide HTML",
            initialfile=default_name,
            defaultextension=".html",
            filetypes=[("HTML files", "*.html"), ("All files", "*.*")],
        )
        if not filepath:
            return
        out_path = Path(filepath)
        try:
            out_path.write_text(html_content, encoding="utf-8")
            webbrowser.open(out_path.resolve().as_uri())
            self._set_status(f"Saved and opened: {out_path}")
        except Exception as exc:
            self._set_status(f"Save error: {exc}", is_error=True)
            messagebox.showerror("Save Error", str(exc))


def main() -> None:
    _enable_windows_dpi_awareness()
    app = LabPrepareApp()
    app.mainloop()


if __name__ == "__main__":
    main()
