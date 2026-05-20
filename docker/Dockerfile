# Use Python 3.9 slim as base image (Debian Bullseye-based)
FROM python:3.9-slim

# Set working directory inside the container
WORKDIR /app

# Copy backend Flask app
COPY app /app

# Copy templates, CSS, and index.html from main javelin directory
COPY app/templates /app/templates
COPY javelin.css /app/static/javelin.css
COPY index.html /app/templates/index.html

# Copy static files from frontend
COPY app/static /app/static

# Create instance, 4instance, and tmp directories
RUN mkdir -p /app/instance /app/4instance /app/tmp

# Copy Python dependencies
COPY docker_requirements.txt /app/requirements.txt

# Install Python dependencies
RUN pip install --no-cache-dir -r /app/requirements.txt

# Install required Debian packages
RUN apt-get update || true && \
    apt-get install -y --no-install-recommends debian-archive-keyring && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
    nginx \
    netcat-openbsd \
    libgl1 \
    libglib2.0-0 && \
    rm -rf /var/lib/apt/lists/*

# Fix permissions for Nginx, instance, 4instance, and tmp directories
RUN mkdir -p /run/nginx /app/instance /app/4instance /app/tmp && \
    chown -R www-data:www-data /run/nginx /app/instance /app/4instance /app/tmp && \
    chmod -R u+rw /app/instance /app/4instance /app/tmp

# Copy custom Nginx config
COPY docker/nginx.conf /etc/nginx/nginx.conf

# Generate a random secret key
RUN python -c "import secrets; print(f'FLASK_SECRET_KEY={secrets.token_hex(16)}')" > /app/.env

# Expose ports
EXPOSE 80 5000

# Entrypoint to start Flask (via Gunicorn), then Nginx
CMD ["bash", "-c", "\
  source /app/.env && \
  gunicorn -w 4 -b 0.0.0.0:5000 app:app --log-level debug & \
  while ! nc -z localhost 5000; do sleep 0.1; done; \
  nginx -g 'daemon off;' \
"]
