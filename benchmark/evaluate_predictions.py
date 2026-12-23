# -*- coding: utf-8 -*-
"""
benchmark/evaluate_predictions.py
=================================
Script độc lập chấm điểm benchmark offline cho hệ thống phân loại bình luận.

Chức năng:
1. Đọc tệp Ground Truth (benchmark/ground_truth.csv) và tệp kết quả dự đoán (JSON).
2. Kiểm tra tính toàn vẹn:
   - Thiếu ID so với Ground Truth.
   - ID dư thừa không có trong Ground Truth.
   - Nhãn dự đoán không hợp lệ (ngoài ALLOWED_SENTIMENTS hoặc ALLOWED_TOPICS).
3. Loại bỏ các mẫu needs_human_review=True khỏi điểm số chính thức, thống kê riêng số mẫu bị loại.
4. Tính toán các chỉ số đánh giá chuyên sâu:
   - Confusion Matrix (Ma trận nhầm lẫn cho Sentiment và Topic).
   - Per-class: Precision, Recall, F1-Score, Support.
   - Macro-Averaged F1, Macro-Averaged Precision, Macro-Averaged Recall.
   - Overall Accuracy và Balanced Accuracy.
5. Xử lý an toàn khi thiếu dữ liệu hoặc support=0 (tránh ZeroDivisionError).
6. Xuất báo cáo cấu trúc JSON và in bảng tổng kết ra console.

Ràng buộc an toàn:
- 100% In-Memory / File JSON/CSV cục bộ.
- Không import main.py, không chạy Flask, không kết nối SQL Server, không gọi AI API.
- KHÔNG dùng kết quả kiểm thử này làm điểm số AI thật; ghi rõ thông báo disclaimer.
"""

import sys
import io
import os
import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple, Any, Union, Optional, Set
import pandas as pd

# Thiết lập encoding UTF-8
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Import chỉ các hằng số nhãn hợp lệ từ service (Read-Only)
from services.social_ai_analyzer import ALLOWED_SENTIMENTS, ALLOWED_TOPICS

DISCLAIMER_TEXT = (
    "ĐÂY LÀ KẾT QUẢ ĐÁNH GIÁ MÔ PHỎNG / KIỂM THỬ BỘ CHẤM ĐIỂM BENCHMARK OFFLINE. "
    "DỮ LIỆU ĐƯỢC CHẤM LÀ DỮ LIỆU GIẢ LẬP, KHÔNG PHẢI KẾT QUẢ CHẤT LƯỢNG CỦA MÔ HÌNH AI THẬT."
)


class ClassMetrics:
    """Chỉ số đánh giá của một lớp cụ thể."""

    def __init__(self, class_name: str, tp: int = 0, fp: int = 0, fn: int = 0, support: int = 0):
        self.class_name = class_name
        self.tp = tp
        self.fp = fp
        self.fn = fn
        self.support = support

        self.precision: float = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
        self.recall: float = (tp / support) if support > 0 else 0.0
        self.f1: float = (2 * self.precision * self.recall / (self.precision + self.recall)) if (self.precision + self.recall) > 0 else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "class_name": self.class_name,
            "support": self.support,
            "true_positives": self.tp,
            "false_positives": self.fp,
            "false_negatives": self.fn,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1_score": round(self.f1, 4)
        }


class ClassificationEvaluationResult:
    """Kết quả đánh giá tổng hợp cho một tác vụ (Sentiment hoặc Topic)."""

    def __init__(self, task_name: str, target_classes: List[str]):
        self.task_name = task_name
        self.target_classes = sorted(target_classes)
        self.total_evaluated_samples: int = 0
        self.correct_predictions_count: int = 0

        self.overall_accuracy: float = 0.0
        self.balanced_accuracy: float = 0.0
        self.macro_precision: float = 0.0
        self.macro_recall: float = 0.0
        self.macro_f1: float = 0.0

        self.per_class_metrics: Dict[str, ClassMetrics] = {}
        self.confusion_matrix: Dict[str, Dict[str, int]] = {
            c_actual: {c_pred: 0 for c_pred in self.target_classes}
            for c_actual in self.target_classes
        }

    def compute(self, actuals: List[str], predictions: List[str]):
        """Tính toán toàn bộ các chỉ số thống kê từ cặp (actual, prediction)."""
        self.total_evaluated_samples = len(actuals)
        if self.total_evaluated_samples == 0:
            return

        # 1. Tính Confusion Matrix
        correct = 0
        for y_true, y_pred in zip(actuals, predictions):
            if y_true in self.confusion_matrix and y_pred in self.confusion_matrix[y_true]:
                self.confusion_matrix[y_true][y_pred] += 1
            if y_true == y_pred:
                correct += 1

        self.correct_predictions_count = correct
        self.overall_accuracy = round(correct / self.total_evaluated_samples, 4)

        # 2. Tính TP, FP, FN, Support cho từng lớp
        class_precisions = []
        class_recalls = []
        class_f1s = []

        for c in self.target_classes:
            tp = self.confusion_matrix[c][c]
            support = sum(self.confusion_matrix[c].values())
            fp = sum(self.confusion_matrix[other][c] for other in self.target_classes if other != c)
            fn = support - tp

            cm = ClassMetrics(class_name=c, tp=tp, fp=fp, fn=fn, support=support)
            self.per_class_metrics[c] = cm

            class_precisions.append(cm.precision)
            class_recalls.append(cm.recall)
            class_f1s.append(cm.f1)

        # 3. Macro metrics (unweighted mean across all target classes)
        num_classes = len(self.target_classes)
        self.macro_precision = round(sum(class_precisions) / num_classes, 4) if num_classes > 0 else 0.0
        self.macro_recall = round(sum(class_recalls) / num_classes, 4) if num_classes > 0 else 0.0
        self.macro_f1 = round(sum(class_f1s) / num_classes, 4) if num_classes > 0 else 0.0
        self.balanced_accuracy = self.macro_recall

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_name": self.task_name,
            "total_evaluated_samples": self.total_evaluated_samples,
            "correct_predictions": self.correct_predictions_count,
            "overall_accuracy": self.overall_accuracy,
            "balanced_accuracy": self.balanced_accuracy,
            "macro_precision": self.macro_precision,
            "macro_recall": self.macro_recall,
            "macro_f1": self.macro_f1,
            "per_class_metrics": {c: m.to_dict() for c, m in self.per_class_metrics.items()},
            "confusion_matrix": self.confusion_matrix
        }


class BenchmarkScoringReport:
    """Báo cáo tổng hợp quá trình chấm điểm benchmark offline."""

    def __init__(self):
        self.total_gt_items: int = 0
        self.total_predictions_provided: int = 0
        self.scored_items_count: int = 0
        self.excluded_items_count: int = 0

        # Phân loại lý do loại trừ / không chấm
        self.excluded_human_review_count: int = 0
        self.missing_prediction_count: int = 0
        self.invalid_sentiment_pred_count: int = 0
        self.invalid_topic_pred_count: int = 0

        self.missing_item_ids: List[str] = []
        self.extra_item_ids: List[str] = []
        self.invalid_prediction_records: List[Dict[str, Any]] = []

        self.sentiment_evaluation: Optional[ClassificationEvaluationResult] = None
        self.topic_evaluation: Optional[ClassificationEvaluationResult] = None
        self.item_audit: List[Dict[str, Any]] = []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "disclaimer": DISCLAIMER_TEXT,
            "summary": {
                "total_ground_truth_items": self.total_gt_items,
                "total_predictions_provided": self.total_predictions_provided,
                "scored_items_count": self.scored_items_count,
                "excluded_items_count": self.excluded_items_count,
                "exclusions_breakdown": {
                    "excluded_needs_human_review": self.excluded_human_review_count,
                    "missing_in_predictions": self.missing_prediction_count,
                    "invalid_sentiment_prediction": self.invalid_sentiment_pred_count,
                    "invalid_topic_prediction": self.invalid_topic_pred_count
                },
                "data_integrity": {
                    "missing_ids_count": len(self.missing_item_ids),
                    "missing_item_ids": self.missing_item_ids,
                    "extra_ids_count": len(self.extra_item_ids),
                    "extra_item_ids": self.extra_item_ids,
                    "invalid_prediction_records_count": len(self.invalid_prediction_records),
                    "invalid_prediction_records": self.invalid_prediction_records
                }
            },
            "sentiment_evaluation": self.sentiment_evaluation.to_dict() if self.sentiment_evaluation else None,
            "topic_evaluation": self.topic_evaluation.to_dict() if self.topic_evaluation else None,
            "item_level_audit": self.item_audit
        }


def load_ground_truth(file_path: Union[str, Path, io.StringIO]) -> pd.DataFrame:
    """Nạp tệp Ground Truth CSV."""
    if isinstance(file_path, (str, Path)):
        p = Path(file_path)
        if not p.exists():
            raise FileNotFoundError(f"Không tìm thấy file Ground Truth: {p.resolve()}")
        df = pd.read_csv(p, encoding="utf-8")
    else:
        df = pd.read_csv(file_path)

    required_gt_cols = {"item_id", "expected_sentiment", "expected_topic", "needs_human_review"}
    missing = required_gt_cols - set(df.columns)
    if missing:
        raise ValueError(f"Ground Truth thiếu các cột bắt buộc: {sorted(list(missing))}")

    return df


def load_predictions(predictions_input: Union[str, Path, io.StringIO, List[Dict[str, Any]], Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """
    Nạp dữ liệu dự đoán từ file JSON, chuỗi JSON hoặc đối tượng Python.
    Chuẩn hóa về dạng dictionary: {item_id: {"predicted_sentiment": ..., "predicted_topic": ...}}
    """
    if isinstance(predictions_input, (str, Path)):
        p = Path(predictions_input)
        if isinstance(predictions_input, Path) or (isinstance(predictions_input, str) and (p.exists() or len(predictions_input) < 300 and '\n' not in predictions_input)):
            if not p.exists():
                raise FileNotFoundError(f"Không tìm thấy file dự đoán: {p.resolve()}")
            with open(p, "r", encoding="utf-8") as f:
                raw_data = json.load(f)
        else:
            raw_data = json.loads(predictions_input)
    elif isinstance(predictions_input, io.StringIO):
        raw_data = json.load(predictions_input)
    else:
        raw_data = predictions_input

    normalized_preds: Dict[str, Dict[str, Any]] = {}

    if isinstance(raw_data, list):
        for item in raw_data:
            if not isinstance(item, dict):
                continue
            item_id = item.get("item_id") or item.get("id")
            if not item_id:
                continue
            pred_sent = item.get("predicted_sentiment", item.get("sentiment"))
            pred_top = item.get("predicted_topic", item.get("topic"))
            normalized_preds[str(item_id)] = {
                "predicted_sentiment": pred_sent,
                "predicted_topic": pred_top,
                "raw_record": item
            }
    elif isinstance(raw_data, dict):
        # Có thể là dict dạng {item_id: {sentiment: ..., topic: ...}} hoặc dict bọc trong key "predictions"
        if "predictions" in raw_data and isinstance(raw_data["predictions"], list):
            return load_predictions(raw_data["predictions"])
        for item_id, item_val in raw_data.items():
            if isinstance(item_val, dict):
                pred_sent = item_val.get("predicted_sentiment", item_val.get("sentiment"))
                pred_top = item_val.get("predicted_topic", item_val.get("topic"))
                normalized_preds[str(item_id)] = {
                    "predicted_sentiment": pred_sent,
                    "predicted_topic": pred_top,
                    "raw_record": item_val
                }
    else:
        raise ValueError(f"Định dạng dữ liệu dự đoán không hợp lệ: {type(raw_data)}. Cần mảng JSON hoặc đối tượng dict.")

    return normalized_preds


def evaluate_benchmark(
    ground_truth_input: Union[str, Path, io.StringIO, pd.DataFrame],
    predictions_input: Union[str, Path, io.StringIO, List[Dict[str, Any]], Dict[str, Any]],
    include_review_needed: bool = False
) -> BenchmarkScoringReport:
    """
    Quy trình đối chiếu và chấm điểm benchmark offline:
    1. Kiểm tra ID thừa / thiếu.
    2. Lọc các mẫu needs_human_review=True (nếu include_review_needed=False).
    3. Xác thực tính hợp lệ của nhãn dự đoán.
    4. Tính Confusion Matrix và Metrics (Precision, Recall, F1, Accuracy) cho Sentiment và Topic.
    """
    report = BenchmarkScoringReport()

    # 1. Nạp Ground Truth và Predictions
    if isinstance(ground_truth_input, pd.DataFrame):
        df_gt = ground_truth_input.copy()
    else:
        df_gt = load_ground_truth(ground_truth_input)

    predictions = load_predictions(predictions_input)

    report.total_gt_items = len(df_gt)
    report.total_predictions_provided = len(predictions)

    gt_id_set = set(df_gt["item_id"].astype(str))
    pred_id_set = set(predictions.keys())

    # Kiểm tra ID dư thừa trong file dự đoán
    extra_ids = sorted(list(pred_id_set - gt_id_set))
    report.extra_item_ids = extra_ids

    # 2. Duyệt từng mẫu Ground Truth để phân loại và đối chiếu
    valid_actual_sentiments = []
    valid_predicted_sentiments = []

    valid_actual_topics = []
    valid_predicted_topics = []

    for _, row in df_gt.iterrows():
        item_id = str(row["item_id"])
        exp_sent = row["expected_sentiment"]
        exp_top = row["expected_topic"]

        # Parse needs_human_review an toàn
        raw_review = row.get("needs_human_review", False)
        is_review_needed = str(raw_review).strip().lower() in ["true", "1"]

        # A. Kiểm tra trường hợp cần người duyệt
        if is_review_needed and not include_review_needed:
            report.excluded_items_count += 1
            report.excluded_human_review_count += 1
            report.item_audit.append({
                "item_id": item_id,
                "status": "excluded",
                "reason": "needs_human_review",
                "expected_sentiment": exp_sent,
                "expected_topic": exp_top,
                "predicted_sentiment": predictions.get(item_id, {}).get("predicted_sentiment"),
                "predicted_topic": predictions.get(item_id, {}).get("predicted_topic")
            })
            continue

        # B. Kiểm tra mẫu bị thiếu trong file dự đoán
        if item_id not in predictions:
            report.missing_item_ids.append(item_id)
            report.missing_prediction_count += 1
            report.excluded_items_count += 1
            report.item_audit.append({
                "item_id": item_id,
                "status": "excluded",
                "reason": "missing_prediction",
                "expected_sentiment": exp_sent,
                "expected_topic": exp_top,
                "predicted_sentiment": None,
                "predicted_topic": None
            })
            continue

        pred_data = predictions[item_id]
        pred_sent = pred_data.get("predicted_sentiment")
        pred_top = pred_data.get("predicted_topic")

        # C. Kiểm tra tính hợp lệ của nhãn dự đoán
        is_sent_valid = pred_sent in ALLOWED_SENTIMENTS
        is_top_valid = pred_top in ALLOWED_TOPICS

        if not is_sent_valid or not is_top_valid:
            invalid_info = {"item_id": item_id}
            if not is_sent_valid:
                report.invalid_sentiment_pred_count += 1
                invalid_info["invalid_sentiment"] = pred_sent
            if not is_top_valid:
                report.invalid_topic_pred_count += 1
                invalid_info["invalid_topic"] = pred_top

            report.invalid_prediction_records.append(invalid_info)
            report.excluded_items_count += 1
            report.item_audit.append({
                "item_id": item_id,
                "status": "excluded",
                "reason": "invalid_prediction_label",
                "expected_sentiment": exp_sent,
                "expected_topic": exp_top,
                "predicted_sentiment": pred_sent,
                "predicted_topic": pred_top,
                "details": invalid_info
            })
            continue

        # D. Mẫu đạt chuẩn đưa vào chấm điểm
        report.scored_items_count += 1
        valid_actual_sentiments.append(exp_sent)
        valid_predicted_sentiments.append(pred_sent)

        valid_actual_topics.append(exp_top)
        valid_predicted_topics.append(pred_top)

        report.item_audit.append({
            "item_id": item_id,
            "status": "scored",
            "reason": None,
            "expected_sentiment": exp_sent,
            "predicted_sentiment": pred_sent,
            "sentiment_correct": (exp_sent == pred_sent),
            "expected_topic": exp_top,
            "predicted_topic": pred_top,
            "topic_correct": (exp_top == pred_top)
        })

    # 3. Tính toán ma trận nhầm lẫn và chỉ số đánh giá
    sent_eval = ClassificationEvaluationResult("Sentiment Classification", list(ALLOWED_SENTIMENTS))
    sent_eval.compute(valid_actual_sentiments, valid_predicted_sentiments)
    report.sentiment_evaluation = sent_eval

    topic_eval = ClassificationEvaluationResult("Topic Classification", list(ALLOWED_TOPICS))
    topic_eval.compute(valid_actual_topics, valid_predicted_topics)
    report.topic_evaluation = topic_eval

    return report


def print_evaluation_summary(report: BenchmarkScoringReport):
    """In tóm tắt kết quả đánh giá ra màn hình console."""
    print("=" * 75)
    print(" BÁO CÁO CHẤM ĐIỂM BENCHMARK OFFLINE (SIMULATION / HARNESS TESTING)")
    print("=" * 75)
    print(f"[LƯU Ý QUAN TRỌNG]: {DISCLAIMER_TEXT}")
    print("-" * 75)
    print(f"Tổng số mẫu trong Ground Truth:   {report.total_gt_items}")
    print(f"Số mẫu có trong file dự đoán:    {report.total_predictions_provided}")
    print(f"Số mẫu ĐẠT CHUẨN ĐƯỢC CHẤM:       {report.scored_items_count} / {report.total_gt_items}")
    print(f"Số mẫu BỊ LOẠI KHÔNG CHẤM:       {report.excluded_items_count}")
    print(f"  + Loại do cần người duyệt:      {report.excluded_human_review_count}")
    print(f"  + Thiếu trong file dự đoán:     {report.missing_prediction_count}")
    print(f"  + Nhãn Sentiment không hợp lệ:  {report.invalid_sentiment_pred_count}")
    print(f"  + Nhãn Topic không hợp lệ:      {report.invalid_topic_pred_count}")

    if report.extra_item_ids:
        print(f"  * Cảnh báo: Có {len(report.extra_item_ids)} ID dư thừa trong file dự đoán.")

    if report.scored_items_count == 0:
        print("\n[CẢNH BÁO]: Không có mẫu nào đủ điều kiện để tính điểm số.")
        print("=" * 75)
        return

    # Tóm tắt Sentiment
    s_eval = report.sentiment_evaluation
    print("\n" + "=" * 35 + " SENTIMENT METRICS " + "=" * 35)
    print(f"Mẫu chấm: {s_eval.total_evaluated_samples} | Đúng: {s_eval.correct_predictions_count} | Accuracy: {s_eval.overall_accuracy * 100:.2f}% | Macro F1: {s_eval.macro_f1:.4f}")
    print(f"Balanced Accuracy: {s_eval.balanced_accuracy * 100:.2f}% | Macro Precision: {s_eval.macro_precision:.4f} | Macro Recall: {s_eval.macro_recall:.4f}")
    print("-" * 75)
    print(f"{'Lớp Cảm Xúc':<15} {'Support':<10} {'Precision':<12} {'Recall':<12} {'F1-Score':<12}")
    for c_name, m in s_eval.per_class_metrics.items():
        print(f"{c_name:<15} {m.support:<10} {m.precision:<12.4f} {m.recall:<12.4f} {m.f1:<12.4f}")

    # Tóm tắt Topic
    t_eval = report.topic_evaluation
    print("\n" + "=" * 36 + " TOPIC METRICS " + "=" * 36)
    print(f"Mẫu chấm: {t_eval.total_evaluated_samples} | Đúng: {t_eval.correct_predictions_count} | Accuracy: {t_eval.overall_accuracy * 100:.2f}% | Macro F1: {t_eval.macro_f1:.4f}")
    print(f"Balanced Accuracy: {t_eval.balanced_accuracy * 100:.2f}% | Macro Precision: {t_eval.macro_precision:.4f} | Macro Recall: {t_eval.macro_recall:.4f}")
    print("-" * 75)
    print(f"{'Lớp Chủ Đề':<24} {'Support':<8} {'Precision':<12} {'Recall':<12} {'F1-Score':<12}")
    for c_name, m in t_eval.per_class_metrics.items():
        print(f"{c_name:<24} {m.support:<8} {m.precision:<12.4f} {m.recall:<12.4f} {m.f1:<12.4f}")

    print("=" * 75)


def export_report_json(report: BenchmarkScoringReport, output_path: Union[str, Path]):
    """Lưu báo cáo chấm điểm chi tiết ra tệp JSON."""
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with open(out_p, "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)
    print(f"\nĐã xuất báo cáo chi tiết ra file JSON: {out_p.resolve()}")


def main():
    default_gt = PROJECT_ROOT / "benchmark" / "ground_truth.csv"
    default_output = PROJECT_ROOT / "benchmark" / "benchmark_evaluation_report.json"

    parser = argparse.ArgumentParser(
        description="Chấm điểm benchmark offline đánh giá phân loại bình luận (Simulation)."
    )
    parser.add_argument(
        "--ground-truth",
        type=str,
        default=str(default_gt),
        help="Đường dẫn đến file Ground Truth CSV (mặc định: benchmark/ground_truth.csv)"
    )
    parser.add_argument(
        "--predictions",
        type=str,
        required=True,
        help="Đường dẫn đến file kết quả dự đoán (JSON)"
    )
    parser.add_argument(
        "--output-report",
        type=str,
        default=str(default_output),
        help="Đường dẫn lưu kết quả đánh giá dạng JSON (mặc định: benchmark/benchmark_evaluation_report.json)"
    )
    parser.add_argument(
        "--include-review-needed",
        action="store_true",
        help="Bao gồm cả các mẫu cần người duyệt (needs_human_review=True) vào tính điểm."
    )

    args = parser.parse_args()

    try:
        report = evaluate_benchmark(
            ground_truth_input=args.ground_truth,
            predictions_input=args.predictions,
            include_review_needed=args.include_review_needed
        )
        print_evaluation_summary(report)

        if args.output_report:
            export_report_json(report, args.output_report)

    except Exception as e:
        print(f"\n[LỖI] Tiến trình chấm điểm benchmark thất bại: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
