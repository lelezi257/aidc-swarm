"""Exercise the operator's native settings and employee flow with a local model probe."""
import json
from pathlib import Path
import subprocess
import threading
from http.server import ThreadingHTTPServer

from check_experience_contrast import local_site
from observability_model_fixture import Handler


class CheckModel(Handler):
    def choose(self, body):
        assert any(tool["function"]["name"] == "site_connection_check" for tool in body["tools"])
        return "site_connection_check", {}


def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), CheckModel) as model:
        thread = threading.Thread(target=model.serve_forever, daemon=True)
        thread.start()
        endpoint = f"http://127.0.0.1:{model.server_port}/v1"
        try:
            with local_site("bootstrap", endpoint) as site:
                subprocess.run(["node", str(Path(__file__).with_name("check_settings_web.cjs"))], check=True,
                        input=json.dumps({"site":site.url.removesuffix("api/"),"endpoint":endpoint,
                                          "token":site.token}), text=True)
                catalog = site.api("GET", "models")["profiles"]
                assert len(catalog) == 1 and catalog[0]["probe"] == "tool_call_ok" and catalog[0]["is_default"]
                assert "credential" not in catalog[0] and "api_key" not in catalog[0]
                assert site.api("GET", "site/channel-setup")["wecom"]["revision"] == 1
                assert site.api("GET", "team")[0]["model"] == "native-test-model#1"
        finally:
            model.shutdown()


if __name__ == "__main__":
    main()
