FROM python:3.12-slim-bookworm
ENV PATH="/srv/.venv/bin:$PATH" DBT_PROFILES_DIR=/srv DBT_SEND_ANONYMOUS_USAGE_STATS=false DBT_LOG_PATH=/tmp/logs DBT_TARGET_PATH=/tmp/target
WORKDIR /srv
RUN pip install --no-cache-dir uv==0.14.0 && useradd --create-home trajectory
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project
COPY dbt_project.yml profiles.yml ./
COPY macros macros
COPY models models
COPY tests tests
USER trajectory
CMD ["sh","-ec","dbt build --target demo && dbt build --target personal"]
