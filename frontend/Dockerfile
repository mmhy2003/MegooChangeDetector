FROM node:24-slim AS base
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm install --global --no-audit --no-fund pnpm@12.11.2
WORKDIR /app

FROM base AS deps
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

FROM deps AS test
COPY . .
CMD ["pnpm", "test"]

FROM deps AS build
COPY . .
RUN pnpm build

FROM node:24-slim AS production
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /app
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
CMD ["node", "server.js"]
