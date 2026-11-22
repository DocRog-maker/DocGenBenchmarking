# Linux image for generate_pdfs.py. Runs on Ubuntu,
# in WSL, and on Windows (Docker Desktop with Linux containers).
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

# The capybara template uses Aptos, which is not packaged for Linux, so the SDK
# substitutes an installed font. fontconfig lets the SDK find the installed fonts.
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

COPY generate_pdfs.py ./
COPY fixtures/ fixtures/

RUN mkdir -p /app/output
VOLUME /app/output

ENTRYPOINT ["python", "generate_pdfs.py"]
