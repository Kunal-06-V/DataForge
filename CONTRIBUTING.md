# Contributing

Follow the local setup in the [README](README.md). Keep environment files, storage, and test artifacts out of Git.

- Authorize every new workspace resource endpoint and validate ownership when accepting related IDs.
- Add an Alembic migration for schema changes and check it in an empty test database.
- Keep original datasets immutable. Stream operations or use disk-backed processing for global operations.
- Use the shared React components and API client. Follow the [Stitch design system](design/stitch_dataforge_enterprise_data_platform/dataforge_design_system.md).
- Run the backend suite, React suite and build, and relevant browser tests. Use synthetic fixtures for tests and screenshots.
