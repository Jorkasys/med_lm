FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY verdict_rls ./verdict_rls
COPY data ./data
COPY examples ./examples
COPY scripts/update_reference.py scripts/sync_reference.py scripts/rule_workbench.py scripts/therapy_catalog.py scripts/mis_gateway.py scripts/demo_integrations.py ./scripts/
RUN useradd --create-home verdict && mkdir /state && chown verdict:verdict /state
ENV VERDICT_DB=/state/catalog.sqlite3 VERDICT_REFERENCE_DB=/state/reference.sqlite3 VERDICT_THERAPY_DIR=/state/therapy
USER verdict
EXPOSE 8000
CMD ["uvicorn", "verdict_rls.app:app", "--host", "0.0.0.0", "--port", "8000"]
