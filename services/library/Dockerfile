FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app.py /app/

RUN mkdir -p /app/data/library/databases \
             /app/data/library/files \
             /app/data/library/logs \
             /app/data/library/ai

EXPOSE 5003

CMD ["python3", "app.py"]
