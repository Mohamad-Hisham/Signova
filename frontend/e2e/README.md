# Browser integration tests

Run the Playwright suite from `frontend/` with the normal frontend and backend
dependencies installed. Install Chromium with `npx playwright install chromium`.
The suite starts FastAPI and Vite when needed. It reuses existing local servers
on ports 8000 and 5173 during development.

The alphabet test uses the checked-in Alef and Beh photos and the real AASL31
checkpoint to confirm different and repeated letters in one capture stream.
For the word test, set `SIGNOVA_E2E_WORD_CLIP` to the authorized
`hospital_92_signer01.mp4` from the KArSL examples and install the word checkpoint
under `ml/words/checkpoints/`. Keep the clip local. The test decodes it with
OpenCV, which is included in the backend model dependencies.

```bash
SIGNOVA_E2E_WORD_CLIP=/absolute/path/hospital_92_signer01.mp4 npm run test:e2e
```

The configuration uses the repository's `.venv/bin/python` when available.
Set `SIGNOVA_E2E_PYTHON` to use a different Python environment. Set
`SIGNOVA_E2E_EXTERNAL_MEDIA=1` to verify visible word videos play and that
enlarging a card moves the same playing video into the dialog.
Ordinary runs exercise the player fallback without requiring the external host.

The fixture camera supplies browser video frames. The normal sampler encodes
them as JPEGs and sends them to the real FastAPI WebSocket for native model
inference. The suite also checks the Sign Library catalogue and image APIs,
transcript confirmation, spacing, edit, clipboard, server export, clear, end,
delete, and active mode switching. A fixture camera verifies the integration
path. Physical camera controls and signing accuracy across users require
separate device and signer testing.
