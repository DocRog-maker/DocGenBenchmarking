import os
import qrcode

OUTPUT_DIR = "qrcodes"
COUNT = 10_000

os.makedirs(OUTPUT_DIR, exist_ok=True)

for n in range(1, COUNT + 1):
    number = f"{n:05d}"
    text = f"SampleQRCode#{number}"

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=4,
    )

    qr.add_data(text)
    qr.make(fit=True)

    image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    filename = os.path.join(
        OUTPUT_DIR,
        f"SampleQRCode_{number}.png"
    )

    image.save(filename)

print(f"Created {COUNT:,} QR codes in '{OUTPUT_DIR}'")