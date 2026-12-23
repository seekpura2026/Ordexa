FROM mcr.microsoft.com/playwright:v1.55.0-noble
RUN apt-get update -qq && apt-get install -y -qq python3-jsonschema python3-yaml python3-cryptography git zip >/dev/null && npm i -g pnpm@10 >/dev/null 2>&1 && git config --system user.email t@example.invalid && git config --system user.name t && git config --system --add safe.directory '*'
ENV NEXT_TELEMETRY_DISABLED=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0
WORKDIR /app
COPY app/package.json /app/
RUN pnpm install --silent
COPY app/ /app/
