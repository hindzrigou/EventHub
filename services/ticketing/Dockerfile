FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY services/ticketing/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY shared /app/shared
COPY services/ticketing /app/ticketing

EXPOSE 8000
CMD ["uvicorn", "ticketing.infrastructure.api:app", "--host", "0.0.0.0", "--port", "8000"]
