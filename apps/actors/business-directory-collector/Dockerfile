FROM python:3.12-slim
WORKDIR /actor
RUN useradd --create-home --uid 10001 actor
RUN pip install --no-cache-dir httpx==0.27.2 beautifulsoup4==4.12.3
COPY src /actor/src
RUN mkdir -p /output && chown -R actor:actor /actor /output
USER 10001:10001
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "src/main.py"]
