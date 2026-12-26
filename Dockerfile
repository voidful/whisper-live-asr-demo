FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.10.0 \
    && python -m pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY website ./website
ENV HF_HOME=/models
EXPOSE 12380
ENTRYPOINT ["python", "app.py", "--host", "0.0.0.0", "--device", "cpu"]
