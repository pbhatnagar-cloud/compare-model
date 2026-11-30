# Compare Model

A local web app that lists the top Hugging Face models for nine model types and lets you test the matching models on OpenRouter. It shows prices, lets you set a max-output-token limit, and keeps a run history.

## Run

```sh
./start.sh      # starts in the background and opens the browser
./stop.sh       # stops it
```

Or run it in the foreground with `python3 server.py`, then open http://127.0.0.1:8787. You need Python 3.9 or later. It uses only the standard library, so there's nothing to install.

Set `PORT=9000` to use a different port, for example `PORT=9000 ./start.sh`. The server listens on 127.0.0.1 only. When started with `start.sh`, server output goes to `server.log`.

## Configuration

Copy `.env.example` to `.env` and add your key. The app reads `OPENROUTER_API_KEY` (and optionally `OPENROUTER_BASE_URL`) from `.env` in this folder. The key stays on the server; the browser only talks to the local server.

## Model types

Each tab shows the top 30 Hugging Face models for one pipeline tag, plus the OpenRouter models you can test for that type, cheapest first.

| Tab | Hugging Face tag | OpenRouter models shown | Called on | Input |
|---|---|---|---|---|
| Text Generation | `text-generation` | Chat models with text-only output | `/chat/completions` | Prompt |
| Any-to-Any | `any-to-any` | Chat models that take audio or video, or return more than one kind of output | `/chat/completions` | Prompt, plus an optional image or audio file |
| Image-Text-to-Text | `image-text-to-text` | Chat models that take images and return text | `/chat/completions` | Prompt and image |
| Image-to-Text | `image-to-text` | Same models as Image-Text-to-Text, with a captioning prompt | `/chat/completions` | Image (prompt optional) |
| Image-to-Image | `image-to-image` | Models that take an image and return an image | `/images` (or chat for chat-only models) | Edit instruction and image |
| Text-to-Image | `text-to-image` | Models that return images | `/images` (or chat for chat-only models) | Image description |
| Text-to-Video | `text-to-video` | Video models | `/videos` | Video description, length, resolution |
| Text-to-Speech | `text-to-speech` | Speech models | `/audio/speech` | Text and voice |
| Speech-to-Text | `automatic-speech-recognition` | Audio-input chat models and dedicated transcription models | `/chat/completions` or `/audio/transcriptions` | Audio (upload or record) |

Images can be uploaded or given as a URL. Audio can be uploaded or recorded in the browser. Formats other than WAV and MP3 are converted to 16 kHz mono WAV.

## Prices and budget filter

Each tab has a budget checkbox and shows prices in its own unit:

| Type | Price shown | Budget filter |
|---|---|---|
| Text, any-to-any, image to text | $ per 1M input / output tokens | Under $1 per 1M tokens |
| Image generation and editing | Estimated $ per 1024px image (1290 output tokens) | Under ~$0.10 per image |
| Video | Estimated $ per 5-second clip, from the model's per-second rates | Under ~$0.50 per 5-second clip |
| Speech | Estimated $ per 1,000 characters (about one minute of speech) | Under ~$0.02 per 1,000 characters |
| Speech-to-text | $ per 1M tokens, or $ per audio minute | Under $1 per 1M tokens, or under $0.01 per minute |

Estimates are only for comparing models. The real cost OpenRouter charged is shown after each run and saved in the run history:

- Chat, image and video runs report their cost in the response.
- Speech runs don't. The app looks the cost up from OpenRouter's generation record a few seconds after the run.
- Video models priced by tokens (such as Seedance) have no per-second price. They show "token-priced" and are hidden while the budget filter is on.

## Comparing models

Compare up to 3 models side by side:

1. Pick the first model in the tester.
2. Click **+ Add a model to compare** (up to twice), or click **+ compare** next to a match in the Hugging Face table.
3. Click **Run all 2** or **Run all 3**.

Every model gets the same prompt, file, system prompt and max tokens, and they run at the same time. Results appear in the full-width **Comparison** section, one column per model, each with its output, tokens, cost and time. The fastest and cheapest results are tagged. A model that fails shows its error in its own column without stopping the others. Each model's run is also saved to the run history.

Type-specific settings:

- **Text-to-Speech:** each model has its own voice picker, since voices differ by model. Only a single result plays automatically.
- **Text-to-Video:** the length and resolution pickers follow the first model. Each other model uses the nearest length it supports, and the same resolution if it supports it, otherwise its default.

The models chosen for comparison are remembered per tab in your browser.

## Notes

- Hugging Face and OpenRouter lists are cached for 15 minutes. Restart the server to refresh them sooner.
- "Exact" matches use OpenRouter's `hugging_face_id` field. "Similar" matches are by model name and may be a different size or version.
- `:batch` model variants are hidden because they can't be called through the chat endpoint.
- Video jobs run in the background on OpenRouter. The app checks progress every 8 seconds, for up to 20 minutes, then plays the finished video. You're charged when the job completes.
- Voices and supported audio formats come from OpenRouter's speech model list. The app asks for MP3 when the model supports it, otherwise WAV or raw PCM, which it wraps as WAV so the browser can play it.
- Video generation doesn't work while OpenRouter's zero-data-retention (ZDR) setting is on, and many image models don't either. Requests to those models fail with "ZDR violation (account settings)". Change this at https://openrouter.ai/settings/privacy.
- The header line "Key OK · $X left of $Y" is the spending limit and remaining amount for the API key in `.env`, from OpenRouter's `/key` endpoint. It isn't your account credit balance. You can see the key's limit at https://openrouter.ai/settings/keys.
- Run history (the last 50 runs) is kept in your browser's local storage.

## Local API

The browser only calls these routes on the local server, which forwards them to OpenRouter with the key:

| Route | Purpose |
|---|---|
| `GET /api/hf?category=&sort=` | Top Hugging Face models for a type (`downloads`, `likes` or `trendingScore`) |
| `GET /api/models` | All OpenRouter models |
| `GET /api/videomodels`, `GET /api/speechmodels` | Video durations, resolutions and prices; speech voices and formats |
| `GET /api/key` | API key limit and usage |
| `GET /api/generation?id=` | Cost of a finished generation (used for speech) |
| `POST /api/run` | Chat completion |
| `POST /api/transcribe` | Dedicated transcription models |
| `POST /api/images` | Image generation and editing |
| `POST /api/speech` | Text-to-speech; returns the audio as base64 JSON |
| `POST /api/video`, `GET /api/video/<id>`, `GET /api/video/<id>/content` | Start a video job, check it, download the file |

## License

MIT. See [LICENSE](LICENSE).
