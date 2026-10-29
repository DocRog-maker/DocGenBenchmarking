"""Generate permit PDFs from the DOCX template using Apryse DocGen.

Each CSV row fills one copy of the template. Row N (1-based, excluding the
header) is paired with qrcodes/SampleQRCode_NNNNN.png, which replaces the
{{result_url_qrcode}} tag in the template as an image.

Examples:
    python generate_pdfs.py                       # all records, 1 process
    python generate_pdfs.py --count 100           # first 100 records
    python generate_pdfs.py --test                # at most 1000 records
    python generate_pdfs.py --start 501 --count 500 --processes 4
    python generate_pdfs.py --diagnostics         # CPU/thread/memory info only
    python generate_pdfs.py --test --no-disk-cache  # faster on Windows with antivirus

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

from apryse_sdk import PDFNet, Convert, SDFDoc

try:  # optional; adds physical core count and memory figures
    import psutil
except ImportError:
    psutil = None

HERE = os.path.dirname(os.path.abspath(__file__))
QR_TAG = "result_url_qrcode"
TEST_LIMIT = 1000


def parse_args():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--template", default=os.path.join(HERE, "Template DOCX DPMPTSP Pariaman.docx"))
    p.add_argument("--csv", default=os.path.join(HERE, "permit_sample_data.csv"))
    p.add_argument("--qrcodes", default=os.path.join(HERE, "qrcodes"))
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
    args = p.parse_args()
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


def load_jobs(args):
    """Return a list of (record_number, row_dict) for the requested range."""
    with open(args.csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    end = len(rows) if args.count is None else min(len(rows), args.start - 1 + args.count)
    return [(n, rows[n - 1]) for n in range(args.start, end + 1)]


def qr_path(qr_dir, record_number):
    return os.path.join(qr_dir, f"SampleQRCode_{record_number:05d}.png")


def output_name(row, record_number):
    # nomor_angka looks like "SIM-000001/2026"; make it filename-safe.
    return row.get("nomor_angka", f"record-{record_number:05d}").replace("/", "_") + ".pdf"


def run_batch(jobs, args):
    """Fill the template for each job. Runs in its own process when parallel."""
    PDFNet.Initialize(args.key)
    print(PDFNet.GetVersionString())
    if args.no_disk_cache:
        PDFNet.SetDefaultDiskCachingEnabled(False)
    template = Convert.CreateOfficeTemplate(args.template, None)

    done, errors = 0, []
    totalFill= 0
    for record_number, row in jobs:
        try:
            qr = qr_path(args.qrcodes, record_number)
            if not os.path.isfile(qr):
                raise FileNotFoundError(qr)
            data = dict(row)
            data[QR_TAG] = {"image_url": qr, "width": args.qr_size, "height": args.qr_size}
            startedFill = time.perf_counter()
            pdf = template.FillTemplateJson(json.dumps(data))
            endedFill = time.perf_counter()
            elapsedFill = endedFill-startedFill
            totalFill+=elapsedFill
         
            pdf.Save(os.path.join(args.out, output_name(row, record_number)), SDFDoc.e_linearized)
            pdf.Close()
            done += 1
        except Exception as e:  # keep going; report failures at the end
            errors.append(f"record {record_number}: {e}")
    print(totalFill)
    PDFNet.Terminate()
    return done, errors


def main():
    args = parse_args()
    if args.diagnostics:
        print_diagnostics(None)
        return

    os.makedirs(args.out, exist_ok=True)

    jobs = load_jobs(args)
    if not jobs:
        sys.exit("No records in the requested range.")

    procs = max(1, min(args.processes, len(jobs)))
    print_diagnostics(procs)
    print(f"Generating {len(jobs):,} PDFs (records {jobs[0][0]}-{jobs[-1][0]}) "
          f"with {procs} process(es), disk cache {'off' if args.no_disk_cache else 'on'} "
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

    print(f"Done: {done:,} PDFs, {len(errors)} errors in {elapsed:.2f}s "
          f"({elapsed / max(done, 1) * 1000:.1f} ms/PDF, {done / elapsed:.1f} PDFs/s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
