#!/usr/bin/env python3
"""SHOOT 01 호스트 브리지.

기기(Pico, USB CDC JSON lines) ↔ OBS Studio(obs-websocket 5.x) 중계.

원칙:
- 비밀번호는 환경변수 OBS_WS_PASSWORD 로만 받는다. 파일에 쓰지 않는다.
- REC LED가 켜지는 근거는 버튼이 아니라 OBS의 실제 녹화 상태다.
  (RecordStateChanged 이벤트 + GetRecordStatus 폴링으로 동기화)
- 중복 명령은 (boot_id, seq)로 제거한다.
- OBS/시리얼 재연결을 자동 처리하고, 끊기면 기기에 obs=false 상태를 보낸다.

사용:
  pip install -r requirements.txt
  OBS_WS_PASSWORD=... python3 obs_bridge.py [--serial /dev/cu.usbmodemXXX] [--obs-host 127.0.0.1] [--obs-port 4455]
  하드웨어 없이 시험: python3 obs_bridge.py --mock-serial   (stdin 줄 입력 / stdout 상태 출력)
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import sys
import threading
import time
from collections import deque


def log(*args):
    print("[bridge]", *args, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# 순수 함수 (하드웨어 없이 테스트 가능)
# ---------------------------------------------------------------------------

def make_auth(password: str, salt: str, challenge: str) -> str:
    """obs-websocket 5.x 인증 문자열.

    프로토콜 문서: secret = base64(sha256(password + salt))
                   auth   = base64(sha256(secret + challenge))
    """
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


def parse_device_line(line: str):
    """기기 JSON 라인 → dict 또는 None."""
    line = line.strip()
    if not line:
        return None
    try:
        msg = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(msg, dict) or "type" not in msg:
        return None
    return msg


class Dedupe:
    """(boot_id, seq) 중복 제거. 오래된 항목은 버린다."""

    def __init__(self, maxlen: int = 4096):
        self._seen: deque = deque(maxlen=maxlen)
        self._set = set()

    def seen_before(self, boot_id, seq) -> bool:
        if boot_id is None or seq is None:
            return False
        key = (boot_id, seq)
        if key in self._set:
            return True
        self._seen.append(key)
        self._set.add(key)
        while len(self._seen) >= self._seen.maxlen:
            old = self._seen.popleft()
            self._set.discard(old)
        return False


def build_state(obs: bool, recording: bool, elapsed_s: float, scene: str, err):
    return {
        "type": "state",
        "obs": bool(obs),
        "recording": bool(recording),
        "elapsed_s": int(max(0, elapsed_s)) if recording else 0,
        "scene": scene or "",
        "err": err,
    }


def next_scene(scenes, current, step: int):
    """장면 목록에서 다음/이전 장면 이름."""
    if not scenes:
        return None
    names = [s.get("sceneName") if isinstance(s, dict) else str(s) for s in scenes]
    if current not in names:
        return names[0]
    return names[(names.index(current) + step) % len(names)]


# ---------------------------------------------------------------------------
# OBS 클라이언트 (obs-websocket 5.x, JSON)
# ---------------------------------------------------------------------------

class ObsClient:
    def __init__(self, host: str, port: int, password: str):
        self.host = host
        self.port = port
        self.password = password
        self.ws = None
        self._req_id = 0
        self._pending = {}
        self.connected = False
        self.recording = False
        self.record_start_wall = None
        self.scene = ""
        self.scenes = []
        self.on_state_change = None  # async 콜백

    async def _notify(self):
        if self.on_state_change:
            await self.on_state_change()

    async def connect(self):
        import websockets  # 지연 임포트: 단위 테스트는 websockets 없이도 가능

        connect = getattr(websockets, "connect", None)
        try:
            from websockets.asyncio.client import connect as ws_connect  # 신 API
            connect = ws_connect
        except Exception:
            pass
        uri = f"ws://{self.host}:{self.port}"
        self.ws = await connect(uri, subprotocols=["obswebsocket.json"])
        hello = json.loads(await self.ws.recv())
        d = hello.get("d", {})
        rpc = d.get("rpcVersion", 1)
        identify = {"op": 1, "d": {"rpcVersion": rpc, "eventSubscriptions": 33}}
        auth = d.get("authentication")
        if auth:
            identify["d"]["authentication"] = make_auth(
                self.password, auth.get("salt", ""), auth.get("challenge", "")
            )
        await self.ws.send(json.dumps(identify))
        identified = json.loads(await self.ws.recv())
        if identified.get("op") != 2:
            raise RuntimeError(f"OBS Identify 실패: {identified}")
        self.connected = True
        log("OBS 연결됨", self.host, self.port)
        # 요청 전에 수신 루프를 먼저 띄운다 (응답을 읽어야 요청이 완료된다)
        asyncio.create_task(self._recv_loop())
        await self._refresh_scenes()
        await self._poll_record_status()
        asyncio.create_task(self._poll_loop())

    async def _refresh_scenes(self):
        try:
            resp = await self.request("GetSceneList")
            data = resp.get("responseData", {}) if resp else {}
            self.scenes = data.get("scenes", [])
            self.scene = data.get("currentProgramSceneName", self.scene)
        except Exception as e:  # noqa: BLE001
            log("장면 목록 조회 실패:", e)

    async def _poll_record_status(self):
        """GetRecordStatus가 있으면 실제 경과 시간을, 없으면 로컬 타이머를 쓴다."""
        try:
            resp = await self.request("GetRecordStatus")
            data = resp.get("responseData", {}) if resp else {}
            if "outputActive" in data:
                was = self.recording
                self.recording = bool(data["outputActive"])
                dur = data.get("outputDuration")
                if self.recording and dur is not None:
                    self.record_start_wall = time.monotonic() - float(dur)
                if self.recording != was:
                    await self._notify()
                return
        except Exception:
            pass
        # 폴백: 로컬 시작 시각 기준
        if self.recording and self.record_start_wall is None:
            self.record_start_wall = time.monotonic()

    def elapsed_s(self) -> float:
        if not self.recording:
            return 0.0
        if self.record_start_wall is None:
            return 0.0
        return max(0.0, time.monotonic() - self.record_start_wall)

    async def _poll_loop(self):
        while self.connected:
            await asyncio.sleep(1.0)
            try:
                await self._poll_record_status()
                await self._notify()
            except Exception:
                break

    async def _recv_loop(self):
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                op = msg.get("op")
                d = msg.get("d", {})
                if op == 7:  # RequestResponse
                    rid = d.get("requestId")
                    fut = self._pending.pop(rid, None)
                    if fut and not fut.done():
                        fut.set_result(d)
                elif op == 5:  # Event
                    await self._handle_event(d)
        except Exception as e:  # noqa: BLE001
            log("OBS 수신 종료:", e)
        finally:
            self.connected = False
            await self._notify()

    async def _handle_event(self, d):
        etype = d.get("eventType", "")
        data = d.get("eventData", {}) or {}
        if etype == "RecordStateChanged":
            state = data.get("outputState", "")
            now_rec = state in ("OBS_OUTPUT_STARTED", "OBS_OUTPUT_RECONNECTED")
            if now_rec and not self.recording:
                self.record_start_wall = time.monotonic()
            if not now_rec and state in ("OBS_OUTPUT_STOPPED", "OBS_OUTPUT_STOPPING"):
                self.recording = False
                self.record_start_wall = None
            else:
                self.recording = now_rec
            await self._notify()
        elif etype == "CurrentProgramSceneChanged":
            self.scene = data.get("sceneName", self.scene)
            await self._notify()
        elif etype == "SceneListChanged":
            await self._refresh_scenes()
            await self._notify()

    async def request(self, request_type: str, request_data=None, timeout: float = 10.0):
        if not self.ws:
            raise RuntimeError("OBS 미연결")
        self._req_id += 1
        rid = f"shoot01-{self._req_id}"
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        payload = {"op": 6, "d": {"requestType": request_type, "requestId": rid}}
        if request_data:
            payload["d"]["requestData"] = request_data
        await self.ws.send(json.dumps(payload))
        result = await asyncio.wait_for(fut, timeout)
        if not result.get("requestStatus", {}).get("result", False):
            raise RuntimeError(f"OBS 요청 실패 {request_type}: {result.get('requestStatus')}")
        return result

    async def handle_button(self, button_id: str):
        if button_id == "rec":
            resp = await self.request("ToggleRecord")
            data = resp.get("responseData", {}) if resp else {}
            # ToggleRecord 응답의 outputActive가 실제 상태다.
            if isinstance(data, dict) and "outputActive" in data:
                self.recording = bool(data["outputActive"])
                if self.recording:
                    self.record_start_wall = time.monotonic()
                else:
                    self.record_start_wall = None
            await self._poll_record_status()
        elif button_id in ("scene_next", "scene_prev"):
            await self._refresh_scenes()
            step = 1 if button_id == "scene_next" else -1
            target = next_scene(self.scenes, self.scene, step)
            if target:
                await self.request("SetCurrentProgramScene", {"sceneName": target})
                self.scene = target
        elif button_id == "snap":
            await self.request("SaveReplayBuffer")
        await self._notify()

    async def close(self):
        self.connected = False
        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 시리얼 링크
# ---------------------------------------------------------------------------

class SerialLink:
    def __init__(self, port=None, mock=False):
        self.port = port
        self.mock = mock
        self.ser = None
        self.lock = threading.Lock()

    def open(self) -> bool:
        if self.mock:
            return True
        try:
            import serial  # pyserial
        except ImportError:
            log("pyserial 없음: pip install pyserial")
            return False
        candidates = []
        if self.port:
            candidates = [self.port]
        else:
            import glob
            candidates = sorted(glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/ttyACM*") + glob.glob("/dev/cu.usbserial*"))
        for path in candidates:
            try:
                self.ser = serial.Serial(path, 115200, timeout=0.2)
                self.port = path
                log("시리얼 열림:", path)
                return True
            except Exception as e:  # noqa: BLE001
                log("시리얼 실패", path, e)
        return False

    def readline(self):
        if self.mock:
            line = sys.stdin.readline()
            return line if line else None
        if not self.ser:
            time.sleep(0.5)
            return None
        try:
            raw = self.ser.readline()
            return raw.decode("utf-8", "ignore") if raw else None
        except Exception:
            time.sleep(0.5)
            return None

    def send(self, obj: dict):
        line = json.dumps(obj, ensure_ascii=False)
        with self.lock:
            if self.mock:
                print(line, flush=True)
            elif self.ser:
                try:
                    self.ser.write((line + "\n").encode())
                except Exception as e:  # noqa: BLE001
                    log("시리얼 전송 실패:", e)


# ---------------------------------------------------------------------------
# 메인 브리지 루프
# ---------------------------------------------------------------------------

class Bridge:
    def __init__(self, serial_link: SerialLink, obs: ObsClient):
        self.link = serial_link
        self.obs = obs
        self.dedupe = Dedupe()
        self.queue: asyncio.Queue = asyncio.Queue()
        self.loop = None
        self.last_state_sent = None
        self.last_err = None
        obs.on_state_change = self._on_obs_change

    async def _on_obs_change(self):
        await self._push_state()

    def _current_state(self):
        if self.obs.connected:
            return build_state(True, self.obs.recording, self.obs.elapsed_s(), self.obs.scene, self.last_err)
        return build_state(False, False, 0, self.obs.scene, self.last_err or "OBS 연결 없음")

    async def _push_state(self):
        st = self._current_state()
        # recording/elapsed/연결 상태가 바뀔 때만 즉시 전송 (1초 폴링과 병행)
        key = (st["obs"], st["recording"], st["scene"], st["err"])
        self.link.send(st)
        self.last_state_sent = key

    def _reader_thread(self):
        while True:
            line = self.link.readline()
            if line is None:
                if self.link.mock:
                    break
                continue
            msg = parse_device_line(line)
            if not msg:
                continue
            if self.loop:
                asyncio.run_coroutine_threadsafe(self.queue.put(msg), self.loop)

    async def run(self):
        self.loop = asyncio.get_running_loop()
        reader = threading.Thread(target=self._reader_thread, daemon=True)
        reader.start()

        async def obs_supervisor():
            backoff = 1.0
            while True:
                try:
                    await self.obs.connect()
                    backoff = 1.0
                    self.last_err = None
                    await self._push_state()
                    # 연결 유지 중 대기
                    while self.obs.connected:
                        await asyncio.sleep(0.5)
                except Exception as e:  # noqa: BLE001
                    self.last_err = f"OBS 연결 실패"
                    log("OBS supervisor 오류:", e)
                    await self._push_state()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 15.0)

        obs_task = asyncio.create_task(obs_supervisor())
        last_push = 0.0
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(self.queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    msg = None
                now = time.monotonic()
                if msg is not None and msg.get("type") == "button":
                    boot = msg.get("boot_id")
                    seq = msg.get("seq")
                    if self.dedupe.seen_before(boot, seq):
                        log("중복 명령 무시:", boot, seq)
                        continue
                    bid = msg.get("id", "")
                    if self.obs.connected:
                        try:
                            await self.obs.handle_button(bid)
                        except Exception as e:  # noqa: BLE001
                            self.last_err = f"OBS 명령 실패: {bid}"
                            log("버튼 처리 실패:", bid, e)
                    else:
                        self.last_err = "OBS 연결 없음"
                        log("OBS 미연결 상태라 버튼 무시:", bid)
                    await self._push_state()
                if now - last_push >= 1.0:
                    last_push = now
                    await self._push_state()
        finally:
            obs_task.cancel()
            await self.obs.close()


async def amain(args):
    link = SerialLink(port=args.serial, mock=args.mock_serial)
    if not link.open():
        log("시리얼을 열 수 없습니다. --serial 경로를 지정하거나 기기를 연결하세요.")
        if not args.mock_serial:
            return 2
    obs = ObsClient(args.obs_host, args.obs_port, os.environ.get("OBS_WS_PASSWORD", ""))
    bridge = Bridge(link, obs)
    await bridge.run()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="SHOOT 01 OBS 브리지")
    ap.add_argument("--serial", default=os.environ.get("SERIAL_PORT"), help="시리얼 장치 경로 (기본 자동 탐지)")
    ap.add_argument("--obs-host", default=os.environ.get("OBS_WS_HOST", "127.0.0.1"))
    ap.add_argument("--obs-port", type=int, default=int(os.environ.get("OBS_WS_PORT", "4455")))
    ap.add_argument("--mock-serial", action="store_true", help="하드웨어 없이 stdin/stdout으로 시험")
    args = ap.parse_args(argv)
    try:
        return asyncio.run(amain(args))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
