"""Check both selected Vertex roles using only an in-process model stub."""

import base64
from io import BytesIO
import json
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from blupe_gap import GRAPH_GENERATION_MODEL, REFERENCE_VISION_MODEL
from blupe_gap.vertex import send
from blupe_gap.vertex_preflight import check_models


def response(text, model_version):
    return 200, {"modelVersion": model_version,
                 "candidates": [{"content": {"parts": [{"text": text}]}}]}


class VertexPreflight(unittest.TestCase):
    def test_text_and_image_probes_retain_model_versions_without_response_text(self):
        generate = Mock(side_effect=[
            response("READY.", GRAPH_GENERATION_MODEL),
            response("Blue", REFERENCE_VISION_MODEL),
        ])
        rows = list(check_models(generate))

        self.assertEqual([row["role"] for row in rows], ["graph_generation", "reference_vision"])
        self.assertEqual([row["resolved_model"] for row in rows],
                         [GRAPH_GENERATION_MODEL, REFERENCE_VISION_MODEL])
        self.assertTrue(all(row["expected_result"] and "text" not in row for row in rows))
        self.assertEqual(generate.call_count, 2)
        image = generate.call_args.args[1]["contents"][0]["parts"][1]["inlineData"]
        self.assertEqual(image["mimeType"], "image/png")
        with Image.open(BytesIO(base64.b64decode(image["data"], validate=True))) as png:
            self.assertEqual(png.size, (64, 64))
            self.assertEqual(png.getpixel((32, 32)), (0, 0, 255))
        self.assertTrue(all(call.args[1]["generationConfig"]["maxOutputTokens"] == 256
                            for call in generate.call_args_list))

    def test_api_error_excludes_raw_details_and_missing_version_remains_visible(self):
        class Denied(Exception):
            code = 403
            status = "PERMISSION_DENIED"

        generate = Mock(side_effect=[
            Denied("fixture raw error may contain private project metadata"),
            response("Blue", None),
        ])
        rows = list(check_models(generate))

        self.assertEqual(rows[0]["http_status"], 403)
        self.assertEqual(rows[0]["provider_status"], "PERMISSION_DENIED")
        self.assertNotIn("private project", repr(rows))
        self.assertTrue(rows[1]["expected_result"])
        self.assertIsNone(rows[1]["resolved_model"])
        self.assertEqual(generate.call_count, 2)

    def test_requests_are_scoped_to_the_exact_project_and_global_vertex_endpoint(self):
        response_mock = Mock(status=200)
        response_mock.read.return_value = b'{"modelVersion":"fixture-model"}'
        transport = Mock()
        transport.return_value.__enter__ = Mock(return_value=response_mock)
        transport.return_value.__exit__ = Mock(return_value=False)
        with patch("blupe_gap.vertex.urlopen", transport):
            status, payload = send("fixture-vertex", lambda _url: {"Authorization": "Bearer fixture"},
                                    GRAPH_GENERATION_MODEL, {"contents": []})
        self.assertEqual(status, 200)
        self.assertEqual(payload["modelVersion"], "fixture-model")
        request = transport.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url,
                         f"https://aiplatform.googleapis.com/v1/projects/fixture-vertex/locations/global/"
                         f"publishers/google/models/{GRAPH_GENERATION_MODEL}:generateContent")
        self.assertEqual(request.get_header("X-goog-user-project"), "fixture-vertex")
        self.assertEqual(json.loads(request.data), {"contents": []})
