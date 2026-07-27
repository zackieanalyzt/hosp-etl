FROM python:3.11-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

WORKDIR /app

# Install system dependencies (curl for optional health checks)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy and install python dependencies
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# Copy the source code
COPY app/ /app/app/
COPY sync_cli.py /app/
COPY start.sh /app/
COPY README.md /app/

# Expose the API and Dashboard port
EXPOSE 8000

# Default command to run the application
CMD ["python", "app/main.py"]
