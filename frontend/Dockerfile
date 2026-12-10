FROM node:24-alpine@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4 AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:24-alpine@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4 AS builder
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
# 로컬 rewrites 목적지는 빌드 시점에 굳는다(standalone). 서버 내부 주소라 NEXT_PUBLIC_로 만들지 않는다.
ARG WEB_INTERNAL_URL=http://web:8000
ARG AI_INTERNAL_URL=http://ai:8000
ARG GAME_INTERNAL_URL=http://game:8000
ENV WEB_INTERNAL_URL=$WEB_INTERNAL_URL \
    AI_INTERNAL_URL=$AI_INTERNAL_URL \
    GAME_INTERNAL_URL=$GAME_INTERNAL_URL
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:24-alpine@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static
COPY --from=builder --chown=node:node /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
