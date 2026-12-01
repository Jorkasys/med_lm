FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY verdict_rls ./verdict_rls
COPY data ./data
COPY examples ./examples
RUN useradd --create-home verdict && mkdir /state && chown verdict:verdict /state
ENV VERDICT_DB=/state/catalog.sqlite3
USER verdict
EXPOSE 8000
CMD ["uvicorn", "verdict_rls.app:app", "--host", "0.0.0.0", "--port", "8000"]
