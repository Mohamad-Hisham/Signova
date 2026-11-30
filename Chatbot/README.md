# Ask Signova

Open **Ask Signova** in the application to ask about camera permissions, letters,
words, the Sign Library, or your transcript. It supports English and Arabic
questions and keeps up to three recent questions for follow-ups. Answers include
links to the relevant screens.

## Run it

Install the chatbot with the backend and start FastAPI and Vite normally.

```bash
python -m pip install -r backend/requirements.lock.txt -r Chatbot/requirements.txt
```

The chatbot retrieves relevant Signova help from a small local knowledge base
using LangChain documents and runnables. By default it returns the retrieved
text in the question’s language. The API is `POST /api/v1/chatbot/ask`, with a
`question` and an optional `history` of up to three previous questions. The
browser keeps this history in the current tab. [Help content](knowledge.json)

## Optional generated answers

Set `SIGNOVA_CHAT_MODEL` and `SIGNOVA_CHAT_BASE_URL` to use an OpenAI-compatible
chat endpoint. Set `SIGNOVA_CHAT_API_KEY` if that endpoint requires credentials.
To use OpenAI’s default endpoint, supply a model name and key. Keep these
settings in the backend environment or repository-root `.env`.

In this mode LangChain sends the submitted question, recent questions, and
retrieved help text to the configured provider. If the provider fails, the
chatbot returns the local help text. The conversation never includes camera
frames, recognition sessions, or transcript contents unless a user types that
information into the chat. [Backend settings](../backend/.env.example)
