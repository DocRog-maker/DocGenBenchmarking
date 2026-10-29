# Linux image for generate_pdfs.py. Runs on Ubuntu and on Windows (Docker
# Desktop with Linux containers).
#
#   docker build -t docgen-benchmark .
#   docker run --rm -e APRYSE_LICENSE_KEY -v "<host dir>:/app/output" docgen-benchmark --test
#
# Generated PDFs are written to /app/output, which is meant to be a mounted
# volume; nothing is generated at build time.

FROM python:3.11-slim

# Keep in step with the SDK installed on Windows for comparable benchmarks.
# Override with --build-arg APRYSE_SDK_VERSION=<version>.
ARG APRYSE_SDK_VERSION=12.2.1

# The template uses Times New Roman (Microsoft core fonts) and Tahoma
# (substituted by DejaVu Sans). fontconfig lets the SDK find them.
RUN sed -i 's/^Components: main$/Components: main contrib/' /etc/apt/sources.list.d/debian.sources \
 && echo "ttf-mscorefonts-installer msttcorefonts/accepted-mscorefonts-eula select true" | debconf-set-selections \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      fontconfig ttf-mscorefonts-installer fonts-liberation fonts-dejavu-core \
 && fc-cache -f \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "apryse-sdk==${APRYSE_SDK_VERSION}" psutil \
      --extra-index-url=https://pypi.apryse.com

WORKDIR /app

COPY ["Template DOCX DPMPTSP Pariaman.docx", "permit_sample_data.csv", "generate_pdfs.py", "./"]
COPY qrcodes/ qrcodes/

RUN mkdir -p /app/output
VOLUME /app/output

ENTRYPOINT ["python", "generate_pdfs.py"]
