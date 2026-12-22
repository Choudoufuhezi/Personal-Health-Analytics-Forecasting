FROM python:3.12-slim-bookworm AS base
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/srv/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv==0.14.0 && useradd --create-home trajectory
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM base AS test
RUN uv sync --locked --no-install-project
COPY . .
USER trajectory
CMD ["pytest", "-q"]

FROM base AS runtime
RUN install -d -m 700 -o trajectory -g trajectory /home/trajectory/google
COPY . .
USER trajectory
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
