# Builds the whole app: first the React pages, then the Python server that shows them.
FROM node:24-slim AS pages
WORKDIR /pages
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src src
RUN pip install --no-cache-dir -e .
COPY data data
COPY results results
COPY --from=pages /pages/dist frontend/dist
# Not the root user, so a break-in can do less. /data is where the host attaches its disk.
RUN useradd app && mkdir /data && chown app /data
USER app
# The host sets PORT and OPENROUTER_API_KEY.
CMD ["python", "-m", "reliability_lab.server", "--host", "0.0.0.0", "--model", "openai/gpt-6-luna", \
     "--budget", "0.05", "--database", "/data/chats.db", "--visitor-header", "X-Real-IP"]
