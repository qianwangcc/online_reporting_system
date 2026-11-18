FROM python:3.12-slim

WORKDIR /app
COPY backend /app/backend
COPY config /app/config
COPY scientific_modules /app/scientific_modules
RUN pip install --no-cache-dir /app/backend \
    && pip install --no-cache-dir -r /app/scientific_modules/vcf_preprocessing/requirements.txt
ENV PYTHONPATH=/app/backend
ENV ORS_CONFIG_PATH=/app/config/platform.yaml
ENV ORS_SCIENTIFIC_MODULES_ROOT=/app/scientific_modules
ENV ORS_MODULE_WORK_ROOT=/data/module_work
WORKDIR /app/backend
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
