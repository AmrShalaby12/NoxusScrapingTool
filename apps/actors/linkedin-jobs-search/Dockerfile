FROM mcr.microsoft.com/playwright/python:v1.59.0-noble
WORKDIR /actor
COPY src/main.py /actor/main.py
RUN useradd --uid 10001 --create-home actor
USER 10001
ENTRYPOINT ["python", "/actor/main.py"]
