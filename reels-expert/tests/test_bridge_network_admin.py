"""Network settings use the private bridge proxy and require the dashboard origin."""
from __future__ import annotations
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"core"))
import bridge_admin as BA
from dashboard.app import Handler


class NetworkAdminTests(unittest.TestCase):
    def handler(self, body=None, origin="http://dashboard.test"):
        handler=Handler.__new__(Handler)
        raw=json.dumps(body or {}).encode()
        handler.path="/api/bridge/network"
        handler.headers={"Host":"dashboard.test","Origin":origin,"Content-Length":str(len(raw))}
        handler.rfile=io.BytesIO(raw)
        handler._authed=lambda:True
        handler._json=lambda value,status=200:(status,value)
        return handler

    def test_cross_origin_and_missing_origin_do_not_reach_private_settings(self):
        for origin in ["", "https://foreign.test"]:
            with self.subTest(origin=origin),patch.object(BA,"network_settings") as request:
                status,_=self.handler({"settings":{"enabled":False}},origin).do_POST()
                self.assertEqual(status,403);request.assert_not_called()

    def test_save_and_test_are_forwarded_separately(self):
        settings={"revision":4,"enabled":True,"fail_closed":True}
        with patch.object(BA,"network_settings",return_value=(200,{"enabled":True})) as request:
            self.assertEqual(self.handler({"settings":settings}).do_POST()[0],200)
            request.assert_called_once_with(settings,test=False)
        with patch.object(BA,"network_settings",return_value=(200,{"ok":True})) as request:
            self.assertEqual(self.handler({"action":"test"}).do_POST()[0],200)
            request.assert_called_once_with(None,test=True)

    def test_conflicts_and_outages_keep_the_service_status(self):
        with patch.object(BA,"network_settings",side_effect=BA.BridgeError("Settings changed",409)):
            status,payload=self.handler({"settings":{"revision":1}}).do_POST()
            self.assertEqual(status,409);self.assertEqual(payload["error"],"Settings changed")

    def test_connection_read_uses_the_admin_proxy(self):
        with patch.object(BA,"network_settings",return_value=(200,{"has_api_key":True})) as request:
            status,payload=self.handler()._bridge_get("/api/bridge/network",{})
            self.assertEqual((status,payload),(200,{"has_api_key":True}));request.assert_called_once_with()

    def test_proxy_methods_use_private_config_namespace_and_never_return_keys(self):
        with patch.object(BA,"_call",return_value=(200,"application/json",b'{"has_api_key":true}')) as request:
            self.assertEqual(BA.network_settings()[1],{"has_api_key":True})
            request.assert_called_once_with("GET","/api/config/network")
        with patch.object(BA,"_call",return_value=(200,"application/json",b'{"ok":true}')) as request:
            BA.network_settings(test=True);request.assert_called_once_with("POST","/api/config/network",timeout=10)
        with patch.object(BA,"_call",return_value=(200,"application/json",b'{"has_api_key":true}')) as request:
            result=BA.network_settings({"revision":1,"api_key":"synthetic_private_key"})
            self.assertEqual(request.call_args.args,("PUT","/api/config/network"))
            self.assertNotIn("synthetic_private_key",json.dumps(result))

if __name__=="__main__":unittest.main()
