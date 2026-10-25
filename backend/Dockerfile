FROM python:3.12.15-slim
WORKDIR /app
# requirements.txt задаёт прямые зависимости, requirements-tested.txt фиксирует версии всех пакетов, с которыми прошли тесты
COPY backend/requirements.txt backend/requirements-tested.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements-tested.txt
COPY backend/app ./app
RUN useradd --uid 10001 --create-home backend
USER backend
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
