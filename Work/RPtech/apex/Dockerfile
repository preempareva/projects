# Use Python 3.10 slim image
FROM python:3.10-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1
ENV FLASK_APP=app.py
ENV PORT=8005

# Install system dependencies (needed for hdbcli and other packages)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install --no-cache-dir gunicorn

# Copy project files
COPY . .

# Create directory for DuckDB persistence
RUN mkdir -p /app/data/storage
ENV APEX_SALES_DB_ROOT=/app/data/storage

# Expose the application port
EXPOSE 8005

# Run the application using Gunicorn
CMD ["gunicorn", "--bind", "0.0.0.0:8005", "app:create_app()"]
