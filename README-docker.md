# Running the benchmarks in Docker

The image is a Linux image, so it runs on Ubuntu, in WSL, and on Windows with
Docker Desktop (Linux containers). It contains the capybara profile template,
the records and monthly history CSVs and the QR codes, but no generated PDFs:
output goes to a folder you mount at `/app/output`.

The Apryse licence key is passed at run time from the `APRYSE_LICENSE_KEY`
environment variable; it is not baked into the image.

## Build

```
docker build -t docgen-benchmark .
```

The SDK version defaults to 12.2.1. To use another:

```
docker build --build-arg APRYSE_SDK_VERSION=12.2.0 -t docgen-benchmark .
```

## Run

Any `generate_pdfs.py` option can be appended (`--test`, `--count`, `--start`,
`--processes`, `--qr-size`, `--diagnostics`, `--no-disk-cache`).


Windows (PowerShell):

```
docker run --rm -e APRYSE_LICENSE_KEY -v "${PWD}\output:/app/output" docgen-benchmark --test --processes 4
```

Or, on either, with Compose:

```
docker compose run --rm docgen --test --processes 4
```


To use the key already set in Windows instead of exporting it in WSL, run
`setx WSLENV APRYSE_LICENSE_KEY/u` once in Windows and open a new WSL terminal.

The WSL VM gets half of the Windows memory by default. Each process holds a
300-page PDF while it works, so check `Memory total / available` in the
diagnostics before using many processes; raise it with `memory=` in
`%UserProfile%\.wslconfig` if needed.

## Faster output on Windows

Mounting a Windows folder (`-v "${PWD}\output:/app/output"`) makes every save
cross from the Linux VM to Windows, where Defender also scans it. For timing
runs, write to storage inside Docker instead. 200 PDFs, 4 processes:

| Output location            | ms/PDF |
|----------------------------|--------|
| Windows folder (bind mount) | 77-87 |
| Named volume               | 59-64  |
| tmpfs (RAM)                | 54-64  |
| Container filesystem       | 50-61  |

A named volume is the best default: it is fast, persists between runs, and
holds all of the PDFs:

```
docker run --rm -e APRYSE_LICENSE_KEY -v docgen-output:/app/output docgen-benchmark --test --processes 4 --no-disk-cache
```

Copy the PDFs to Windows afterwards if you need them, then empty the volume:

```
docker run --rm -v docgen-output:/data -v "${PWD}\output:/out" alpine cp -r /data/. /out/
docker volume rm docgen-output
```

If you don't need the PDFs at all, omit `-v` (they are discarded with the
container), or use `--tmpfs /app/output:size=3g` to keep them in RAM. tmpfs
counts against the container's and the WSL VM's memory.

## Diagnostics

Every run starts by printing the CPU model, logical CPUs (hardware threads),
physical cores, CPUs usable by the process, any container CPU/memory limit,
and the number of worker processes. It warns if more workers are requested
than CPUs are effectively available.

To see the diagnostics without generating anything, for example to check what
a `--cpus` or `--memory` limit gives the container:

```
docker run --rm --cpus 2 --memory 2g docgen-benchmark --diagnostics
```
