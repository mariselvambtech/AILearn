FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    AI_SERVER_HOST=127.0.0.1 \
    AI_SERVER_PORT=8765 \
    TOKEN=cloud-session-token \
    WEBAI_HEADLESS=true \
    PYTHONPATH=/app/webai_local_server:/app/webai_playwright_python

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libatomic1 \
    && rm -rf /var/lib/apt/lists/*


COPY webai_local_server/webai_dashboard/requirements.txt /tmp/dashboard-requirements.txt
COPY webai_playwright_python/requirements.txt /app/webai_playwright_python/requirements.txt
RUN pip install --no-cache-dir -r /tmp/dashboard-requirements.txt \
    -r /app/webai_playwright_python/requirements.txt \
    websockets>=11.0 \
    beautifulsoup4>=4.12.0 \
    python-dotenv>=1.0.0 \
    pandas>=2.0.0 \
    openpyxl>=3.1.0 \
    python-docx>=1.1.0 \
    && playwright install --with-deps chromium

COPY webai_local_server /app/webai_local_server
COPY webai_playwright_python/webai_playwright /app/webai_playwright_python/webai_playwright
COPY webai_playwright_python/run_autonomous.py /app/webai_playwright_python/run_autonomous.py
COPY webai_playwright_python/run_from_task_txt_guided.py /app/webai_playwright_python/run_from_task_txt_guided.py
COPY webai_playwright_python/run_skill.py /app/webai_playwright_python/run_skill.py
COPY webai_playwright_python/dash_synthesize.py /app/webai_playwright_python/dash_synthesize.py

WORKDIR /app/webai_local_server

EXPOSE 8080 8765

CMD ["python", "/app/webai_local_server/start_cloud_services.py"]
