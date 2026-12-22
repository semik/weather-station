FROM python:3.12-slim
WORKDIR /opt/station
COPY requirements.txt ./app/
RUN pip install --no-cache-dir -r app/requirements.txt tzdata
COPY __init__.py ./app/
COPY renderer ./app/renderer
COPY server ./app/server
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "-m", "app.server"]
