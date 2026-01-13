#!/usr/bin/env python3
"""
CBZ Analyzer (updated)
- GUI to select a .cbz (zip) file.
- Scans for polymer/sample load data files inside the CBZ.
- Groups by the FULL item key, for example: polymer_load_0, polymer_load_1, sample_load_1, etc.
- Converts all Vacuum values to absolute values before plotting.
- For each group, plots up to four overlaid lines.
- Can save PNGs for each plot.

Expected data
- A "Time" column (case-insensitive).
- Either Vacuum_1..Vacuum_4 columns (case-insensitive) in a single file,
  or a single "Vacuum" column per file to overlay across files.
"""
import io
import os
import re
import zipfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from collections import defaultdict
from typing import Dict, List, Tuple, Optional

# Use matplotlib in a Tkinter-friendly way
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

try:
    import pandas as pd
except Exception:
    pd = None

VALID_EXTS = (".txt", ".csv", ".tsv")

# Rename groups in titles
GROUP_TITLE_MAP = {
    "polymer_load_0": "Stacking Matrix",
    "polymer_load_1": "Separation Matrix",
    "sample_load": "Sample",
}

def need_pandas():
    if pd is None:
        raise RuntimeError("This tool requires the 'pandas' package. Please install pandas and retry.")

def find_col_case_insensitive(df: "pd.DataFrame", target: str) -> Optional[str]:
    """Return the actual column name in df that matches target case-insensitively, else None."""
    low_map = {c.lower(): c for c in df.columns}
    return low_map.get(target.lower())

def find_cols_prefix_case_insensitive(df: "pd.DataFrame", prefix: str) -> List[str]:
    """Return columns that start with prefix, case-insensitively, preserving original names and order."""
    cols = []
    for c in df.columns:
        if c.lower().startswith(prefix.lower()):
            cols.append(c)
    return cols

def read_table_auto(text_bytes: bytes) -> "pd.DataFrame":
    """Read a small table from bytes using pandas with automatic delimiter detection."""
    need_pandas()
    buf = io.BytesIO(text_bytes)
    for sep in ["\t", ",", None, r"\s+"]:
        buf.seek(0)
        try:
            if sep is None:
                df = pd.read_csv(buf, engine="python")
            elif sep == r"\s+":
                df = pd.read_csv(buf, sep=sep, engine="python")
            else:
                df = pd.read_csv(buf, sep=sep)
            if any(col.lower() == "time" for col in df.columns):
                return df
        except Exception:
            continue

    buf.seek(0)
    df = pd.read_csv(buf, delim_whitespace=True, engine="python")
    if not any(col.lower() == "time" for col in df.columns):
        raise ValueError("No 'Time' column found in the data file.")
    return df

def absolutize_vacuum_columns(df: "pd.DataFrame") -> "pd.DataFrame":
    """Convert any Vacuum/ Vacuum_* columns to absolute values, in place, case-insensitive."""
    vac = find_col_case_insensitive(df, "Vacuum")
    if vac is not None:
        try:
            df[vac] = pd.to_numeric(df[vac], errors="coerce").abs()
        except Exception:
            pass

    vac_cols = find_cols_prefix_case_insensitive(df, "Vacuum_")
    for c in vac_cols:
        try:
            df[c] = pd.to_numeric(df[c], errors="coerce").abs()
        except Exception:
            pass
    return df

def station_label_from_column(col_name: str) -> str:
    """
    Convert Vacuum_1 -> Station 01, Vacuum_12 -> Station 12, Vacuum -> Station
    """
    m = re.match(r"(?i)^vacuum_(\d+)$", col_name.strip())
    if m:
        n = int(m.group(1))
        return f"Station {n:02d}"
    if col_name.strip().lower() == "vacuum":
        return "Station"
    return col_name

def series_from_df(df: "pd.DataFrame", source_name: str) -> List[Tuple["pd.Series", "pd.Series", str]]:
    """
    Extract up to four (time, value, label) series from a single dataframe.
    - If Vacuum_1..Vacuum_4 exist, return up to four.
    - Else if there is a 'Vacuum' column, return one series.
    Labels are ONLY station labels (no filename).
    Always uses absolute values (handled by absolutize_vacuum_columns).
    """
    need_pandas()
    series_list: List[Tuple[pd.Series, pd.Series, str]] = []
    time_col = find_col_case_insensitive(df, "Time")
    if time_col is None:
        raise ValueError(f"{source_name}: missing 'Time' column.")
    time = df[time_col]

    df = absolutize_vacuum_columns(df)

    ordered = []
    for i in range(1, 5):
        c = find_col_case_insensitive(df, f"Vacuum_{i}")
        if c is not None:
            ordered.append(c)
    if not ordered:
        vac_cols = find_cols_prefix_case_insensitive(df, "Vacuum_")
        if vac_cols:
            ordered = vac_cols[:4]

    if ordered:
        for c in ordered[:4]:
            series_list.append((time, df[c], station_label_from_column(c)))
        return series_list

    vac = find_col_case_insensitive(df, "Vacuum")
    if vac is not None:
        series_list.append((time, df[vac], station_label_from_column(vac)))
        return series_list

    raise ValueError(f"{source_name}: no 'Vacuum_#' or 'Vacuum' columns found.")

def group_item_from_name(name: str) -> Optional[str]:
    """
    Grouping rules:
    - polymer_load_X: keep FULL name with index
    - sample_load_*: all grouped together as 'sample_load'
    """
    lower = name.lower()
    m_poly = re.search(r"(polymer_load_\d+)", lower)
    if m_poly:
        return m_poly.group(1)
    if "sample_load" in lower:
        return "sample_load"
    return None

def analyze_cbz(cbz_path: str) -> Dict[str, List[Tuple["pd.Series", "pd.Series", str]]]:
    """
    Read the CBZ and collect time-series per 'item' group.
    Returns: { item_key: [ (time, values, label), ... ] }
    """
    if not os.path.isfile(cbz_path):
        raise FileNotFoundError(cbz_path)

    grouped: Dict[str, List[Tuple["pd.Series", "pd.Series", str]]] = defaultdict(list)

    with zipfile.ZipFile(cbz_path, "r") as zf:
        members = [m for m in zf.namelist() if m.lower().endswith(VALID_EXTS)]
        if not members:
            raise ValueError("No .txt/.csv/.tsv files found inside the CBZ.")

        for name in sorted(members):
            item_key = group_item_from_name(name)
            if item_key is None:
                continue
            with zf.open(name, "r") as fh:
                raw = fh.read()
            try:
                df = read_table_auto(raw)
                for t, v, lbl in series_from_df(df, name):
                    # If the file only had a single "Vacuum" column, lbl is "Station"
                    # Assign a unique station number based on how many series we already have in that group
                    if lbl == "Station":
                        idx = sum(1 for _t, _v, _lbl in grouped[item_key] if _lbl.startswith("Station")) + 1
                        lbl = f"Station {idx:02d}"
                    grouped[item_key].append((t, v, lbl))

            except Exception as e:
                grouped["_errors"].append((None, None, f"{name} -> {e}"))

    return grouped

def pretty_group_title(item_key: str) -> str:
    return GROUP_TITLE_MAP.get(item_key, item_key)

def make_plots(
    grouped: Dict[str, List[Tuple["pd.Series", "pd.Series", str]]],
    parent_frame: tk.Widget
) -> List[Tuple[str, plt.Figure, FigureCanvasTkAgg]]:
    """
    For each item_key, build a figure with up to four overlaid lines.
    Returns a list of (item_key, fig, canvas).
    """
    need_pandas()
    canvases: List[Tuple[str, plt.Figure, FigureCanvasTkAgg]] = []

    for item_key, series_list in sorted(grouped.items()):
        if item_key == "_errors":
            continue
        if not series_list:
            continue

        fig = plt.Figure(figsize=(6, 4), dpi=110)
        ax = fig.add_subplot(111)

        # Use at most the first four series for clarity
        for t, v, lbl in series_list[:4]:
            ax.plot(
                pd.to_numeric(t, errors="coerce").values,
                pd.to_numeric(v, errors="coerce").values,
                label=lbl
            )

        ax.set_title(pretty_group_title(item_key))
        ax.set_xlabel("Time")
        ax.set_ylabel("Vacuum (abs)")
        ax.grid(True, alpha=0.25)
        ax.legend(fontsize=9, frameon=True)

        canvas = FigureCanvasTkAgg(fig, master=parent_frame)
        canvas.draw()
        canvases.append((item_key, fig, canvas))

    return canvases

def apply_modern_style(root: tk.Tk):
    """
    Make Tkinter look a bit more professional using ttk.
    Uses ttk 'clam' theme which is widely available.
    """
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    # Global font
    style.configure(".", font=("Segoe UI", 10))

    # Buttons
    style.configure("TButton", padding=(12, 7))
    style.configure("Accent.TButton", padding=(12, 7))
    style.map("Accent.TButton",
              relief=[("pressed", "sunken"), ("!pressed", "raised")])

    # Labels/Entries
    style.configure("TLabel", padding=(2, 2))
    style.configure("TEntry", padding=(6, 5))

    # Frames
    style.configure("Card.TFrame", background="#f5f6f8")
    style.configure("Toolbar.TFrame", padding=(10, 10))
    style.configure("Body.TFrame", padding=(10, 10))

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        apply_modern_style(self)

        self.title("CBZ Analyzer")
        self.minsize(1100, 800)

        self.cbz_path_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Select a .cbz file, then click Analyze.")

        # Toolbar
        toolbar = ttk.Frame(self, style="Toolbar.TFrame")
        toolbar.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(toolbar, text="CBZ file:").pack(side=tk.LEFT)
        self.path_entry = ttk.Entry(toolbar, textvariable=self.cbz_path_var, width=80)
        self.path_entry.pack(side=tk.LEFT, padx=(8, 8))

        ttk.Button(toolbar, text="Browse", command=self.browse).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="Analyze", command=self.run_analyze, style="Accent.TButton").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="Save PNGs", command=self.save_pngs).pack(side=tk.LEFT)

        # Status line
        status_frame = ttk.Frame(self, style="Body.TFrame")
        status_frame.pack(side=tk.TOP, fill=tk.X)
        self.status = ttk.Label(status_frame, textvariable=self.status_var)
        self.status.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Scrollable plot area
        self.canvas_frame = ttk.Frame(self, style="Body.TFrame")
        self.canvas_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.plot_container = tk.Canvas(self.canvas_frame, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self.canvas_frame, orient="vertical", command=self.plot_container.yview)
        self.inner = ttk.Frame(self.plot_container)

        self.inner.bind(
            "<Configure>",
            lambda e: self.plot_container.configure(scrollregion=self.plot_container.bbox("all"))
        )

        self.plot_container.create_window((0, 0), window=self.inner, anchor="nw")
        self.plot_container.configure(yscrollcommand=self.scrollbar.set)

        self.plot_container.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.fig_canvases: List[Tuple[str, plt.Figure, FigureCanvasTkAgg]] = []

        # Mousewheel scrolling (Windows/Mac/Linux friendly enough)
        self.plot_container.bind_all("<MouseWheel>", self._on_mousewheel)
        self.plot_container.bind_all("<Button-4>", self._on_mousewheel_linux)
        self.plot_container.bind_all("<Button-5>", self._on_mousewheel_linux)

    def _on_mousewheel(self, event):
        # Windows / Mac
        delta = int(-1 * (event.delta / 120))
        self.plot_container.yview_scroll(delta, "units")

    def _on_mousewheel_linux(self, event):
        # Linux
        if event.num == 4:
            self.plot_container.yview_scroll(-1, "units")
        elif event.num == 5:
            self.plot_container.yview_scroll(1, "units")

    def browse(self):
        path = filedialog.askopenfilename(
            title="Select CBZ file",
            filetypes=[("Comic Book Zip", "*.cbz"), ("Zip archive", "*.zip"), ("All files", "*.*")]
        )
        if path:
            self.cbz_path_var.set(path)

    def run_analyze(self):
        path = self.cbz_path_var.get().strip()
        if not path:
            messagebox.showwarning("Missing file", "Please select a .cbz file first.")
            return
        try:
            self.status_var.set("Analyzing...")
            self.update_idletasks()

            grouped = analyze_cbz(path)

            # Clear previous plots
            for _, _, canvas in self.fig_canvases:
                canvas.get_tk_widget().destroy()
            self.fig_canvases.clear()

            # Build new plots
            self.fig_canvases = make_plots(grouped, self.inner)
            if not self.fig_canvases:
                self.status_var.set("No matching load data with 'Time' and Vacuum columns.")
                return

            for _, _, canvas in self.fig_canvases:
                widget = canvas.get_tk_widget()
                widget.pack(side=tk.TOP, fill=tk.BOTH, expand=False, padx=10, pady=10)

            # Ensure at least three graphs by adding a "combined" if exactly two groups found
            if len([i for i, *_ in self.fig_canvases]) == 2:
                combined_series = []
                for _, fig, _ in self.fig_canvases:
                    ax0 = fig.axes[0]
                    for line in ax0.get_lines()[:2]:
                        combined_series.append((line.get_xdata(), line.get_ydata(), line.get_label()))

                fig = plt.Figure(figsize=(6, 4), dpi=110)
                ax = fig.add_subplot(111)
                for x, y, lbl in combined_series[:4]:
                    ax.plot(x, y, label=lbl)

                ax.set_title("Combined")
                ax.set_xlabel("Time")
                ax.set_ylabel("Vacuum (abs)")
                ax.grid(True, alpha=0.25)
                ax.legend(fontsize=9, frameon=True)

                combo_canvas = FigureCanvasTkAgg(fig, master=self.inner)
                combo_canvas.draw()
                widget = combo_canvas.get_tk_widget()
                widget.pack(side=tk.TOP, fill=tk.BOTH, expand=False, padx=10, pady=10)
                self.fig_canvases.append(("combined", fig, combo_canvas))

            # Optional: show file parsing errors
            if grouped.get("_errors"):
                self.status_var.set(f"Done. Plots: {len(self.fig_canvases)} (some files had issues)")
            else:
                self.status_var.set(f"Done. Plots: {len(self.fig_canvases)}")

        except Exception as e:
            self.status_var.set(f"Error: {e}")
            messagebox.showerror("Analysis error", str(e))

    def save_pngs(self):
        if not self.fig_canvases:
            messagebox.showinfo("Nothing to save", "Please run Analyze first.")
            return

        base = os.path.splitext(self.cbz_path_var.get().strip() or "plots")[0]
        out_dir = base + "_plots"
        os.makedirs(out_dir, exist_ok=True)

        saved = []
        for item_key, fig, _ in self.fig_canvases:
            filename = f"{pretty_group_title(item_key)}.png"
            # Make filename filesystem-safe
            safe = re.sub(r"[^\w\-. ]+", "_", filename).strip()
            out = os.path.join(out_dir, safe)
            fig.savefig(out, dpi=150, bbox_inches="tight")
            saved.append(out)

        # Show a short confirmation, then close automatically
        messagebox.showinfo("Saved", "Saved:\n" + "\n".join(saved))
        self.destroy()  # closes window and exits mainloop

def main():
    app = App()
    app.mainloop()

if __name__ == "__main__":
    main()
