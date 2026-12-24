FROM node:26-alpine AS build
WORKDIR /src
RUN npm install -g pnpm@12.30.1
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1 BUILD_STANDALONE=1
RUN pnpm build

FROM node:26-alpine
WORKDIR /srv
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /src/.next/standalone ./
COPY --from=build --chown=node:node /src/.next/static ./.next/static
COPY --from=build --chown=node:node /src/scripts/migrate.mjs ./scripts/migrate.mjs
COPY --from=build --chown=node:node /src/migrations ./migrations
USER node
EXPOSE 3000
HEALTHCHECK --interval=2s --timeout=3s --start-period=20s --retries=15 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/api/health').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
CMD ["node", "server.js"]
