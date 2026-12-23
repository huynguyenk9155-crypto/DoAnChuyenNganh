# -*- coding: utf-8 -*-
import io
import json
import unittest
from main import app

class TestVisualFileRPA(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.client = self.app.test_client()

    def test_classify_stream_unauthorized(self):
        """Kiểm tra từ chối 401 khi chưa đăng nhập (user_id is None)"""
        with self.client.session_transaction() as sess:
            sess["user_id"] = None
        res = self.client.post("/api/v1/agent/ingestion/classify-stream")
        self.assertEqual(res.status_code, 401)
        data = res.get_json()
        self.assertEqual(data.get("status"), "error")

    def test_classify_stream_empty_file(self):
        """Kiểm tra báo lỗi 400 khi file rỗng"""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        data = {
            "file": (io.BytesIO(b""), "empty.csv")
        }
        res = self.client.post(
            "/api/v1/agent/ingestion/classify-stream",
            data=data,
            content_type="multipart/form-data"
        )
        self.assertEqual(res.status_code, 400)

    def test_classify_stream_unsupported_extension(self):
        """Kiểm tra báo lỗi 400 với định dạng không được hỗ trợ"""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        data = {
            "file": (io.BytesIO(b"sample text"), "malicious.exe")
        }
        res = self.client.post(
            "/api/v1/agent/ingestion/classify-stream",
            data=data,
            content_type="multipart/form-data"
        )
        self.assertEqual(res.status_code, 400)
        json_data = res.get_json()
        self.assertIn("chưa được hỗ trợ", json_data.get("message", ""))

    def test_classify_stream_csv_admissions_success(self):
        """Kiểm tra quét trực quan Visual File RPA với file Tuyển sinh (CSV)"""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        csv_content = (
            "Họ và tên,Số điện thoại,Email,Ngành học,Trường THPT,Điểm xét tuyển\n"
            "Nguyễn Văn An,0912345678,an.nv@gmail.com,Công nghệ thông tin,THPT Lê Quý Đôn,27.5\n"
            "Lê Thị Bích,0987654321,bich.lt@gmail.com,Quản trị kinh doanh,THPT Chu Văn An,25.0\n"
            "Trần Minh Đức,0909112233,duc.tm@gmail.com,Trí tuệ nhân tạo,THPT Chuyên Hà Nội Amsterdam,28.0\n"
        ).encode("utf-8")

        data = {
            "file": (io.BytesIO(csv_content), "danh_sach_xet_tuyen_2026.csv")
        }
        res = self.client.post(
            "/api/v1/agent/ingestion/classify-stream",
            data=data,
            content_type="multipart/form-data"
        )

        self.assertEqual(res.status_code, 200)
        self.assertIn("text/event-stream", res.content_type)

        raw_events = res.data.decode("utf-8")
        lines = raw_events.split("\n\n")

        events = []
        for block in lines:
            if not block.strip():
                continue
            for line in block.split("\n"):
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))

        # Kiểm tra sự kiện
        event_types = [e.get("type") for e in events]
        self.assertIn("log", event_types)
        self.assertIn("preview", event_types)
        self.assertIn("scan_column", event_types)
        self.assertIn("complete", event_types)

        # Kiểm tra preview data
        preview_evt = next(e for e in events if e.get("type") == "preview")
        self.assertEqual(preview_evt.get("filename"), "danh_sach_xet_tuyen_2026.csv")
        self.assertIn("Họ và tên", preview_evt.get("columns", []))
        self.assertIn("Số điện thoại", preview_evt.get("columns", []))
        self.assertGreaterEqual(len(preview_evt.get("rows", [])), 3)

        # Kiểm tra scan_column data
        scan_evts = [e for e in events if e.get("type") == "scan_column"]
        detected_tags = [e.get("matched_tag") for e in scan_evts if e.get("matched_tag")]
        self.assertIn("AdmissionsLead", detected_tags)

        # Kiểm tra complete event
        complete_evt = next(e for e in events if e.get("type") == "complete")
        self.assertEqual(complete_evt.get("status"), "success")
        self.assertIsNotNone(complete_evt.get("job_id"))
        clf_data = complete_evt.get("data", {})
        self.assertEqual(clf_data.get("detected_data_type"), "AdmissionsLead")

    def test_classify_stream_csv_tuition_success(self):
        """Kiểm tra quét trực quan Visual File RPA với file Học phí (CSV)"""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        csv_content = (
            "Mã sinh viên,Họ và tên,Học phí,Số tiền,Số biên lai,Ngày thanh toán\n"
            "SV202601,Nguyễn Văn Cường,18500000,18500000,BL-2026-001,2026-11-10\n"
            "SV202602,Phạm Thị Duyên,18500000,18500000,BL-2026-002,2026-11-11\n"
        ).encode("utf-8")

        data = {
            "file": (io.BytesIO(csv_content), "thu_hoc_phi_k20.csv")
        }
        res = self.client.post(
            "/api/v1/agent/ingestion/classify-stream",
            data=data,
            content_type="multipart/form-data"
        )

        self.assertEqual(res.status_code, 200)
        raw_events = res.data.decode("utf-8")
        events = [json.loads(l[6:]) for b in raw_events.split("\n\n") for l in b.split("\n") if l.startswith("data: ")]

        complete_evt = next((e for e in events if e.get("type") == "complete"), None)
        self.assertIsNotNone(complete_evt)
        self.assertEqual(complete_evt["data"]["detected_data_type"], "TuitionPayment")

if __name__ == "__main__":
    unittest.main()
