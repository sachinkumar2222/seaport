FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY updated_app_seaport.py .
COPY seaport/ ./seaport/

RUN mkdir -p /app/data

EXPOSE 5003

CMD ["python", "updated_app_seaport.py"]
