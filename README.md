# The TRanslateProject

A production-ready static React client for live English ↔ Yorùbá speech transcription and translation. The browser captures microphone audio with an AudioWorklet, converts it to 16 kHz mono PCM, and streams binary frames directly to a separately deployed WebSocket backend.

The product name lives in `src/config.ts`, so it can be renamed in one place.

## Requirements

- Node.js 20 or newer
- npm 10 or newer
- A modern browser with `getUserMedia`, Web Audio, and AudioWorklet support
- HTTPS in production (browsers only expose microphone APIs in secure contexts)

## Install and run locally

```bash
npm install
cp .env.example .env.local
npm run dev
```

Open the URL printed by Vite. Microphone access is requested only after pressing **Start speaking**.

## Mock backend mode

Set this in `.env.local`:

```dotenv
VITE_USE_MOCK_BACKEND=true
```

The mock uses real microphone amplitude and real PCM frame delivery, but generates scripted English/Yorùbá transcript events locally. It includes connection delay, progressive replaceable partials, final segments, latency metrics, and one simulated network interruption to exercise the reconnecting state.

Restart the Vite development server after changing environment variables.

## Connect to Modal

Disable mock mode and configure the public HTTPS backend origin:

```dotenv
VITE_USE_MOCK_BACKEND=false
VITE_MODAL_API_URL=https://example-modal-endpoint.modal.run
```

The client creates a UUID, requests a short-lived session token from `/v1/sessions`, and opens the returned `/v1/stream` URL. Tokens remain in memory and are never included in the static bundle or browser storage. The legacy `VITE_MODAL_WS_URL` variable is still accepted and normalized to the backend origin. The Modal backend must allow requests and WebSocket connections from the frontend's exact Vercel origin. See [the backend protocol](docs/backend-protocol.md) for exact messages and reconnect behavior.

## Quality checks and production build

```bash
npm run test
npm run lint
npm run build
```

The production output is written to `dist/` and contains no server-side application code.

## Deploy to Vercel

1. Push this project to a Git provider and import it into Vercel.
2. Vercel will detect Vite. The included `vercel.json` sets `npm run build` and the `dist` output directory.
3. In **Project Settings → Environment Variables**, set `VITE_USE_MOCK_BACKEND=false` and set `VITE_MODAL_API_URL` to the Modal `https://` origin.
4. Apply the variables to Production and Preview as appropriate, then deploy.
5. Add the resulting Vercel origins to the backend's WebSocket origin allowlist.

Vite variables are injected at build time. Redeploy after changing them.

## Architecture

- `public/audio-processor.js` performs continuous sample-rate conversion and emits 20 ms PCM frames.
- `src/hooks/useAudioCapture.ts` owns and releases the MediaStream, AudioContext, worklet, and graph nodes.
- `src/lib/socket.ts` is the real native WebSocket adapter.
- `src/lib/mockTransport.ts` is a separate local development adapter.
- `src/hooks/useStreamingSession.ts` coordinates permissions, transport lifecycle, controls, timeout, and reconnect state.
- `src/lib/transcriptReducer.ts` deterministically replaces revised partials, commits finals, matches translations, and deduplicates reconnect replays.

No audio is buffered without limit. Frames generated while the socket is unavailable are dropped. Stopping a session closes the transport and AudioContext and stops every microphone track.

## Browser and error-state testing

The component tests cover idle, microphone-request, connecting, listening, paused, reconnecting, microphone-denied, missing-microphone, unsupported-browser, worklet-error, backend-error, and completed render states. Reducer tests cover stale partials, replacement, chronological translation matching, and reconnect deduplication.

For manual permission-denied testing, block microphone access for the local origin and press **Start speaking**. For the full happy path and reconnect state, use mock mode, permit the microphone, and speak for several seconds. To validate a real backend error, disable mock mode and temporarily configure an unavailable WebSocket URL.

## Privacy wording

The interface states only that it does not store audio itself. Storage and retention guarantees for the Modal inference service must be documented and enforced by the backend owner.
