# DocGen Benchmarking

This code accompanies the blog post **Why SDK Performance Benchmarks Can Be
Misleading** (link to follow: _URL to be added_).

It generates PDFs from a DOCX template using the
[Apryse SDK](https://apryse.com/) DocGen feature. It is not meant as a single
headline number. It is meant to show how much the result depends on how and
where the test runs: process count, operating system, container or bare
metal, disk caching, antivirus scanning, output location and save options.

## What it does

`generate_pdfs.py` fills one copy of
`fixtures/Capybara_Profile_10_Fields_With_Monthly_History.docx` for each row of
`fixtures/capybara_records_1000.csv`:

- The rows of `fixtures/capybara_monthly_history_12000.csv` with the same
  `capybara_id` fill a repeating history table.
- Record N gets `fixtures/qrcodes/SampleQRCode_NNNNN.png` as an image.
- Each filled document is saved as a PDF in `output/`.

All the data is synthetic.

Every run prints machine diagnostics (CPU, cores, container limits, memory) and
ends with a per-stage timing table (initialize, create template, fill, save,
close), so you can see where the time goes, not just the total.

## Requirements

- Python 3.11
- An Apryse licence key. A free trial key is available from
  [apryse.com](https://dev.apryse.com/).

```
pip install -r requirements.txt
```

## Licence key

The key is never stored in the code. Pass it with `--key`, or set the
`APRYSE_LICENSE_KEY` environment variable:

```powershell
$env:APRYSE_LICENSE_KEY = "<your key>"
```

```bash
export APRYSE_LICENSE_KEY="<your key>"
```

## Running

```
python generate_pdfs.py                       # all records, 1 process
python generate_pdfs.py --test                # at most 1000 records
python generate_pdfs.py --count 100 --processes 4
python generate_pdfs.py --test --no-disk-cache
python generate_pdfs.py --test --save-options linearized remove-unused
python generate_pdfs.py --count 200 --timings timings.csv
python generate_pdfs.py --diagnostics         # machine info only
```

| Option | Meaning |
|---|---|
| `--start N` / `--count N` | Range of records to generate (1-based) |
| `--test` | Generate at most 1000 documents |
| `--processes N` | Number of worker processes |
| `--no-disk-cache` | Keep SDK working data in memory instead of temp files (avoids antivirus scanning of temp files on Windows) |
| `--save-options ...` | `SDFDoc` save flags, combined: `incremental` (default), `linearized`, `remove-unused`, `hex-strings`, `omit-xref`, `compatibility`, or `none` |
| `--qr-size PT` | QR code width and height in points |
| `--timings CSV` | Also write per-record stage timings (ms) to a CSV file |
| `--out DIR` | Output folder (default `output/`) |
| `--template`, `--csv`, `--history`, `--qrcodes` | Use other inputs |

## Docker

See [README-docker.md](README-docker.md) for running the same benchmark in a
Linux container, including how the output location affects the timings on
Windows.

## Interpreting the results

The numbers this produces belong to the machine and configuration that
produced them. Before comparing two results, check that the diagnostics match
too. The blog post explains which factors made the biggest difference and why.
