# syntax=docker/dockerfile:1

# ---- deps: install node_modules from the lockfile ----
FROM node:22-alpine AS deps
RUN apk add --no-cache libc6-compat
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# ---- builder: compile the Next.js standalone output ----
FROM node:22-alpine AS builder
WORKDIR /app
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=${NEXT_PUBLIC_API_BASE_URL}
ARG NEXT_PUBLIC_PORTAL_PROXY=0
ENV NEXT_PUBLIC_PORTAL_PROXY=${NEXT_PUBLIC_PORTAL_PROXY}
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

# ---- runner: minimal runtime image, non-root ----
FROM node:22-alpine AS runner
WORKDIR /app
ARG PILOT_REVISION
ENV DUBAI_PILOT_REVISION=${PILOT_REVISION}
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
ENV DUBAI_PORTAL_DATA_DIR=/app/portal-data

RUN addgroup --system --gid 1001 nodejs \
  && adduser --system --uid 1001 --ingroup nodejs nextjs \
  && install -d -m 0700 -o nextjs -g nodejs /app/portal-data

COPY --from=builder --chown=nextjs:nodejs /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

RUN mkdir -p /app/portal-data \
  && chown nextjs:nodejs /app/portal-data \
  && chmod 700 /app/portal-data

USER nextjs
EXPOSE 3000

CMD ["node", "server.js"]
