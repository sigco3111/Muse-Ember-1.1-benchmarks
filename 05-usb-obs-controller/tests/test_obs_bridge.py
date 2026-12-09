"""obs_bridge 순수 로직 테스트 (하드웨어/OBS 불필요).

실행: python3 -m unittest discover -s tests -v   (05-usb-obs-controller 폴더에서)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "host"))
import obs_bridge as b  # noqa: E402


class TestAuth(unittest.TestCase):
    def test_protocol_doc_vector(self):
        # obs-websocket 공식 프로토콜 문서의 인증 절차:
        # secret = base64(sha256(password+salt)); auth = base64(sha256(secret+challenge))
        # (문서의 Hello/Identify 예시 값들은 서로 짝지어진 실측 쌍이 아니므로
        #  여기서는 절차를 테스트 안에서 독립 구현해 대조한다.)
        import base64
        import hashlib

        pw = "supersecretpassword"
        salt = "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI="
        chal = "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY="
        secret = base64.b64encode(hashlib.sha256((pw + salt).encode()).digest()).decode()
        expected = base64.b64encode(hashlib.sha256((secret + chal).encode()).digest()).decode()
        self.assertEqual(b.make_auth(pw, salt, chal), expected)
        self.assertNotEqual(b.make_auth("wrong", salt, chal), expected)


class TestParseAndDedupe(unittest.TestCase):
    def test_parse_valid(self):
        m = b.parse_device_line('{"type":"button","id":"rec","seq":3,"boot_id":9}')
        self.assertEqual(m["id"], "rec")

    def test_parse_invalid(self):
        self.assertIsNone(b.parse_device_line("not json"))
        self.assertIsNone(b.parse_device_line(""))
        self.assertIsNone(b.parse_device_line('{"nope":1}'))

    def test_dedupe(self):
        d = b.Dedupe()
        self.assertFalse(d.seen_before(1, 1))
        self.assertTrue(d.seen_before(1, 1))
        self.assertFalse(d.seen_before(1, 2))
        self.assertFalse(d.seen_before(2, 1))  # 재부팅 boot_id 변경
        self.assertFalse(d.seen_before(None, None))


class TestStateAndScenes(unittest.TestCase):
    def test_build_state_recording(self):
        s = b.build_state(True, True, 95.7, "Main", None)
        self.assertEqual(s["elapsed_s"], 95)
        self.assertTrue(s["recording"])

    def test_build_state_stopped_elapsed_zero(self):
        s = b.build_state(True, False, 95.7, "Main", None)
        self.assertEqual(s["elapsed_s"], 0)

    def test_next_scene_wrap(self):
        scenes = [{"sceneName": "A"}, {"sceneName": "B"}, {"sceneName": "C"}]
        self.assertEqual(b.next_scene(scenes, "A", 1), "B")
        self.assertEqual(b.next_scene(scenes, "C", 1), "A")
        self.assertEqual(b.next_scene(scenes, "A", -1), "C")
        self.assertEqual(b.next_scene(scenes, "missing", 1), "A")
        self.assertIsNone(b.next_scene([], "A", 1))


if __name__ == "__main__":
    unittest.main()
