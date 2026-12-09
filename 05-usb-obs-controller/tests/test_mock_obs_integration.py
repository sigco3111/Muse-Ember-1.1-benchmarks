"""모의 obs-websocket 서버로 브리지 전체 흐름을 검증한다 (OBS 불필요).

실행: python3 -m unittest tests.test_mock_obs_integration -v
주의: websockets 패키지가 필요하다 (pip install -r host/requirements.txt).
"""
import asyncio
import json
import queue
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "host"))
import obs_bridge as b  # noqa: E402

PASSWORD = "test-password"
SALT = "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI="
CHALLENGE = "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY="


class FakeLink(b.SerialLink):
    def __init__(self):
        super().__init__(mock=False)
        self.inq = queue.Queue()
        self.sent = []

    def open(self):
        return True

    def readline(self):
        return self.inq.get()

    def send(self, obj):
        self.sent.append(obj)


class MockObs:
    def __init__(self):
        self.recording = False
        self.scene = "Main"
        self.scenes = ["Main", "Close-up", "Slides"]
        self.auth_ok = False
        self.server = None
        self.port = 0

    async def start(self):
        from websockets.asyncio.server import serve

        self.server = await serve(self._handler, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()

    async def _handler(self, ws):
        await ws.send(json.dumps({
            "op": 0,
            "d": {"obsStudioVersion": "mock", "obsWebSocketVersion": "5.x",
                  "rpcVersion": 1,
                  "authentication": {"challenge": CHALLENGE, "salt": SALT}},
        }))
        async for raw in ws:
            msg = json.loads(raw)
            op = msg.get("op")
            d = msg.get("d", {})
            if op == 1:  # Identify
                expected = b.make_auth(PASSWORD, SALT, CHALLENGE)
                self.auth_ok = d.get("authentication") == expected
                await ws.send(json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}}))
            elif op == 6:  # Request
                rtype = d.get("requestType")
                rid = d.get("requestId")
                resp = {}
                if rtype == "ToggleRecord":
                    self.recording = not self.recording
                    resp = {"outputActive": self.recording}
                elif rtype == "GetRecordStatus":
                    resp = {"outputActive": self.recording,
                            "outputDuration": 42.0 if self.recording else 0}
                elif rtype == "GetSceneList":
                    resp = {"currentProgramSceneName": self.scene,
                            "scenes": [{"sceneName": s} for s in self.scenes]}
                elif rtype == "SetCurrentProgramScene":
                    self.scene = d["requestData"]["sceneName"]
                    resp = {}
                    await ws.send(json.dumps({"op": 7, "d": {
                        "requestId": rid,
                        "requestStatus": {"result": True, "code": 100}, "responseData": resp}}))
                    await ws.send(json.dumps({"op": 5, "d": {
                        "eventType": "CurrentProgramSceneChanged", "eventIntent": 4,
                        "eventData": {"sceneName": self.scene}}}))
                    continue
                elif rtype == "SaveReplayBuffer":
                    resp = {}
                await ws.send(json.dumps({"op": 7, "d": {
                    "requestId": rid,
                    "requestStatus": {"result": True, "code": 100}, "responseData": resp}}))


async def wait_state(link: FakeLink, pred, timeout=10.0):
    t0 = asyncio.get_running_loop().time()
    while asyncio.get_running_loop().time() - t0 < timeout:
        for s in list(link.sent):
            if pred(s):
                return s
        await asyncio.sleep(0.1)
    raise AssertionError(f"조건 상태 미도달. sent={link.sent[-5:]}")


class TestMockObsIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_full_flow(self):
        mock = MockObs()
        await mock.start()
        link = FakeLink()
        obs = b.ObsClient("127.0.0.1", mock.port, PASSWORD)
        bridge = b.Bridge(link, obs)
        task = asyncio.create_task(bridge.run())
        try:
            # 1) 연결 + 상태 동기화 (obs=true)
            st = await wait_state(link, lambda s: s.get("obs") is True)
            self.assertTrue(mock.auth_ok, "OBS 인증 문자열이 프로토콜과 일치해야 한다")

            # 2) REC 버튼 -> ToggleRecord -> recording=true 상태가 기기로 감
            link.inq.put('{"type":"button","id":"rec","seq":1,"boot_id":7}\n')
            st = await wait_state(link, lambda s: s.get("recording") is True)
            self.assertTrue(st["obs"])

            # 3) 같은 (boot_id, seq) 중복은 무시 (다시 토글되지 않음)
            link.inq.put('{"type":"button","id":"rec","seq":1,"boot_id":7}\n')
            await asyncio.sleep(1.5)
            self.assertTrue(mock.recording, "중복 명령이 토글하면 안 된다")

            # 4) SCENE+ -> 장면 전환 + 상태 반영
            link.inq.put('{"type":"button","id":"scene_next","seq":2,"boot_id":7}\n')
            await wait_state(link, lambda s: s.get("scene") == "Close-up")

            # 5) REC 다시 -> recording=false
            link.inq.put('{"type":"button","id":"rec","seq":3,"boot_id":7}\n')
            await wait_state(link, lambda s: s.get("obs") is True and s.get("recording") is False and s.get("elapsed_s") == 0)
        finally:
            task.cancel()
            await mock.stop()
            try:
                await task
            except asyncio.CancelledError:
                pass


if __name__ == "__main__":
    unittest.main()
