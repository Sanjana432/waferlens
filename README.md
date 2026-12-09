# WaferLens

WaferLens helps semiconductor test engineers inspect spatial failure patterns in a single die test scan. It maps measured dies, finds adjacent failure groups, and compares failure rates at the outer band and inner area. Run it as a local browser tool or use the same analyzer from a terminal.

## Run

Install Python 3.10 or newer and a C++17 compiler such as GCC or Clang. The Python service and browser interface have no additional dependencies.

```sh
python -m waferlens build
python -m waferlens serve
```

Open [the local dashboard](http://127.0.0.1:8196/). Set another port with `serve --port 8280`. On Windows, use a MinGW-w64 GCC toolchain such as MSYS2 UCRT64. Add its bin directory to your path for the build or pass `--compiler "C:\path\to\g++.exe"`. The built analyzer links its compiler runtime statically so the Python service can run from a fresh shell.

## Try it

1. Load **Diagonal residue** with **4 neighbors**. The 12 failed dies touch at their corners, so the analyzer reports 12 separate groups.
2. Switch to **8 neighbors** and run the same scan again. The analyzer reports one group. Select it to highlight the chain and see its bounding coordinates.
3. Load **Edge band** and compare the failure rates for the outer band and inner area. The ratios show both the failure count and the measured denominator.
4. Import a CSV and set the matching grid dimensions. WaferLens retains the last successful result if a new scan fails validation.

```csv
x,y,result
0,0,fail
1,1,fail
2,2,pass
4,0,fail
```

Save the example as UTF-8 `scan.csv` and analyze it from the terminal.

```sh
python -m waferlens analyze scan.csv --width 5 --height 5 --neighbors 8
```

Use `python -m waferlens sample diagonal` to get a larger example on stdout.

## Data and algorithm

- Coordinates start at zero in the top-left corner. Each grid axis is 3 to 81 sites. CSV files have a 100 KB limit and need at least one measured die.
- Only rows present in the scan count toward the rates. Unmeasured dies are drawn separately. Coordinates must lie within the selected grid, and each die may appear once.
- The C++17 engine visits each failed die once using breadth-first search. It ranks connected components by size, then by the first row-major die in the group. The scan and traversal are linear in the grid area, with additional sorting overhead up to `O(F log F)` for `F` failed dies.
- The outer band starts at 80% of the radius after mapping the horizontal and vertical axes into normalized coordinates. Edge statistics depend on the supplied grid. They help identify where to inspect and do not establish a process cause.
- The Python standard-library service validates requests, sends a bounded record stream to the native executable, and serves the interface over loopback. Service requests are capped at 128 KB and the analyzer has a five-second timeout. CSV data stays in memory for each request.

## Tests

```sh
python -m waferlens build
python -m unittest discover -s tests -v
node --check web/app.js
```

The tests exercise the actual C++ binary through Python, the terminal interface, and the local HTTP routes. They include deterministic ranking, diagonal connectivity, incomplete measurement coverage, malformed input, and native-protocol validation.

[Engineering walkthrough](ENGINEERING.md) covers a reproducible comparison, the expected evidence, and the model boundary.
