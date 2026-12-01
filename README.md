# Signova

**Live Arabic Sign Language recognition from your webcam.**

Signova recognizes supported alphabet signs and isolated words. Confirm
predictions to build a transcript you can edit, copy, or download as a text
file.

**[Open the live demo](https://signova.bravepond-1c45aeea.germanywestcentral.azurecontainerapps.io/)**

## Try Signova

1. Choose **Alphabet** or **Words**, then select **Start camera** and allow
   browser camera access.
2. Select **Start recognition**. Open **Supported signs** in the translator to
   see the vocabulary available in that mode.
3. Review the preview and confirm the sign to add it to your transcript.

| Mode | Recognition | How to sign |
| --- | --- | --- |
| Alphabet | 31 alphabet signs using AASL31 | Hold one sign steady with your hand in view. |
| Words | Isolated KArSL signs | Keep your hands and shoulders in view. Sign one word, then lower your hands to finish it. |

The **Sign Library** includes video examples for **100 KArSL words** and
photos for 31 alphabet signs.
**Ask Signova** answers questions about the app in Arabic or English.
The first visit after an idle period may take a moment while Azure starts
the app and loads both models.

## Run locally

The Docker image builds the React frontend and runs the FastAPI backend
with both CPU recognition models. Place the trusted checkpoints at these
paths before building.

| Mode | Checkpoint |
| --- | --- |
| Alphabet | `ml/alphabet/checkpoints/aasl31_best.pth` |
| Words | `ml/words/checkpoints/karsl_vocab.pt` |

The checkpoints are supplied through the model handoffs. The MediaPipe
detector assets are included in the repository.
[Alphabet handoff](artifacts/alphabet/README.md) · [Word handoff](ml/words/README.md)

Run from the repository root.

```bash
docker build --platform linux/amd64 -t signova:local .
docker run --rm -p 127.0.0.1:8000:8000 \
  -e 'SIGNOVA_CORS_ORIGINS=["http://localhost:8000"]' signova:local
```

Open the app at [localhost:8000](http://localhost:8000). For development with
Vite and Uvicorn, follow the [frontend setup](frontend/README.md) and
[backend setup](backend/README.md).

## How it works

The React client sends sampled webcam frames to FastAPI over an authenticated
WebSocket. MediaPipe extracts hand or pose landmarks, and CPU PyTorch runs
the selected recognition model. REST endpoints handle confirmation and
transcript edits. The backend keeps active sessions and transcripts in
memory, so a restart ends the session.

| Directory | Contents |
| --- | --- |
| [`frontend/`](frontend/README.md) | React, TypeScript, and Vite client |
| [`backend/`](backend/README.md) | FastAPI, model adapters, and live recognition |
| [`ml/`](ml/README.md) | Model code, detector assets, and evaluation reports |
| [`Chatbot/`](Chatbot/README.md) | Help content and LangChain retrieval |
| [`docs/`](docs/README.md) | Architecture, team guides, and runbooks |

## Deployment and contributing

The demo runs on Azure Container Apps with one Uvicorn worker and up to one
replica. Azure serves the website, API, and WebSocket from one HTTPS origin.
The deployment script pushes the image to a private registry and checks
that both models are ready. [Azure deployment guide](docs/runbooks/azure-deployment.md)

See [START-HERE.md](START-HERE.md) for repository onboarding and
[CONTRIBUTING.md](CONTRIBUTING.md) for the review process.

## License

Signova’s code is distributed under the [MIT License](LICENSE). Dataset
examples and third-party assets follow their respective terms.
[Sign Library sources and attribution](frontend/src/features/sign-library/README.md)
