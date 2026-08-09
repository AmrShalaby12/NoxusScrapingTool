# API Examples

All tenant-scoped endpoints require a Bearer JWT or scoped `ApiKey` plus `X-Organization-ID`.

```bash
# List catalog
curl http://localhost:8000/api/v1/actors -H "Authorization: Bearer ACCESS_TOKEN"

# List run logs
curl http://localhost:8000/api/v1/runs/RUN_UUID/logs \
  -H "Authorization: Bearer ACCESS_TOKEN" -H "X-Organization-ID: ORG_UUID"

# Export records
curl -L "http://localhost:8000/api/v1/datasets/DATASET_UUID/export?format=csv" \
  -H "Authorization: Bearer ACCESS_TOKEN" -H "X-Organization-ID: ORG_UUID" -o dataset.csv
```

