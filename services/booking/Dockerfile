FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY services/booking/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY shared /app/shared
COPY services/booking /app/booking

EXPOSE 8000
CMD ["uvicorn", "booking.infrastructure.api:app", "--host", "0.0.0.0", "--port", "8000"]
