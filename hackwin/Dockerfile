FROM mcr.microsoft.com/playwright/python:v1.66.0-noble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt
COPY *.py ./
COPY --chmod=755 start.sh /usr/local/bin/start.sh
RUN getent group pwuser >/dev/null || groupadd --system pwuser; \
    if ! id pwuser >/dev/null 2>&1; then useradd --system --gid pwuser --create-home --shell /usr/sbin/nologin pwuser; fi; \
    chmod -R a-w /app && chmod 755 /usr/local/bin/start.sh
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/start.sh"]
