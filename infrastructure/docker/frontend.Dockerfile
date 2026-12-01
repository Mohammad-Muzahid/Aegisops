# AegisOps dashboard (Next.js standalone server).
# Build from the repository root: docker build -f infrastructure/docker/frontend.Dockerfile .
# The API address is fixed at build time (Next.js rewrites): --build-arg AEGISOPS_API_URL=http://api:8100
FROM node:24-alpine AS deps
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM node:24-alpine AS build
WORKDIR /app
ARG AEGISOPS_API_URL=http://api:8100
ENV AEGISOPS_API_URL=$AEGISOPS_API_URL NEXT_OUTPUT=standalone NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules node_modules
COPY frontend .
RUN npm run build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3100 HOSTNAME=0.0.0.0
COPY --from=build --chown=node /app/.next/standalone ./
COPY --from=build --chown=node /app/.next/static .next/static
COPY --from=build --chown=node /app/public public
USER node
EXPOSE 3100
CMD ["node", "server.js"]
