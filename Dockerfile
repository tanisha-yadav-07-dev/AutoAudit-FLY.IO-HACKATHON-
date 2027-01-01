FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# libatomic1 is required by Playwright's bundled Node.js driver on Debian slim.
# util-linux provides setpriv for the isolated web-process privilege drop.
RUN apt-get update \
    && apt-get install -y --no-install-recommends passwd util-linux ca-certificates libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY hackwin/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache/pip

COPY hackwin/*.py ./
COPY hackwin/skills/ ./skills/
COPY --chmod=755 hackwin/start.sh /usr/local/bin/start.sh

# The startup script must begin as root to create protected runtime paths and
# launch the isolated supervisor; the web application itself drops to pwuser.
RUN groupadd --system pwuser \
    && useradd --system --gid pwuser --create-home --shell /usr/sbin/nologin pwuser \
    && chmod -R a-w /app \
    && chmod 755 /usr/local/bin/start.sh

ENV PORT=8080
EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/start.sh"]
