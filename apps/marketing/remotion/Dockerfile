# Servicio de render de piezas (12.R1): Remotion + Chrome Headless Shell + ffmpeg.
# Multi-arch (linux/amd64 y linux/arm64: producción es Oracle Ampere ARM). El Chrome lo baja
# `remotion browser ensure` (chrome-headless-shell para la arquitectura de la imagen).
#   docker buildx build --platform linux/amd64,linux/arm64 apps/marketing/remotion
FROM node:22-bookworm-slim

# Dependencias de Chromium en Linux (https://www.remotion.dev/docs/miscellaneous/linux-dependencies).
# En Oracle (São Paulo) el build no logra bajar los .deb del CDN de deb.debian.org aunque el índice baja
# bien: se usa una lista de mirrors (Brasil primero, deb.debian.org de respaldo) con reintentos e IPv4.
RUN printf 'http://ftp.br.debian.org/debian\nhttp://deb.debian.org/debian\n' > /etc/apt/mirrors-debian.txt \
 && printf 'http://security.debian.org/debian-security\nhttp://deb.debian.org/debian-security\n' > /etc/apt/mirrors-security.txt \
 && printf 'Types: deb\nURIs: mirror+file:///etc/apt/mirrors-debian.txt\nSuites: bookworm bookworm-updates\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n\nTypes: deb\nURIs: mirror+file:///etc/apt/mirrors-security.txt\nSuites: bookworm-security\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n' > /etc/apt/sources.list.d/debian.sources \
 && printf 'Acquire::Retries "5";\nAcquire::ForceIPv4 "true";\nAcquire::http::Timeout "30";\n' > /etc/apt/apt.conf.d/80reintentos \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates libnss3 libdbus-1-3 libatk1.0-0 libgbm-dev libasound2 libxrandr2 \
      libxkbcommon-dev libxfixes3 libxcomposite1 libxdamage1 libatk-bridge2.0-0 libpango-1.0-0 \
      libcairo2 libcups2 \
 && apt-get clean

WORKDIR /app
COPY package.json package-lock.json ./
# Sin devDependencies: las fuentes ya están en public/fonts y el bundler usa esbuild.
RUN npm ci --omit=dev && npm cache clean --force

COPY . .
# MEDIA_ROOT: carpeta compartida con web/worker (bind mount ./media). Escribible por uid 1000.
RUN mkdir -p /media && chown -R node:node /app /media
USER node
# Descarga el Chrome en la imagen (no en el primer render).
RUN npx remotion browser ensure

ENV NODE_ENV=production MEDIA_ROOT=/media PORT=3000
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --retries=5 \
  CMD node -e "fetch('http://127.0.0.1:3000/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "server.mjs"]
