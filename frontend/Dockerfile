FROM node:22.23.4-alpine AS build
WORKDIR /frontend
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN npm install --global pnpm@11.25.0 && pnpm install --frozen-lockfile
COPY frontend/ ./
ARG VITE_API_URL=/api
# Образ для проверки всегда ходит в настоящий backend: переменная окружения сильнее любого .env в каталоге frontend,
# поэтому режим заглушек из локальной разработки в образ не попадает.
ARG VITE_USE_MOCKS=false
ENV VITE_API_URL=$VITE_API_URL VITE_USE_MOCKS=$VITE_USE_MOCKS
RUN pnpm run build
FROM nginx:1.28.3-alpine
COPY --from=build /frontend/dist /usr/share/nginx/html
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
