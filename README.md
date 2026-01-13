# CBZ Analyzer

CBZ Analyzer is a small Python GUI tool to inspect and visualize vacuum vs time data
stored inside .cbz (ZIP) archives.

It is designed for CBZ files that contain text-based log files from polymer and sample
load runs, and automatically generates plots for quick inspection.

## Features

- Simple Tkinter-based graphical interface
- Opens .cbz (ZIP) files containing .txt, .csv, or .tsv data
- Automatic delimiter detection (CSV, TSV, whitespace)
- Case-insensitive column detection
- Groups data by load type:
  - polymer_load_<n> (kept separate by index)
  - sample_load (grouped together)
- Converts all vacuum values to absolute values before plotting
- Plots up to four stations per group
- Scrollable plot view
- Saves each plot as a PNG file

## Requirements

- Python 3.9 or newer
- pandas
- matplotlib
- tkinter (usually included with standard Python installations)

Install dependencies with:

    pip install pandas matplotlib

## Usage

Run the script:

    python cbz_analyzer.py

Then:

1. Click Browse and select a .cbz file
2. Click Analyze to generate plots
3. Optionally click Save PNGs to export all plots

PNG files are saved into a folder named <cbz_file>_plots.

## Expected Data Format

Each data file inside the CBZ archive must contain:

- A Time column (case-insensitive)
- Either:
  - Multiple vacuum columns named Vacuum_1 to Vacuum_4
  - Or a single Vacuum column

Supported file extensions inside the CBZ:

- .txt
- .csv
- .tsv

Vacuum values are converted to absolute values automatically.

## Notes and Limitations

- Only the first four vacuum series per group are plotted
- Files without a Time column or vacuum data are skipped
- Parsing errors are reported but do not stop processing of other files
- The application is intended for local, interactive use (not batch processing)

## License

This project is provided as-is, without warranty.
You are free to use, modify, and distribute it as needed.
