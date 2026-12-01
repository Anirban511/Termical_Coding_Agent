FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

WORKDIR /app
ENV UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

COPY forge ./forge
COPY evals ./evals
COPY examples ./examples
COPY forge.toml ./
RUN uv sync --frozen

ENV PATH="/app/.venv/bin:$PATH"
ENTRYPOINT ["forge"]
CMD ["--help"]
