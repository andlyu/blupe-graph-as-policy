"""Scoped transport and response metadata for Vertex GenerateContent."""

import json
import os
import re
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import VERTEX_LOCATION


def google_cli_token():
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


def bearer_headers(token, _url):
    return {"Authorization": "Bearer " + token}


def application_default_headers(url):
    import google.auth
    from google.auth.transport.requests import Request as GoogleAuthRequest

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    headers = {}
    credentials.before_request(GoogleAuthRequest(), "POST", url, headers)
    return headers


def error_fields(error):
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


def send(project_id, authorization, model, payload, *, region=VERTEX_LOCATION, timeout=20):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]{0,127}", model):
        raise ValueError("Set a Vertex Google publisher model ID")
    if not re.fullmatch(r"global|[a-z]+(?:-[a-z0-9]+)+", region):
        raise ValueError("Set the region to a Vertex AI location")
    endpoint = "aiplatform.googleapis.com" if region == "global" else f"{region}-aiplatform.googleapis.com"
    url = (f"https://{endpoint}/v1/projects/{project_id}/locations/{region}"
           f"/publishers/google/models/{model}:generateContent")
    headers = {**authorization(url), "Content-Type": "application/json; charset=utf-8",
               "x-goog-user-project": project_id}
    request = Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urlopen(request, timeout=timeout) as response:
        return response.status, json.load(response)


def model_version(response):
    version = response.get("modelVersion")
    if isinstance(version, str) and re.fullmatch(r"[A-Za-z0-9._/-]{1,180}", version):
        return version
    return None


def response_text(response):
    candidates = response.get("candidates") or []
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    return "".join(part.get("text", "") for part in parts if not part.get("thought"))
