FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY simsvc ./simsvc
RUN useradd --uid 10001 --no-create-home sim && mkdir -p /data /state && chown sim /data /state
USER sim
EXPOSE 8000
CMD ["uvicorn", "simsvc.app:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "warning"]
