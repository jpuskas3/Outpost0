FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app.py /app/

RUN mkdir -p /app/data/media

EXPOSE 5001

CMD ["python3", "app.py"]