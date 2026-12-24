import os
import sys
import unittest
from unittest.mock import Mock, patch


APP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from services.sap_api_service import SapApiService  # noqa: E402


class SapApiServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.service = SapApiService(base_url="https://wbdrpl.rptechindia.co:3223", timeout=5, verify_tls=False)

    def test_build_request_url_preserves_default_parameter_order(self):
        url, params = self.service.build_request_url("ageing_branch")
        self.assertEqual(url, "https://wbdrpl.rptechindia.co:3223/reporting/ageing")
        self.assertEqual(list(params.keys())[0], "sap-client")
        self.assertEqual(params["brand"], "[{brand:ASN,HP}]")

    @patch("services.sap_api_service.requests.get")
    def test_execute_report_normalizes_nested_json_payload(self, mock_get):
        response = Mock()
        response.status_code = 200
        response.headers = {"Content-Type": "application/json"}
        response.url = "https://wbdrpl.rptechindia.co:3223/reporting/ageing?brand=test"
        response.json.return_value = {
            "data": [
                {"branch": "Mumbai", "metrics": {"ageing_days": 10}},
                {"branch": "Delhi", "metrics": {"ageing_days": 5}},
            ]
        }
        response.raise_for_status.return_value = None
        mock_get.return_value = response

        payload = self.service.execute_report("ageing_branch", {"brand": "[{brand:HP}]"})

        self.assertEqual(payload["row_count"], 2)
        self.assertEqual(payload["rows"][0]["branch"], "Mumbai")
        self.assertIn("ageing_days", payload["rows"][0]["metrics"])


if __name__ == "__main__":
    unittest.main()
