"""A short-lived MCP client restricted to Cua's read-only apps tool."""
import json
from pathlib import Path
import subprocess


def call(proc, method, request_id=None, **params):
    request = dict(jsonrpc="2.0", method=method, params=params)
    if request_id is not None:
        request["id"] = request_id
    print(json.dumps(request), file=proc.stdin, flush=True)
    if request_id is None:
        return
    for line in proc.stdout:
        reply = json.loads(line)
        if reply.get("id") == request_id:
            if "error" in reply or reply["result"].get("isError"):
                raise RuntimeError("Cua did not return an app list")
            return reply["result"]
    raise RuntimeError("Cua disconnected")


def names(result):
    text = result["content"][0]["text"]
    rows, _ = json.JSONDecoder().raw_decode(text[text.index("["):])
    services = set("ksecretd kwin kded6 plasmashell activitymanager gmenudbusmenuproxy kaccess polkit-kde-authentication-agent-1 org_kde_powerdevil xembedsniproxy discover.notifier xdg-desktop-portal-kde kwalletd baloorunner xdg-desktop-portal-gtk".split())
    return list(dict.fromkeys(row["app"] for row in rows
                              if row.get("app") and row["app"].casefold() not in services))


def visible():
    with subprocess.Popen(["timeout", "12", Path(__file__).with_name("cua")],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        try:
            call(proc, "initialize", 1, protocolVersion="2025-06-18", capabilities={},
                 clientInfo={"name": "opensky", "version": "0.1"})
            call(proc, "notifications/initialized")
            return names(call(proc, "tools/call", 2, name="apps", arguments={}))
        finally:
            proc.terminate()


if __name__ == "__main__":
    print(json.dumps(visible()))
