FROM python:3.11-slim

WORKDIR /app

COPY privacy-requirements.txt /tmp/privacy-requirements.txt
COPY context-cache-gateway/requirements.txt /tmp/gateway-requirements.txt
RUN pip install --no-cache-dir -r /tmp/privacy-requirements.txt -r /tmp/gateway-requirements.txt

COPY privacy /app/privacy
COPY context-cache-gateway /app/context-cache-gateway

ENV PYTHONPATH=/app:/app/context-cache-gateway
EXPOSE 4100

CMD ["uvicorn", "app:app", "--app-dir", "/app/context-cache-gateway", "--host", "0.0.0.0", "--port", "4100"]
