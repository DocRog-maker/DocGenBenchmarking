import csv
import random
from datetime import date, timedelta

COUNT = 10_000
OUTPUT = "permit_sample_data.csv"

random.seed(12345)  # makes the generated dataset reproducible

first_names = [
    "Adi", "Budi", "Citra", "Dewi", "Eka",
    "Farah", "Gita", "Indra", "Joko", "Kartika",
    "Lina", "Maya", "Nadia", "Putra", "Rina"
]

last_names = [
    "Pratama", "Santoso", "Wijaya", "Permata",
    "Saputra", "Lestari", "Nugraha", "Utami"
]

fields = [
    "Computer Science",
    "Environmental Science",
    "Public Health",
    "Education",
    "Economics",
    "Urban Planning",
    "Data Science",
    "Civil Engineering"
]

research_topics = [
    "Urban Transport Patterns",
    "Coastal Water Quality",
    "Digital Public Services",
    "Small Business Development",
    "Waste Management Practices",
    "Public Transport Accessibility",
    "Community Health Services",
    "Renewable Energy Adoption"
]

statuses = [
    "Undergraduate research",
    "Postgraduate research",
    "Institutional research",
    "Independent research"
]

locations = [
    "Pariaman Utara",
    "Pariaman Tengah",
    "Pariaman Selatan",
    "Pariaman Timur"
]


def random_name():
    return f"{random.choice(first_names)} {random.choice(last_names)}"


def random_date(start, end):
    days = (end - start).days
    return start + timedelta(days=random.randint(0, days))


records = []

for i in range(1, COUNT + 1):
    researcher = random_name()

    research_start = random_date(
        date(2026, 1, 1),
        date(2027, 6, 30)
    )

    research_end = research_start + timedelta(
        days=random.randint(14, 180)
    )

    letter_date = research_start - timedelta(
        days=random.randint(7, 60)
    )

    issued_date = research_start - timedelta(
        days=random.randint(1, 6)
    )

    organisation_number = random.randint(1, 500)

    record = {
        "nomor_angka": f"SIM-{i:06d}/2026",

        "izin_nama_pt":
            f"Fictional Research Institute {organisation_number:03d}",

        "izin_no_surat":
            f"REQ-{random.randint(1, 999999):06d}",

        "surat_tgl": letter_date.day,
        "surat_bulan": letter_date.strftime("%B"),
        "surat_tahun": letter_date.year,

        "izin_perihal": "Research authorisation request",

        "izin_nama": researcher,

        # Deliberately synthetic; not intended to model a real NIK.
        "izin_no_identitas": f"TEST-{i:010d}",

        "izin_alamat":
            f"{random.randint(1, 500)} Sample Street, "
            f"Test District {random.randint(1, 30)}",

        "izin_judul":
            random.choice(research_topics),

        "izin_bidang":
            random.choice(fields),

        "izin_tujuan":
            "Academic research and data collection",

        "izin_tempat":
            random.choice(locations),

        "awal_tgl": research_start.day,
        "awal_bulan": research_start.strftime("%B"),
        "awal_tahun": research_start.year,

        "akhir_tgl": research_end.day,
        "akhir_bulan": research_end.strftime("%B"),
        "akhir_tahun": research_end.year,

        "izin_penanggung_jawab":
            random_name(),

        "izin_anggota":
            ", ".join(
                random_name()
                for _ in range(random.randint(1, 4))
            ),

        "izin_status":
            random.choice(statuses),

        "penerima_tgl": issued_date.day,
        "penerima_bulan": issued_date.strftime("%B"),
        "penerima_tahun": issued_date.year,

        # A fake value rather than a real external URL.
        "result_url_qrcode":
            f"DEMO-VERIFY-{i:08d}"
    }

    records.append(record)


with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=records[0].keys()
    )

    writer.writeheader()
    writer.writerows(records)


print(f"Created {len(records):,} records in {OUTPUT}")