FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
WORKDIR /actor
RUN useradd --create-home --uid 10001 actor
COPY src /actor/src
RUN mkdir -p /output && chown -R actor:actor /actor /output
USER 10001:10001
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "src/main.py"]
