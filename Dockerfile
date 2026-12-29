FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/clinicready ./clinicready
COPY frontend ../frontend
COPY agents ../agents
ENV CLINICREADY_DATA=/data PATH="/app/backend/.venv/bin:$PATH"
RUN useradd -r app && mkdir /data && chown app /data
USER app
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "clinicready.api:app", "--host", "0.0.0.0", "--port", "8000"]
