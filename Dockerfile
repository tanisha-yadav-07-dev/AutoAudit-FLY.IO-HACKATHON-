FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# The public landing page is standard-library only. Do not install Playwright,
# provider SDKs, database drivers, or copy legacy admin/agent modules here.
RUN groupadd --system --gid 10001 web     && useradd --system --uid 10001 --gid web --no-create-home --shell /usr/sbin/nologin web

COPY --chown=web:web hackwin/public.py /app/public.py

USER 10001:10001
ENV PORT=8080
EXPOSE 8080

CMD ["python", "-I", "-B", "/app/public.py"]
