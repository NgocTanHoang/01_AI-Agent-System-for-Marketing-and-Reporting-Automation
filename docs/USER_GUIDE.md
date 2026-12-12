# User guide

Start with the [local demo](../README.md#quick-start). The interface uses Vietnamese labels. The following sections describe responsibilities. The application does not enforce separate roles.

## Marketing team

### Answer a sales question

1. Open [AI Workspace](../frontend/src/App.jsx) at `/`. Start a new analysis with **Phân tích mới** or choose a task card and edit the prompt.
2. Choose **SQL Metrics** and ask “Doanh thu và ASP tại Đông Nam Bộ trong quý 1 năm 2026 là bao nhiêu?” Use a region present in your data and include the year. Send with the arrow button.
3. **Auto** chooses a branch. **Fast-track** uses the analyst for a quick lookup. **Full Strategy** requests more analysis. Wait for the run to finish before starting another.
4. Check the displayed scope and units. ASP is revenue per unit. AOV needs an order identifier. Blank or unavailable results should never be entered as zero.

### Check a recommendation

Select **Knowledge** for a brand question, for example “Brand guideline quy định giọng văn như thế nào?” Ask an administrator to enable RAG v2 and publish the relevant playbook first. Choose **Hybrid** when the question also needs sales evidence.

Open **Kiểm chứng** to inspect available [sources](../frontend/src/components/EvidenceViewer.jsx) and [agent activity](../frontend/src/components/TelemetryPanel.jsx). Read any [abstention notice](../frontend/src/components/AbstentionBanner.jsx). Compare the quoted text, source version, market and period with the claim. When evidence is missing, narrow the question or request a reviewed source. Mock responses demonstrate the workflow and should not drive spending decisions.

### Review and export

- [Bảng điều hành KPI](../frontend/src/pages/Overview.jsx) at `/dashboard/overview` shows the latest analysis, KPI cards and charts. Use the information icons for formulas. Budget-based ROI and ROAS are estimates. Check the run ID before comparing charts with a report.
- **Cập nhật phân tích** in the [dashboard layout](../frontend/src/layout/Layout.jsx) starts another run. It can change the latest results.
- [Thư viện Báo cáo](../frontend/src/pages/Reports.jsx) at `/dashboard/reports` lets you find a report by title, run ID or filename, preview it, pin it with **Ghim**, download Markdown with **Xuất .md**, or use the browser print dialog with **In / PDF**. Review the entire document and remove confidential information before sharing.
- Reopen a recent run from the workspace sidebar. Pinning helps find the run again. It does not create a backup.

## Knowledge and AI administrators

### Review a document

1. Open [Kho tri thức](../frontend/src/pages/Knowledge.jsx) at `/dashboard/knowledge`. Check the RAG v2 indicator, source count, published chunks and sync status.
2. Select an approved TXT, Markdown, CSV, XLSX, DOCX or YAML file up to 10 MiB. Set a title, domain and type if known. Upload and locate the new source by title or ID.
3. Select the source and review chunks, versions and audit entries. Check dates, provenance and instructions embedded in the text. Enter a reason for each decision.
4. For an ordinary draft, submit it for review, verify it after inspection, then publish. The [workflow](../src/rag/lifecycle.py) is `DRAFT → PENDING_REVIEW → VERIFIED → PUBLISHED`. Quarantined sources cannot go directly to verification or publication. Restoration after archival is not publication.
5. Confirm **SYNCED** and inspect a query against the published material. If drift persists, back up the store and use **Re-index BM25 & Vector** while no other writes are running. Check status again. Review deprecation, archive and soft-delete actions carefully because they can remove evidence from retrieval.

### Adjust runtime behavior

[Settings](../frontend/src/pages/Settings.jsx) at `/dashboard/settings` control mock mode, RAG v2, retrieval mode, top K (1–20), language and topic. Save while the pipeline is idle. [Runtime changes](../src/core/pipeline.py) are shared by the current server process and reset on restart. A configured key indicator does not verify a live request. Keep mock mode enabled for demos and use only approved data with external providers.

| Symptom | Check |
|---|---|
| No dashboard or report | Complete an analysis, then compare the run ID and status. |
| HTTP 409 or 429 | Wait for completion or honor the Retry-After header. |
| Missing citations | Check route, RAG v2 flag, publication, index status and source relevance. |
| Readiness fails | Inspect `/api/ready` locally and follow the [operator guide](DEVELOPER_AND_DEPLOYMENT_GUIDE.md). |

[Feature and API matrix](ARCHITECTURE.md#core-feature-matrix) · [Known limitations](KNOWN_LIMITATIONS.md)
