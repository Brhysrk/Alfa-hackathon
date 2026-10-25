# Один контейнер для Hugging Face Spaces (Docker SDK): nginx отдаёт сайт и передаёт /api в backend,
# backend работает на SQLite внутри контейнера. Собирается из каталога, который готовит scripts/build_space.py.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends nginx-light \
    && rm -rf /var/lib/apt/lists/*
# HF запускает контейнер от пользователя с uid 1000
RUN useradd -m -u 1000 user
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend/app backend/app
COPY ml ml
COPY site /app/site
COPY nginx.conf start.sh /app/
RUN chmod +x /app/start.sh && chown -R user:user /app
USER user
ENV HOME=/home/user
EXPOSE 7860
CMD ["/app/start.sh"]
