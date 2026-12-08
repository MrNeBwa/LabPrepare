# LabPrepare

[![Build Desktop Apps](https://github.com/MrNeBwa/LabPrepare/actions/workflows/build.yml/badge.svg)](https://github.com/MrNeBwa/LabPrepare/actions/workflows/build.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab?logo=python&logoColor=white)
![Zero Runtime Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-059669)
![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20Windows-2563eb)

**LabPrepare** turns your source code and an AI-generated JSON explanation into a single, self-contained HTML study guide (**code on the left — explanation on the right**) designed for lab defenses, code reviews, and PDF printing.

Available both as a **standalone desktop app (Linux & Windows)** and a **zero-dependency Python CLI**.

---

## Features

- **Side-by-Side Layout (`55% / 45%`)** — Each logical block aligns source code with its structured **"What it does"** and **"Why it matters"** explanations.
- **Desktop GUI (`app.py`)** — Paste code directly (or load a file), optionally paste an AI JSON breakdown, and open the generated study guide in your browser with one click.
- **Built-in AI Prompt Helper** — Copies your numbered source code together with the exact JSON schema prompt so you can generate structured breakdowns in any LLM.
- **Syntax Highlighting via CDN (`highlight.js`)** — Supports Java, C++, Python, C, C#, JavaScript, TypeScript, Go, Rust, Kotlin, SQL, Bash, and automatic language detection.
- **Exact Line Numbers & Gap Preservation** — Preserves original indentation, escapes HTML characters (`vector<int>`, `Map<K, V>`, `<`, `>`), and keeps any uncovered lines between JSON blocks intact.
- **Defense Q&A Cards** — Collapsible `<details>` cards for tricky instructor questions, with one-click expand/collapse.
- **Responsive & Print-Ready** — Stacks cleanly on screens under `768px` and automatically switches to a light theme with expanded Q&A answers and clean page breaks (`break-inside: avoid`) when saving to PDF.

---

## Quick Start

### 1. Download Desktop App (Linux & Windows)

Prebuilt standalone executables are built automatically via GitHub Actions:

- **Latest builds:** Go to the [Actions tab](https://github.com/MrNeBwa/LabPrepare/actions/workflows/build.yml) and download `LabPrepare-linux` or `LabPrepare-windows`.
- **Tagged releases:** Go to [Releases](https://github.com/MrNeBwa/LabPrepare/releases) and download the binary for your OS.

On Linux, make the binary executable before launching:

```bash
chmod +x LabPrepare-linux
./LabPrepare-linux
```

On Windows, double-click `LabPrepare-windows.exe`.

### 2. Run from Source

No `pip install` required — only Python 3.10+ with standard library (`tkinter` for the GUI).

**Launch the Desktop GUI:**

```bash
python3 app.py
```

**Run the CLI:**

```bash
python3 build_guide.py --code Main.java --data analysis.json --out java_guide.html --lang java
```

CLI arguments:

| Flag | Required | Default | Description |
| --- | :---: | --- | --- |
| `--code` | Yes | — | Path to the source code file |
| `--data` | Yes | — | Path to the JSON explanation file |
| `--out` | No | `guide.html` | Output path for the generated HTML file |
| `--lang` | No | `auto` | Language for `highlight.js` (e.g., `java`, `cpp`, `python`) |

---

## Expected JSON Schema

Line numbers (`start_line`, `end_line`) are **1-based and inclusive**. Uncovered lines are kept automatically, and out-of-range or overlapping blocks produce a clear validation error.

```json
{
  "title": "Binary Search in Java",
  "tldr": "Finds a target element in a sorted array by halving the search interval on each step.",
  "complexity": {
    "time": "O(log N)",
    "space": "O(1)",
    "comment": "Iterative implementation uses constant extra memory."
  },
  "blocks": [
    {
      "start_line": 4,
      "end_line": 6,
      "title": "Boundary initialization",
      "what": "Sets `left = 0` and `right = arr.length - 1`.",
      "why": "Establishes the inclusive search interval `[left, right]`."
    }
  ],
  "qa": [
    {
      "q": "Why compute `left + (right - left) / 2` instead of `(left + right) / 2`?",
      "a": "It prevents signed integer overflow when `left + right` exceeds `Integer.MAX_VALUE`."
    }
  ]
}
```

---

## Building Standalone Executables Locally

Packaging requires [PyInstaller](https://pyinstaller.org/) (`pip install pyinstaller` or `uv`).

### Linux

```bash
chmod +x scripts/build_linux.sh
./scripts/build_linux.sh
# Output: dist/LabPrepare-linux
```

### Windows

```bat
scripts\build_windows.bat
:: Output: dist\LabPrepare-windows.exe
```

### Publishing a GitHub Release

Push a version tag to trigger automated Linux & Windows builds and attach both binaries to a GitHub Release:

```bash
git tag v1.0.0
git push origin v1.0.0
```

---

## Project Structure

```text
LabPrepare/
├── app.py                        # Minimal cross-platform Tkinter desktop GUI
├── build_guide.py                # Core HTML generator & standalone CLI
├── scripts/
│   ├── build_linux.sh            # Local Linux PyInstaller build script
│   └── build_windows.bat         # Local Windows PyInstaller build script
└── .github/
    └── workflows/
        └── build.yml             # Automated Linux & Windows CI/Release builds
```
