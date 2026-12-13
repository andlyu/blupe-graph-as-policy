"""Send two bounded, synthetic requests to the selected Vertex Gemini models."""

import argparse
import base64
from io import BytesIO
import json
import os
import re
import subprocess
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image

from . import GRAPH_GENERATION_MODEL, REFERENCE_VISION_MODEL, VERTEX_LOCATION


def _google_cli_token():
    try:
        login = subprocess.run(
            ["gcloud", "--quiet", "auth", "print-access-token"], capture_output=True,
            text=True, timeout=15, check=False,
            env={**os.environ, "CLOUDSDK_CORE_DISABLE_FILE_LOGGING": "true",
                 "CLOUDSDK_CORE_DISABLE_PROMPTS": "true"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("The configured Google CLI identity could not supply a token") from exc
    token = login.stdout.strip()
    if login.returncode or not token:
        raise ValueError("The configured Google CLI identity could not supply a token")
    return token


def _application_default_headers(url):
    import google.auth
    from google.auth.transport.requests import Request as GoogleAuthRequest

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    headers = {}
    credentials.before_request(GoogleAuthRequest(), "POST", url, headers)
    return headers


def _error_fields(error):
    fields = {"error_type": type(error).__name__}
    code = getattr(error, "code", None)
    if type(code) is int and 100 <= code <= 599:
        fields["http_status"] = code
    status = getattr(error, "status", None)
    if isinstance(error, HTTPError):
        try:
            status = json.load(error).get("error", {}).get("status")
        except (OSError, TypeError, ValueError, AttributeError):
            pass
    if isinstance(status, str) and re.fullmatch(r"[A-Z_]{1,48}", status):
        fields["provider_status"] = status
    return fields


def _send(project_id, authorization, model, payload):
    url = (f"https://aiplatform.googleapis.com/v1/projects/{project_id}/locations/{VERTEX_LOCATION}"
           f"/publishers/google/models/{model}:generateContent")
    headers = {**authorization(url), "Content-Type": "application/json; charset=utf-8",
               "x-goog-user-project": project_id}
    request = Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urlopen(request, timeout=20) as response:
        return response.status, json.load(response)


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
            model_version = response.get("modelVersion")
            if not isinstance(model_version, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,180}", model_version):
                model_version = None
            candidates = response.get("candidates") or []
            reply_parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            visible = "".join(part.get("text", "") for part in reply_parts if not part.get("thought"))
            answer = visible.strip().strip(".!\"'`").casefold()
            row.update({"http_status": status, "expected_result": answer == expected,
                        "resolved_model": model_version})
        except Exception as exc:
            row.update(_error_fields(exc))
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
        if args.gcloud:
            token = _google_cli_token()
            def authorization(_url):
                return {"Authorization": "Bearer " + token}
        else:
            authorization = _application_default_headers
        receipts = list(check_models(lambda model, payload: _send(args.project_id, authorization, model, payload)))
    except Exception as exc:
        print(json.dumps({"stage": "credential_initialization", **_error_fields(exc)}, sort_keys=True))
        raise SystemExit(1) from None

    for receipt in receipts:
        print(json.dumps(receipt, sort_keys=True))
    if not all(row.get("expected_result") and row.get("resolved_model") for row in receipts):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
