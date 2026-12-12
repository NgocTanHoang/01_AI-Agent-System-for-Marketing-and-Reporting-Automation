# AI Marketing Intelligence Platform UI

[React routing](src/RootRouter.jsx) connects the workspace, dashboard, reports, knowledge library and settings. Run the FastAPI server on port 8000 using the [local setup](../README.md#quick-start). From this directory run `npm ci` and `npm run dev`. [Vite](vite.config.js) proxies `/api` to `127.0.0.1:8000`. [The client](src/api/api.js) uses `VITE_API_BASE_URL` only in development and same-origin paths in production.

Run `npm run lint`, `npm run build` and `npm run test:workspace` in order. With the project Python environment active and Playwright Chromium installed, `npm run capture:docs` regenerates screenshots on an isolated mock server. See [development instructions](../docs/DEVELOPER_AND_DEPLOYMENT_GUIDE.md).
