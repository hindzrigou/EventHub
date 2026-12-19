FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY faas/notification-dispatcher/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY shared /app/shared
COPY faas/notification-dispatcher /app/fn

EXPOSE 8000
CMD ["uvicorn", "fn.main:app", "--host", "0.0.0.0", "--port", "8000"]
