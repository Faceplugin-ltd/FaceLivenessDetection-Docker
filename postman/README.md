Import `FaceLiveness-API.postman_collection.json`.

baseUrl: `http://127.0.0.1:8093`

Flow: Health → Machine code → License status → Activate (FP1.) → Liveness.

`POST /api/liveness` body: `{ "image": "<base64>" }`  
`POST /api/check_liveness` is the same route under another name.

`POST /api/deepfake` (alias `/api/check_deepfake`) scores the whole frame. A face is not required. Success `data`: `{ "fake_score": <float>, "fake": <bool>, "threshold": 0.5 }`. `fake` is true when `fake_score` is strictly above `0.5`.

`POST /api/liveness_deepfake` (alias `/api/check_liveness_deepfake`) runs liveness, then deepfake. Success `data` has `liveness`, `deepfake`, and outer `pass` (true only when liveness passes and `fake` is false). No face returns code `2` / `NO_FACE` and does not score deepfake.

Success `data` for liveness: `{ "score": <float>, "result": "Real" | "Spoof", "pass": <bool> }`

Score ≥ 0.5 is Real (`pass: true`). Below 0.5 is Spoof (`pass: false`).

Common failures (`data` is `null`):

| `message` | Meaning |
| --------- | ------- |
| `NO_FACE` | No usable face in the image |
| `Image not suitable` | Missing or undecodable image |
