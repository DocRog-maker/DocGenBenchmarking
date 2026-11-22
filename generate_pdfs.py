"""Generate capybara profile PDFs from the DOCX template using Apryse DocGen.

Each row of the records CSV fills one copy of the template. The rows of the
monthly history CSV with the same capybara_id are passed as the
monthly_history array, which repeats the template's history table row.
Row N (1-based, excluding the header) is paired with
fixtures/qrcodes/SampleQRCode_NNNNN.png, which replaces the {{record_qrcode}}
tag in the template as an image. All inputs default to the fixtures folder.

Examples:
    python generate_pdfs.py                       # all records, 1 process
    python generate_pdfs.py --count 100           # first 100 records
    python generate_pdfs.py --test                # at most 1000 records
    python generate_pdfs.py --start 501 --count 500 --processes 4
    python generate_pdfs.py --diagnostics         # CPU/thread/memory info only
    python generate_pdfs.py --test --no-disk-cache  # faster on Windows with antivirus
    python generate_pdfs.py --count 200 --timings timings.csv  # per-record stage times
    python generate_pdfs.py --test --save-options linearized remove-unused  # save flags

Every run ends with a per-stage timing table (initialize, create template,
fill, save, ...) so the slow parts can be seen.

The licence key is read from --key, or the APRYSE_LICENSE_KEY environment
variable.
"""

import argparse
import csv
import json
import os
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager

from apryse_sdk import PDFNet, Convert, SDFDoc

try:  # optional; adds physical core count and memory figures
    import psutil
except ImportError:
    psutil = None

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
QR_TAG = "record_qrcode"
HISTORY_TAG = "monthly_history"
TEST_LIMIT = 1000
# --save-options names -> SDFDoc.SaveOptions flags, OR-ed together for pdf.Save().
SAVE_OPTIONS = {
    "incremental": SDFDoc.e_incremental,
    "remove-unused": SDFDoc.e_remove_unused,
    "hex-strings": SDFDoc.e_hex_strings,
    "omit-xref": SDFDoc.e_omit_xref,
    "linearized": SDFDoc.e_linearized,
    "compatibility": SDFDoc.e_compatibility,
}


def parse_args():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--template",
                   default=os.path.join(FIXTURES, "Capybara_Profile_10_Fields_With_Monthly_History.docx"))
    p.add_argument("--csv", default=os.path.join(FIXTURES, "capybara_records_1000.csv"))
    p.add_argument("--history", default=os.path.join(FIXTURES, "capybara_monthly_history_12000.csv"),
                   help="monthly observations, joined to --csv on capybara_id")
    p.add_argument("--qrcodes", default=os.path.join(FIXTURES, "qrcodes"))
    p.add_argument("--out", default=os.path.join(HERE, "output"))
    p.add_argument("--start", type=int, default=1, help="first record number (1-based)")
    p.add_argument("--count", type=int, default=None, help="number of records (default: all)")
    p.add_argument("--test", action="store_true",
                   help=f"testing mode: generate at most {TEST_LIMIT} documents")
    p.add_argument("--qr-size", type=float, default=80, help="QR code width/height in points")
    p.add_argument("--processes", type=int, default=1, help="worker processes")
    p.add_argument("--key", default=os.environ.get("APRYSE_LICENSE_KEY", ""))
    p.add_argument("--diagnostics", action="store_true",
                   help="print CPU/thread/memory diagnostics and exit")
    p.add_argument("--no-disk-cache", action="store_true",
                   help="keep SDK working data in memory instead of temp files "
                        "(avoids antivirus scanning of temp files on Windows)")
    p.add_argument("--timings", metavar="CSV",
                   help="also write per-record stage timings (ms) to this CSV file")
    p.add_argument("--save-options", nargs="+", metavar="OPTION", default=["incremental"],
                   choices=sorted(SAVE_OPTIONS) + ["none"],
                   help="SDFDoc save flags, combined: " + ", ".join(sorted(SAVE_OPTIONS))
                        + ", or none (default: incremental)")
    args = p.parse_args()
    args.save_flags = 0
    for name in args.save_options:
        if name != "none":
            args.save_flags |= SAVE_OPTIONS[name]
    if args.test:
        args.count = TEST_LIMIT if args.count is None else min(args.count, TEST_LIMIT)
    return args


def read_text(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def in_container():
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")


def cpu_model():
    for line in (read_text("/proc/cpuinfo") or "").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return platform.processor() or "unknown"


def usable_cpus():
    """CPUs this process may run on (affinity), falling back to the logical count."""
    if hasattr(os, "process_cpu_count"):  # Python 3.13+
        return os.process_cpu_count()
    if hasattr(os, "sched_getaffinity"):  # Linux
        return len(os.sched_getaffinity(0))
    if psutil:
        return len(psutil.Process().cpu_affinity())
    return os.cpu_count()


def cgroup_cpu_limit():
    """CPU quota imposed by a container (e.g. docker run --cpus), or None."""
    v2 = read_text("/sys/fs/cgroup/cpu.max")  # "max 100000" or "200000 100000"
    if v2:
        quota, period = v2.split()
        return None if quota == "max" else int(quota) / int(period)
    quota = read_text("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
    period = read_text("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
    if quota and period and int(quota) > 0:
        return int(quota) / int(period)
    return None


def cgroup_memory_limit():
    """Memory limit imposed by a container (e.g. docker run --memory), or None."""
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        value = read_text(path)
        if value and value != "max" and int(value) < 1 << 60:
            return int(value)
    return None


def gib(n):
    return f"{n / 1024 ** 3:.1f} GiB"


def print_diagnostics(requested_procs):
    usable = usable_cpus()
    cpu_limit = cgroup_cpu_limit()
    mem_limit = cgroup_memory_limit()
    effective = min(usable, int(cpu_limit)) if cpu_limit else usable

    lines = [
        ("Host", platform.node()),
        # Windows build number tells 10 from 11; on Linux the kernel release is enough.
        ("OS", f"{platform.system()} {platform.release()}"
               + (f" {platform.version()}" if sys.platform == "win32" else "")
               + f" ({platform.machine()})"
               + (", in container" if in_container() else "")),
        ("Python", f"{platform.python_version()} ({platform.python_implementation()})"),
        ("Apryse SDK", PDFNet.GetVersionString()),
        ("CPU model", cpu_model()),
        ("Logical CPUs (threads)", os.cpu_count()),
        ("Physical cores", psutil.cpu_count(logical=False) if psutil else "unknown (install psutil)"),
        ("Usable CPUs (affinity)", usable),
        ("Container CPU limit", f"{cpu_limit:g}" if cpu_limit else "none"),
        ("Effective CPUs", effective),
    ]
    if psutil:
        vm = psutil.virtual_memory()
        lines.append(("Memory total / available", f"{gib(vm.total)} / {gib(vm.available)}"))
    lines.append(("Container memory limit", gib(mem_limit) if mem_limit else "none"))
    if requested_procs is not None:
        lines.append(("Worker processes", requested_procs))

    width = max(len(k) for k, _ in lines)
    print("--- Diagnostics " + "-" * 40)
    for k, v in lines:
        print(f"{k:<{width}} : {v}")
    if requested_procs and requested_procs > effective:
        print(f"WARNING: {requested_procs} worker processes requested but only "
              f"{effective} CPU(s) are effectively available.")
    print("-" * 56)


def read_csv(path):
    # utf-8-sig: the CSVs start with a BOM, which would otherwise end up in the first column name.
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load_jobs(args):
    """Return a list of (record_number, row_dict) for the requested range.

    Each row_dict carries its capybara's monthly observations, oldest first,
    under HISTORY_TAG.
    """
    rows = read_csv(args.csv)
    history = {}
    for obs in read_csv(args.history):
        history.setdefault(obs["capybara_id"], []).append(obs)
    for observations in history.values():
        observations.sort(key=lambda o: o["observation_date"])

    end = len(rows) if args.count is None else min(len(rows), args.start - 1 + args.count)
    jobs = []
    for n in range(args.start, end + 1):
        row = dict(rows[n - 1])
        row[HISTORY_TAG] = history.get(row["capybara_id"], [])
        jobs.append((n, row))
    return jobs


def qr_path(qr_dir, record_number):
    return os.path.join(qr_dir, f"SampleQRCode_{record_number:05d}.png")


def output_name(row, record_number):
    return (row.get("capybara_id") or f"record-{record_number:05d}") + ".pdf"


class StageTimer:
    """Wall-clock durations per named stage, e.g. stages.time("save").

    Durations are kept individually so the summary can show percentiles, and
    the instance pickles back from worker processes for merging.
    """

    def __init__(self):
        self.samples = {}  # stage name -> list of seconds, in insertion order

    @contextmanager
    def time(self, stage):
        started = time.perf_counter()
        try:
            yield
        finally:
            self.add(stage, time.perf_counter() - started)

    def add(self, stage, seconds):
        self.samples.setdefault(stage, []).append(seconds)

    def merge(self, other):
        for stage, values in other.samples.items():
            self.samples.setdefault(stage, []).extend(values)


def print_timings(stages, wall):
    """Per-stage table. "% busy" is the share of all worker time in that stage."""
    busy = sum(stages.samples.get("worker total", [])) or wall

    def pct(values, q):
        return values[min(len(values) - 1, int(q * len(values)))]

    order = ["load CSVs", "load JSON", "initialize", "create template", "prepare data",
             "fill template (first)", "fill template", "save", "close", "terminate"]
    rows = []
    for stage, values in sorted(stages.samples.items(),
                                key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order)):
        if stage == "worker total":
            continue
        values = sorted(values)
        total = sum(values)
        rows.append((stage, len(values), total, total / len(values), pct(values, 0.5),
                     pct(values, 0.95), values[-1], total / busy * 100))

    width = max(len(r[0]) for r in rows)
    print("--- Timings " + "-" * 44)
    print(f"{'stage':<{width}} {'count':>6} {'total s':>8} {'mean ms':>8} {'p50 ms':>8} "
          f"{'p95 ms':>8} {'max ms':>8} {'% busy':>7}")
    for stage, n, total, mean, p50, p95, high, share in rows:
        print(f"{stage:<{width}} {n:>6} {total:>8.2f} {mean * 1000:>8.1f} {p50 * 1000:>8.1f} "
              f"{p95 * 1000:>8.1f} {high * 1000:>8.1f} {share:>6.1f}%")
    workers = stages.samples.get("worker total", [])
    if workers:
        # Time not spent inside any worker: process start-up, imports, result pickling.
        print(f"Worker time {sum(workers):.2f}s across {len(workers)} process(es); "
              f"wall {wall:.2f}s; slowest worker {max(workers):.2f}s")
    print("-" * 56)


def run_batch(jobs, args):
    """Fill the template for each job. Runs in its own process when parallel.

    Returns (done, errors, stages, per_record) where per_record holds one
    (record_number, pid, {stage: seconds}) entry per document.
    """
    stages = StageTimer()
    worker_started = time.perf_counter()
    with stages.time("initialize"):
        PDFNet.Initialize(args.key)
        if args.no_disk_cache:
            PDFNet.SetDefaultDiskCachingEnabled(False)
    print(PDFNet.GetVersionString())
    with stages.time("create template"):
        template = Convert.CreateOfficeTemplate(args.template, None)

    done, errors, per_record = 0, [], []
    for record_number, row in jobs:
        doc = StageTimer()
        try:
            with doc.time("prepare data"):
                qr = qr_path(args.qrcodes, record_number)
                if not os.path.isfile(qr):
                    raise FileNotFoundError(qr)
                data = dict(row)
                data[QR_TAG] = {"image_url": qr, "width": args.qr_size, "height": args.qr_size}
                payload = json.dumps(data)
            # The first fill in each process includes one-off warm-up (fonts, layout
            # engine), so it is reported separately rather than skewing the averages.
            with doc.time("fill template (first)" if done == 0 else "fill template"):
                pdf = template.FillTemplateJson(payload)
            with doc.time("save"):
                pdf.Save(os.path.join(args.out, output_name(row, record_number)), args.save_flags)
            with doc.time("close"):
                pdf.Close()
            done += 1
        except Exception as e:  # keep going; report failures at the end
            errors.append(f"record {record_number}: {e}")
        stages.merge(doc)
        per_record.append((record_number, os.getpid(),
                           {stage: values[0] for stage, values in doc.samples.items()}))

    with stages.time("terminate"):
        PDFNet.Terminate()
    stages.add("worker total", time.perf_counter() - worker_started)
    return done, errors, stages, per_record


def write_timings_csv(path, per_record):
    columns = ["prepare data", "fill template", "save", "close"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["record", "pid", "first_in_process"] + [c.replace(" ", "_") + "_ms" for c in columns])
        for record_number, pid, timings in sorted(per_record):
            first = "fill template (first)" in timings
            fill = timings.get("fill template (first)", timings.get("fill template"))
            values = [fill if c == "fill template" else timings.get(c) for c in columns]
            w.writerow([record_number, pid, int(first)]
                       + ["" if v is None else f"{v * 1000:.2f}" for v in values])


def main():
    args = parse_args()
    if args.diagnostics:
        print_diagnostics(None)
        return

    os.makedirs(args.out, exist_ok=True)

    stages = StageTimer()
    with stages.time("load CSVs"):
        jobs = load_jobs(args)
    if not jobs:
        sys.exit("No records in the requested range.")

    procs = max(1, min(args.processes, len(jobs)))
    print_diagnostics(procs)
    print(f"Generating {len(jobs):,} PDFs (records {jobs[0][0]}-{jobs[-1][0]}) "
          f"with {procs} process(es), disk cache {'off' if args.no_disk_cache else 'on'}, "
          f"save options {'+'.join(args.save_options)} "
          f"-> {args.out}")

    started = time.perf_counter()
    if procs == 1:
        results = [run_batch(jobs, args)]
    else:
        chunks = [jobs[i::procs] for i in range(procs)]
        with ProcessPoolExecutor(max_workers=procs) as pool:
            results = list(pool.map(run_batch, chunks, [args] * procs))
    elapsed = time.perf_counter() - started

    done = sum(r[0] for r in results)
    errors = [e for r in results for e in r[1]]
    for e in errors:
        print("ERROR", e, file=sys.stderr)

    for r in results:
        stages.merge(r[2])
    print_timings(stages, elapsed)
    if args.timings:
        write_timings_csv(args.timings, [rec for r in results for rec in r[3]])
        print(f"Per-record timings written to {args.timings}")

    print(f"Done: {done:,} PDFs, {len(errors)} errors in {elapsed:.2f}s "
          f"({elapsed / max(done, 1) * 1000:.1f} ms/PDF, {done / elapsed:.1f} PDFs/s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
