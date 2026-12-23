# -*- coding: utf-8 -*-
import unittest
from unittest.mock import patch, MagicMock
from main import app
import database as db

class TestDispatchAction(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.client = self.app.test_client()

    @patch('database.dispatch_social_recommendation')
    def test_dispatch_recommendation_endpoint_success(self, mock_dispatch):
        mock_dispatch.return_value = {
            "success": True,
            "recommendation_id": 1,
            "approval_id": 25,
            "status": "PendingApproval",
            "department": "Phòng Đào tạo - Khảo thí",
            "ticket_code": "TCK-DT-2026-001",
            "recipient": "PGS.TS Trưởng phòng Đào tạo"
        }

        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['logged_in'] = True
            sess['user'] = {'id': 1, 'username': 'admin', 'role': 'Admin'}

        res = self.client.post('/api/v1/social/recommendations/1/dispatch', json={
            "department": "Phòng Đào tạo - Khảo thí",
            "recipient": "PGS.TS Trưởng phòng Đào tạo",
            "ticket_code": "TCK-DT-2026-001",
            "notes": "Xử lý gấp"
        })

        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("TCK-DT-2026-001", data["message"])
        mock_dispatch.assert_called_once()

    def test_dispatch_recommendation_endpoint_rejects_empty_department(self):
        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['logged_in'] = True

        res = self.client.post('/api/v1/social/recommendations/1/dispatch', json={
            "department": ""
        })

        self.assertEqual(res.status_code, 400)
        data = res.get_json()
        self.assertEqual(data["status"], "error")

    @patch('database.dispatch_social_recommendation')
    def test_dispatch_recommendation_endpoint_failure(self, mock_dispatch):
        mock_dispatch.return_value = {
            "success": False,
            "error": "Database error"
        }

        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['logged_in'] = True

        res = self.client.post('/api/v1/social/recommendations/1/dispatch', json={
            "department": "Phòng Tài chính"
        })

        self.assertEqual(res.status_code, 500)
        data = res.get_json()
        self.assertEqual(data["status"], "error")

    @patch('database.log_audit_action')
    @patch('database.get_connection')
    def test_dispatch_moves_to_pending_approval_and_creates_approval_request(self, mock_get_conn, mock_audit):
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor

        # 1. SocialRecommendations SELECT
        # 2. Departments SELECT
        # 3. SocialDatasets SELECT
        # 4. IngestionJobs SELECT
        # 5. SocialComments real snippet SELECT
        # 6. ApprovalRequests existing check
        # 7. ApprovalRequests INSERT OUTPUT
        mock_cursor.fetchone.side_effect = [
            (1, 'Xử lý CSVC phòng B302', 'Quan sát', 'Trích dẫn gốc', 'High', '["Kiểm tra điều hòa"]', 'Proposed'),
            (108,),
            ('Job #1 - test.csv', 'CSV'),
            (1,),
            ('Điều hòa phòng B302 hỏng cả tuần rồi!', 'Bài viết gốc'),
            None,
            (99,),
        ]

        res = db.dispatch_social_recommendation(
            recommendation_id=10,
            target_department='Phòng Quản lý dự án - Quản trị',
            recipient='Trưởng phòng CSVC',
            ticket_code='TCK-CSVC-2026-010',
            notes='Xử lý trong 24h',
            user_id=1,
        )

        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "PendingApproval")
        self.assertEqual(res["approval_id"], 99)
        self.assertEqual(res["job_id"], 1)
        mock_conn.commit.assert_called_once()
        mock_audit.assert_called_once()
        executed_sqls = [call.args[0] for call in mock_cursor.execute.call_args_list]
        self.assertTrue(any('INSERT INTO dbo.ApprovalRequests' in sql for sql in executed_sqls))
        self.assertTrue(any("Status = N'PendingApproval'" in sql for sql in executed_sqls))

    @patch('database.log_audit_action')
    @patch('database.decide_approval_request', return_value=True)
    @patch('database.get_connection')
    @patch('database.get_user_by_id', return_value={'UserID': 5, 'Role': 'Admin'})
    @patch('database.get_approval_request')
    def test_approve_dispatch_execution_activates_recommendation_and_task(
        self, mock_get_req, mock_get_user, mock_get_conn, mock_decide, mock_audit
    ):
        from services.approval_service import ApprovalService

        mock_get_req.return_value = {
            "ApprovalID": 99,
            "JobID": 1,
            "DepartmentID": 108,
            "ActionType": "DispatchExecutionApproval",
            "ActionDetailsJSON": {
                "recommendation_id": 10,
                "ticket_code": "TCK-CSVC-2026-010",
                "target_department": "Phòng Quản lý dự án - Quản trị",
                "recipient": "Trưởng phòng CSVC",
                "title": "Xử lý CSVC phòng B302",
                "priority": "High",
            },
            "RequestedBy": 5,
            "Status": "Pending",
        }
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.side_effect = [None, (42,)]

        res = ApprovalService.approve_request(approval_id=99, approver_id=5, comments="Đồng ý triển khai")
        self.assertEqual(res["status"], "Approved")
        self.assertTrue(res["is_business_executed"])
        self.assertEqual(res["task_id"], 42)
        executed_sqls = [call.args[0] for call in mock_cursor.execute.call_args_list]
        self.assertTrue(any('INSERT INTO dbo.DepartmentTasks' in sql for sql in executed_sqls))
        self.assertTrue(any("SET Status = N'InProgress'" in sql for sql in executed_sqls))

    @patch('database.log_audit_action')
    @patch('database.decide_approval_request', return_value=True)
    @patch('database.get_connection')
    @patch('database.get_user_by_id', return_value={'UserID': 5, 'Role': 'Admin'})
    @patch('database.get_approval_request')
    def test_reject_dispatch_execution_marks_recommendation_rejected(
        self, mock_get_req, mock_get_user, mock_get_conn, mock_decide, mock_audit
    ):
        from services.approval_service import ApprovalService

        mock_get_req.return_value = {
            "ApprovalID": 99,
            "JobID": 1,
            "DepartmentID": 108,
            "ActionType": "DispatchExecutionApproval",
            "ActionDetailsJSON": {
                "recommendation_id": 10,
                "ticket_code": "TCK-CSVC-2026-010",
                "target_department": "Phòng Quản lý dự án - Quản trị",
            },
            "RequestedBy": 5,
            "Status": "Pending",
        }
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor

        res = ApprovalService.reject_request(approval_id=99, rejecter_id=5, reason="Chưa đúng phòng ban")
        self.assertEqual(res["status"], "Rejected")
        executed_sqls = [call.args[0] for call in mock_cursor.execute.call_args_list]
        self.assertTrue(any("SET Status = N'Rejected'" in sql for sql in executed_sqls))

    def test_department_routing_ignores_false_substring_matches(self):
        from services.decision_support_agent import DecisionSupportAgent

        # Kiểm tra không bị khớp nhầm từ ngắn 'cv', 'job', 'wc' trong tiếng Việt
        dept = DecisionSupportAgent._resolve_target_department(
            topic="Học phí và học bổng",
            matching_items=[
                {"content": "công việc gia đình bận rộn nên đóng tiền học phí hơi trễ"},
                {"content": "học phí kỳ này tăng cần gia hạn nộp tiền"},
            ],
        )
        self.assertEqual(dept, "Phòng Tài chính")


if __name__ == '__main__':
    unittest.main()

