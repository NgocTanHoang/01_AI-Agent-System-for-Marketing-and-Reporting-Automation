# API Reference

## Health and Runtime

### GET /api/health
Returns service health, database availability, processed report count, latest report name, pipeline status, provider connectivity flags, and whether mock mode is active.

### GET /api/model-info
Returns primary model info, fallback provider info, and router configuration such as `selected_mode`, `mock_mode`, and `nvidia_rpm_limit`.

## Pipeline Endpoints

### POST /api/run-pipeline
Starts a new pipeline run and returns a queued response with `run_id`, `status`, and a message.

### POST /run
Legacy alias for starting a pipeline run.

### GET /api/pipeline-status
Returns the current pipeline state, including run ID, status, timestamps, persisted artifact paths, and per-agent status records.

### GET /api/agent-logs
Returns the agent execution log list for the latest run or for a specified `run_id`.

### GET /api/run-history
Returns recent persisted runs with status, timestamps, report path, and dashboard path metadata.

## Dashboard Endpoints

### GET /api/dashboard-data
Returns the dashboard payload for the latest run or a specified `run_id`.

The response includes:

- `kpi_cards`
- `charts`
- `agent_status`
- `insights`
- `recommendations`
- `last_run`

### GET /api/kpi-summary
Legacy endpoint that returns only the `kpi_cards` portion of the dashboard payload.

### GET /api/social-posts
Legacy endpoint that returns the current dashboard insight list as `posts`.

## Report Endpoints

### GET /api/reports
Returns the persisted markdown reports with report IDs, filenames, timestamps, sizes, and run IDs.

### GET /api/report/{report_id}
Returns the full markdown content and metadata for a single report.

## SSE Endpoints

### GET /api/stream/pipeline-status
Streams pipeline-state updates as Server-Sent Events.

### GET /api/stream/agent-logs
Streams agent-log updates as Server-Sent Events.
