"""Send two bounded, synthetic requests to the selected Vertex Gemini models."""

import argparse
import base64
from io import BytesIO
from functools import partial
import json
import re
from time import perf_counter

from PIL import Image

from . import GRAPH_GENERATION_MODEL, REFERENCE_VISION_MODEL, VERTEX_LOCATION
from .vertex import (application_default_headers, bearer_headers, error_fields, google_cli_token,
                     model_version, response_text, send)


def check_models(send):
    canvas = BytesIO()
    Image.new("RGB", (64, 64), "blue").save(canvas, format="PNG")
    probes = (
        ("graph_generation", GRAPH_GENERATION_MODEL, "ready",
         [{"text": "Reply with the single word READY."}]),
        ("reference_vision", REFERENCE_VISION_MODEL, "blue",
         [{"text": "Name the single color in this image. Reply with one English color word."},
          {"inlineData": {"mimeType": "image/png",
                          "data": base64.b64encode(canvas.getvalue()).decode("ascii")}}]),
    )

    for role, model, expected, parts in probes:
        started = perf_counter()
        row = {"role": role, "requested_model": model, "location": VERTEX_LOCATION}
        try:
            status, response = send(model, {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0., "maxOutputTokens": 256,
                                     "thinkingConfig": {"thinkingLevel": "LOW"}},
            })
            answer = response_text(response).strip().strip(".!\"'`").casefold()
            row.update({"http_status": status, "expected_result": answer == expected,
                        "resolved_model": model_version(response)})
        except Exception as exc:
            row.update(error_fields(exc))
        row["elapsed_s"] = round(perf_counter() - started, 3)
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", required=True, help="Authorized Vertex AI project ID")
    parser.add_argument("--gcloud", action="store_true",
                        help="Use the configured Google CLI identity for this diagnostic")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", args.project_id):
        parser.error("Set --project-id to a valid Google Cloud project ID")

    try:
        authorization = (partial(bearer_headers, google_cli_token()) if args.gcloud
                         else application_default_headers)
        receipts = list(check_models(partial(send, args.project_id, authorization)))
    except Exception as exc:
        print(json.dumps({"stage": "credential_initialization", **error_fields(exc)}, sort_keys=True))
        raise SystemExit(1) from None

    for receipt in receipts:
        print(json.dumps(receipt, sort_keys=True))
    if not all(row.get("expected_result") and row.get("resolved_model") for row in receipts):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
