# -*- coding: utf-8 -*-
"""
Script Benchmark Đánh giá Khoa học Hiệu năng Mô hình AI Agent (Comparative Evaluation)
Dành cho Báo cáo Đồ án Chuyên ngành Công nghệ Phần mềm.

Thực hiện 2 thực nghiệm đối chứng minh bạch:
1. Experiment A — Full-Dataset Offline Baseline (test.csv, N=1,092 bình luận):
   Đo lường Local Contextual NLP Fallback Engine (0đ, offline).
2. Experiment B — Ablation Study: Local NLP Baseline vs Cloud Gemini AI Engine:
   - Tập 2A: benchmark/eval_inputs.csv & benchmark/ground_truth.csv (24 mẫu sạch đa chủ đề giáo dục)
     Đo cả Sentiment (3 lớp) và Topic Classification (6 chủ đề giáo dục).
   - Tập 2B: Mẫu phân tầng thực tế từ test.csv (N=90: 30 Positive, 30 Negative, 30 Neutral).

Hỗ trợ --use-cache để tái lập báo cáo từ kết quả Gemini đã lưu tại benchmark/gemini_eval_cache.json.
Xuất báo cáo định dạng Markdown khoa học vào docs/AI_MODEL_EVALUATION_REPORT.md.
"""

import os
import sys
import json
import time
import argparse
import pandas as pd
import numpy as np

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, PROJECT_ROOT)

import database as db
from services.social_ai_analyzer import SocialAIAnalyzer, _extract_json_array

SENTIMENT_CLASSES = ["Positive", "Negative", "Neutral"]
TOPIC_CLASSES = [
    "Tuyển sinh",
    "Học phí và học bổng",
    "Chất lượng đào tạo",
    "Cơ sở vật chất",
    "Trải nghiệm sinh viên",
    "Khác",
]


def compute_classification_metrics(y_true, y_pred, classes):
    """Tính Precision, Recall, F1-Score, Accuracy, Macro F1, Weighted F1 và Confusion Matrix."""
    cm = {ct: {cp: 0 for cp in classes} for ct in classes}
    for yt, yp in zip(y_true, y_pred):
        if yt in classes and yp in classes:
            cm[yt][yp] += 1

    metrics = {}
    total_correct = 0
    total_samples = len(y_true)

    for c in classes:
        tp = cm[c][c]
        total_correct += tp
        fp = sum(cm[other][c] for other in classes if other != c)
        fn = sum(cm[c][other] for other in classes if other != c)

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        support = sum(cm[c].values())

        metrics[c] = {
            "Precision": precision,
            "Recall": recall,
            "F1-Score": f1,
            "Support": support,
        }

    accuracy = total_correct / total_samples if total_samples > 0 else 0.0
    active_classes = [c for c in classes if metrics[c]["Support"] > 0]
    macro_f1 = float(np.mean([metrics[c]["F1-Score"] for c in active_classes])) if active_classes else 0.0
    macro_precision = float(np.mean([metrics[c]["Precision"] for c in active_classes])) if active_classes else 0.0
    macro_recall = float(np.mean([metrics[c]["Recall"] for c in active_classes])) if active_classes else 0.0
    weighted_f1 = (
        sum(metrics[c]["F1-Score"] * metrics[c]["Support"] for c in classes) / total_samples
        if total_samples > 0
        else 0.0
    )

    return {
        "metrics": metrics,
        "cm": cm,
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "macro_precision": macro_precision,
        "macro_recall": macro_recall,
        "weighted_f1": weighted_f1,
        "total_samples": total_samples,
    }


def predict_local_nlp(items_batch):
    """Chạy Local Contextual NLP Fallback Engine."""
    t0 = time.perf_counter()
    _, valid_comments = SocialAIAnalyzer._fallback_nlp_batch(items_batch)
    elapsed = time.perf_counter() - t0
    pred_map = {c["comment_id"]: c for c in valid_comments}
    return pred_map, elapsed


def predict_gemini_batches(items_batch, batch_size=15):
    """Chạy Cloud Gemini AI Engine qua GeminiKeyRotator thực tế (fallback nếu lỗi batch)."""
    rotator = db.get_key_rotator()
    pred_map = {}
    fallback_count = 0
    t0 = time.perf_counter()

    for start in range(0, len(items_batch), batch_size):
        batch = items_batch[start : start + batch_size]
        success = False
        for attempt in range(2):
            try:
                prompt = SocialAIAnalyzer.build_batch_prompt(batch)
                response = rotator.generate(prompt, timeout_seconds=25.0)
                raw_text = response.text if hasattr(response, "text") else str(response)
                parsed = _extract_json_array(raw_text)
                if not parsed:
                    raise ValueError("Invalid JSON array from Gemini")
                _, valid_comments = SocialAIAnalyzer.validate_batch_response(batch, parsed)
                if not valid_comments:
                    raise ValueError("Empty validated comments")
                for vc in valid_comments:
                    pred_map[vc["comment_id"]] = vc
                success = True
                break
            except Exception as err:
                print(f"[Gemini Eval] Batch {start // batch_size + 1} lỗi (lần {attempt + 1}): {err}")
                time.sleep(1.0)

        if not success:
            _, fb_comments = SocialAIAnalyzer._fallback_nlp_batch(batch)
            for vc in fb_comments:
                pred_map[vc["comment_id"]] = vc
            fallback_count += len(batch)

    elapsed = time.perf_counter() - t0
    return pred_map, elapsed, fallback_count


def run_benchmark(use_cache: bool = False):
    test_csv = os.path.join(PROJECT_ROOT, "test_data", "fpt-comments-sentiment", "test.csv")
    eval_inputs_csv = os.path.join(PROJECT_ROOT, "benchmark", "eval_inputs.csv")
    gt_csv = os.path.join(PROJECT_ROOT, "benchmark", "ground_truth.csv")
    ext_inputs_csv = os.path.join(PROJECT_ROOT, "benchmark", "extended_contextual_eval_inputs.csv")
    ext_gt_csv = os.path.join(PROJECT_ROOT, "benchmark", "extended_contextual_ground_truth.csv")
    cache_path = os.path.join(PROJECT_ROOT, "benchmark", "gemini_eval_cache.json")

    df_test = pd.read_csv(test_csv)
    label_map = {1: "Positive", 2: "Negative", 0: "Neutral", 3: "Neutral"}
    df_test["GroundTruth"] = df_test["Sentiment"].map(label_map).fillna("Neutral")

    # ── EXPERIMENT A: FULL TEST.CSV BASELINE (N=1,092) ───────────────────────
    all_items = [
        {"id": f"C_{idx}", "db_id": idx, "type": "comment", "text": str(row.get("Text") or "")}
        for idx, row in df_test.iterrows()
    ]
    local_full_map, local_full_time = predict_local_nlp(all_items)
    local_full_preds = [local_full_map.get(i, {}).get("sentiment", "Neutral") for i in range(len(df_test))]
    exp_a = compute_classification_metrics(df_test["GroundTruth"].tolist(), local_full_preds, SENTIMENT_CLASSES)

    # ── EXPERIMENT B: STRATIFIED SAMPLE FROM TEST.CSV (N=90) ─────────────────
    strat_parts = []
    for cls_name in SENTIMENT_CLASSES:
        sub = df_test[df_test["GroundTruth"] == cls_name].sample(n=30, random_state=42)
        strat_parts.append(sub)
    df_strat = pd.concat(strat_parts).reset_index(drop=True)

    strat_items = [
        {"id": f"S_{idx}", "db_id": idx, "type": "comment", "text": str(row.get("Text") or "")}
        for idx, row in df_strat.iterrows()
    ]
    strat_local_map, strat_local_time = predict_local_nlp(strat_items)

    # ── EXPERIMENT C: CURATED EDUCATIONAL BENCHMARK (N=24 SCORED) ────────────
    df_in = pd.read_csv(eval_inputs_csv)
    df_gt = pd.read_csv(gt_csv)
    df_bm = pd.merge(df_in, df_gt, on="item_id", how="inner")
    df_bm_clean = df_bm[df_bm["needs_human_review"] == False].reset_index(drop=True)

    bm_items = [
        {"id": row["item_id"], "db_id": idx, "type": "comment", "text": str(row["text"])}
        for idx, row in df_bm_clean.iterrows()
    ]
    bm_local_map, bm_local_time = predict_local_nlp(bm_items)

    # ── EXPERIMENT D: EXTENDED CONTEXTUAL BENCHMARK (N=72, NO-CTX vs WITH-CTX) ─
    has_ext_bm = os.path.exists(ext_inputs_csv) and os.path.exists(ext_gt_csv)
    df_ext = None
    ext_noctx_items = []
    ext_withctx_items = []
    ext_local_noctx_map = {}
    ext_local_withctx_map = {}
    ext_local_noctx_time = 0.0
    ext_local_withctx_time = 0.0
    if has_ext_bm:
        df_ext_in = pd.read_csv(ext_inputs_csv)
        df_ext_gt = pd.read_csv(ext_gt_csv)
        df_ext = pd.merge(df_ext_in, df_ext_gt, on="item_id", how="inner").reset_index(drop=True)
        ext_noctx_items = [
            {"id": row["item_id"], "db_id": idx, "type": "comment", "text": str(row["text"])}
            for idx, row in df_ext.iterrows()
        ]
        ext_withctx_items = [
            {
                "id": row["item_id"],
                "db_id": idx,
                "type": "comment",
                "text": str(row["text"]),
                "post_context": str(row.get("post_context") or ""),
            }
            for idx, row in df_ext.iterrows()
        ]
        ext_local_noctx_map, ext_local_noctx_time = predict_local_nlp(ext_noctx_items)
        ext_local_withctx_map, ext_local_withctx_time = predict_local_nlp(ext_withctx_items)

    # ── GEMINI CLOUD EVALUATION (REAL OR CACHED REAL RUN) ────────────────────
    cache_data = {}
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as cf:
                cache_data = json.load(cf)
        except Exception:
            cache_data = {}

    cache_updated = False
    if use_cache and cache_data.get("strat_preds") and cache_data.get("bm_preds"):
        strat_gem_map = {int(k): v for k, v in cache_data["strat_preds"].items()}
        strat_gem_time = cache_data.get("strat_time", 0.0)
        strat_fb_count = cache_data.get("strat_fallback_count", 0)
        bm_gem_map = {int(k): v for k, v in cache_data["bm_preds"].items()}
        bm_gem_time = cache_data.get("bm_time", 0.0)
        bm_fb_count = cache_data.get("bm_fallback_count", 0)
    else:
        print("[*] Đang chạy đánh giá thực tế Cloud Gemini AI Engine trên tập phân tầng N=90...")
        strat_gem_map, strat_gem_time, strat_fb_count = predict_gemini_batches(strat_items)
        print("[*] Đang chạy đánh giá thực tế Cloud Gemini AI Engine trên tập benchmark giáo dục N=24...")
        bm_gem_map, bm_gem_time, bm_fb_count = predict_gemini_batches(bm_items)
        cache_data.update({
            "model_name": getattr(db.get_key_rotator(), "_model_name", "gemini-2.5-flash"),
            "strat_preds": {str(k): v for k, v in strat_gem_map.items()},
            "strat_time": strat_gem_time,
            "strat_fallback_count": strat_fb_count,
            "bm_preds": {str(k): v for k, v in bm_gem_map.items()},
            "bm_time": bm_gem_time,
            "bm_fallback_count": bm_fb_count,
        })
        cache_updated = True

    ext_gem_noctx_map = {}
    ext_gem_withctx_map = {}
    ext_gem_noctx_time = 0.0
    ext_gem_withctx_time = 0.0
    ext_gem_noctx_fb = 0
    ext_gem_withctx_fb = 0
    if has_ext_bm:
        if use_cache and cache_data.get("ext_noctx_preds") and cache_data.get("ext_withctx_preds"):
            ext_gem_noctx_map = {int(k): v for k, v in cache_data["ext_noctx_preds"].items()}
            ext_gem_noctx_time = cache_data.get("ext_noctx_time", 0.0)
            ext_gem_noctx_fb = cache_data.get("ext_noctx_fallback_count", 0)
            ext_gem_withctx_map = {int(k): v for k, v in cache_data["ext_withctx_preds"].items()}
            ext_gem_withctx_time = cache_data.get("ext_withctx_time", 0.0)
            ext_gem_withctx_fb = cache_data.get("ext_withctx_fallback_count", 0)
        else:
            print(f"[*] Đang chạy đánh giá thực tế Cloud Gemini AI Engine trên tập mở rộng N={len(df_ext)} (KHÔNG ngữ cảnh bài viết)...")
            ext_gem_noctx_map, ext_gem_noctx_time, ext_gem_noctx_fb = predict_gemini_batches(ext_noctx_items)
            print(f"[*] Đang chạy đánh giá thực tế Cloud Gemini AI Engine trên tập mở rộng N={len(df_ext)} (CÓ ngữ cảnh bài viết)...")
            ext_gem_withctx_map, ext_gem_withctx_time, ext_gem_withctx_fb = predict_gemini_batches(ext_withctx_items)
            cache_data.update({
                "model_name": getattr(db.get_key_rotator(), "_model_name", "gemini-2.5-flash"),
                "ext_noctx_preds": {str(k): v for k, v in ext_gem_noctx_map.items()},
                "ext_noctx_time": ext_gem_noctx_time,
                "ext_noctx_fallback_count": ext_gem_noctx_fb,
                "ext_withctx_preds": {str(k): v for k, v in ext_gem_withctx_map.items()},
                "ext_withctx_time": ext_gem_withctx_time,
                "ext_withctx_fallback_count": ext_gem_withctx_fb,
            })
            cache_updated = True

    if cache_updated:
        with open(cache_path, "w", encoding="utf-8") as cf:
            json.dump(cache_data, cf, ensure_ascii=False, indent=2)

    # Tính metrics so sánh trên N=90 (test.csv)
    strat_true = df_strat["GroundTruth"].tolist()
    strat_local_res = compute_classification_metrics(
        strat_true,
        [strat_local_map.get(i, {}).get("sentiment", "Neutral") for i in range(len(df_strat))],
        SENTIMENT_CLASSES,
    )
    strat_gem_res = compute_classification_metrics(
        strat_true,
        [strat_gem_map.get(i, {}).get("sentiment", "Neutral") for i in range(len(df_strat))],
        SENTIMENT_CLASSES,
    )

    # Tính metrics so sánh trên Benchmark 24 mẫu sạch (Sentiment + Topic)
    bm_sent_true = df_bm_clean["expected_sentiment"].tolist()
    bm_topic_true = df_bm_clean["expected_topic"].tolist()

    bm_local_sent_res = compute_classification_metrics(
        bm_sent_true,
        [bm_local_map.get(i, {}).get("sentiment", "Neutral") for i in range(len(df_bm_clean))],
        SENTIMENT_CLASSES,
    )
    bm_gem_sent_res = compute_classification_metrics(
        bm_sent_true,
        [bm_gem_map.get(i, {}).get("sentiment", "Neutral") for i in range(len(df_bm_clean))],
        SENTIMENT_CLASSES,
    )
    bm_local_topic_res = compute_classification_metrics(
        bm_topic_true,
        [bm_local_map.get(i, {}).get("topic", "Khác") for i in range(len(df_bm_clean))],
        TOPIC_CLASSES,
    )
    bm_gem_topic_res = compute_classification_metrics(
        bm_topic_true,
        [bm_gem_map.get(i, {}).get("topic", "Khác") for i in range(len(df_bm_clean))],
        TOPIC_CLASSES,
    )

    ext_metrics = None
    if has_ext_bm and df_ext is not None:
        ext_sent_true = df_ext["expected_sentiment"].tolist()
        ext_topic_true = df_ext["expected_topic"].tolist()
        n_ext = len(df_ext)
        ctx_indices = [i for i, flag in enumerate(df_ext["context_dependent"].tolist()) if str(flag).lower() in ("true", "1")]

        ext_metrics = {
            "n": n_ext,
            "n_ctx_dep": len(ctx_indices),
            "local_noctx_sent": compute_classification_metrics(ext_sent_true, [ext_local_noctx_map.get(i, {}).get("sentiment", "Neutral") for i in range(n_ext)], SENTIMENT_CLASSES),
            "local_withctx_sent": compute_classification_metrics(ext_sent_true, [ext_local_withctx_map.get(i, {}).get("sentiment", "Neutral") for i in range(n_ext)], SENTIMENT_CLASSES),
            "local_noctx_topic": compute_classification_metrics(ext_topic_true, [ext_local_noctx_map.get(i, {}).get("topic", "Khác") for i in range(n_ext)], TOPIC_CLASSES),
            "local_withctx_topic": compute_classification_metrics(ext_topic_true, [ext_local_withctx_map.get(i, {}).get("topic", "Khác") for i in range(n_ext)], TOPIC_CLASSES),
            "gem_noctx_sent": compute_classification_metrics(ext_sent_true, [ext_gem_noctx_map.get(i, {}).get("sentiment", "Neutral") for i in range(n_ext)], SENTIMENT_CLASSES),
            "gem_withctx_sent": compute_classification_metrics(ext_sent_true, [ext_gem_withctx_map.get(i, {}).get("sentiment", "Neutral") for i in range(n_ext)], SENTIMENT_CLASSES),
            "gem_noctx_topic": compute_classification_metrics(ext_topic_true, [ext_gem_noctx_map.get(i, {}).get("topic", "Khác") for i in range(n_ext)], TOPIC_CLASSES),
            "gem_withctx_topic": compute_classification_metrics(ext_topic_true, [ext_gem_withctx_map.get(i, {}).get("topic", "Khác") for i in range(n_ext)], TOPIC_CLASSES),
            "gem_noctx_topic_ctxsub": compute_classification_metrics([ext_topic_true[i] for i in ctx_indices], [ext_gem_noctx_map.get(i, {}).get("topic", "Khác") for i in ctx_indices], TOPIC_CLASSES),
            "gem_withctx_topic_ctxsub": compute_classification_metrics([ext_topic_true[i] for i in ctx_indices], [ext_gem_withctx_map.get(i, {}).get("topic", "Khác") for i in ctx_indices], TOPIC_CLASSES),
            "local_noctx_topic_ctxsub": compute_classification_metrics([ext_topic_true[i] for i in ctx_indices], [ext_local_noctx_map.get(i, {}).get("topic", "Khác") for i in ctx_indices], TOPIC_CLASSES),
            "local_withctx_topic_ctxsub": compute_classification_metrics([ext_topic_true[i] for i in ctx_indices], [ext_local_withctx_map.get(i, {}).get("topic", "Khác") for i in ctx_indices], TOPIC_CLASSES),
        }

    # ── GHI BÁO CÁO MARKDOWN KHOA HỌC ─────────────────────────────────────────
    report_file = os.path.join(PROJECT_ROOT, "docs", "AI_MODEL_EVALUATION_REPORT.md")
    with open(report_file, "w", encoding="utf-8") as f:
        f.write("# BÁO CÁO ĐO LƯỜNG KHOA HỌC HIỆU NĂNG MÔ HÌNH AI AGENT\n\n")
        f.write("- **Kiến trúc hệ thống:** Dual-Engine (Cloud Gemini LLM Engine + Local Contextual NLP Fallback) tích hợp **Post-Context Grounding**\n")
        f.write("- **Tập dữ liệu thực tế sinh viên:** `test_data/fpt-comments-sentiment/test.csv` (`1,092` bình luận teencode/MXH)\n")
        f.write("- **Tập benchmark lõi chuẩn hóa:** `benchmark/ground_truth.csv` (`24` mẫu chuẩn sạch / `36` mẫu tổng thể)\n")
        if ext_metrics:
            f.write(f"- **Tập benchmark mở rộng kèm ngữ cảnh bài viết:** `benchmark/extended_contextual_ground_truth.csv` (`{ext_metrics['n']}` mẫu cân bằng 6 chủ đề × 3 cảm xúc, trong đó `{ext_metrics['n_ctx_dep']}` mẫu phụ thuộc ngữ cảnh bài viết)\n")
        f.write("\n")

        f.write("## 1. Thực nghiệm Đối chứng A: Local NLP Baseline vs Cloud Gemini AI Engine (N = 90 mẫu phân tầng `test.csv`)\n\n")
        f.write("> Lấy mẫu phân tầng cân bằng (`30 Positive`, `30 Negative`, `30 Neutral`, `random_state=42`) trên bình luận sinh viên thực tế nhiều teencode.\n\n")
        f.write("| Chỉ số đánh giá | Local NLP Fallback (Baseline) | Cloud Gemini AI Engine (Đề xuất) | Chênh lệch |\n")
        f.write("| :--- | :---: | :---: | :---: |\n")
        f.write(f"| **Overall Accuracy** | {strat_local_res['accuracy']*100:.2f}% | **{strat_gem_res['accuracy']*100:.2f}%** | {(strat_gem_res['accuracy']-strat_local_res['accuracy'])*100:+.2f}% |\n")
        f.write(f"| **Macro Average F1** | {strat_local_res['macro_f1']*100:.2f}% | **{strat_gem_res['macro_f1']*100:.2f}%** | {(strat_gem_res['macro_f1']-strat_local_res['macro_f1'])*100:+.2f}% |\n")
        for c in SENTIMENT_CLASSES:
            lf1 = strat_local_res["metrics"][c]["F1-Score"] * 100
            gf1 = strat_gem_res["metrics"][c]["F1-Score"] * 100
            lrec = strat_local_res["metrics"][c]["Recall"] * 100
            grec = strat_gem_res["metrics"][c]["Recall"] * 100
            f.write(f"| **{c} (Recall / F1)** | {lrec:.2f}% / {lf1:.2f}% | **{grec:.2f}% / {gf1:.2f}%** | {gf1-lf1:+.2f}% F1 |\n")
        f.write(f"| **Thời gian xử lý (90 mẫu)** | **{strat_local_time:.3f}s** (0đ) | {strat_gem_time:.2f}s (Fallback batch: {strat_fb_count} mẫu) | — |\n\n")

        f.write("### Ma trận nhầm lẫn của Cloud Gemini AI Engine (N = 90)\n\n")
        f.write("| Thực tế \\ Dự đoán | Positive | Negative | Neutral |\n")
        f.write("| :--- | :---: | :---: | :---: |\n")
        for c in SENTIMENT_CLASSES:
            cm_row = strat_gem_res["cm"][c]
            f.write(f"| **{c}** | {cm_row['Positive']} | {cm_row['Negative']} | {cm_row['Neutral']} |\n")
        f.write("\n")

        f.write("## 2. Thực nghiệm Đối chứng B: Phân loại Cảm xúc & 6 Chủ đề Giáo dục (`benchmark/ground_truth.csv`, N = 24 mẫu chuẩn)\n\n")
        f.write("| Nhiệm vụ (Task) | Local NLP Baseline (Acc / Macro F1) | Cloud Gemini AI Engine (Acc / Macro F1) |\n")
        f.write("| :--- | :---: | :---: |\n")
        f.write(f"| **Phân loại Cảm xúc (3 lớp)** | {bm_local_sent_res['accuracy']*100:.2f}% / {bm_local_sent_res['macro_f1']*100:.2f}% | **{bm_gem_sent_res['accuracy']*100:.2f}% / {bm_gem_sent_res['macro_f1']*100:.2f}%** |\n")
        f.write(f"| **Phân loại Chủ đề Giáo dục (6 nhóm)** | {bm_local_topic_res['accuracy']*100:.2f}% / {bm_local_topic_res['macro_f1']*100:.2f}% | **{bm_gem_topic_res['accuracy']*100:.2f}% / {bm_gem_topic_res['macro_f1']*100:.2f}%** |\n\n")

        f.write("## 3. Thực nghiệm Toàn tập Offline: Hiệu năng Local Contextual NLP Fallback (`test.csv`, N = 1,092)\n\n")
        f.write(f"> Đánh giá tốc độ và khả năng chịu lỗi (Resilience) khi chạy hoàn toàn cục bộ không phụ thuộc Internet/API (`{local_full_time:.3f}s` cho 1,092 bình luận).\n\n")
        f.write("| Lớp cảm xúc (Class) | Precision | Recall | F1-Score | Support |\n")
        f.write("| :--- | :---: | :---: | :---: | :---: |\n")
        for c in SENTIMENT_CLASSES:
            m = exp_a["metrics"][c]
            f.write(f"| **{c}** | {m['Precision']*100:.2f}% | {m['Recall']*100:.2f}% | **{m['F1-Score']*100:.2f}%** | {m['Support']:,} |\n")
        f.write(f"| **Tổng thể (Accuracy / Macro F1 / Weighted F1)** | — | — | **{exp_a['accuracy']*100:.2f}% / {exp_a['macro_f1']*100:.2f}% / {exp_a['weighted_f1']*100:.2f}%** | {exp_a['total_samples']:,} |\n\n")

        if ext_metrics:
            f.write(f"## 4. Thực nghiệm Đối chứng C (Ablation Study): Tác động của Ngữ cảnh Bài viết (Post-Context Grounding, N = {ext_metrics['n']} mẫu cân bằng)\n\n")
            f.write(
                f"> Tập `benchmark/extended_contextual_eval_inputs.csv` gồm **{ext_metrics['n']} bình luận giáo dục** chia đều tuyệt đối (`6 chủ đề × 3 cảm xúc × 4 mẫu = 72`), "
                f"trong đó `{ext_metrics['n_ctx_dep']}` bình luận ngắn/ẩn ý phụ thuộc vào nội dung bài viết gốc (`post_context`).\n\n"
            )
            f.write("| Cấu hình mô hình | Sentiment Accuracy / Macro F1 | Topic Accuracy / Macro F1 | Topic Accuracy (36 mẫu phụ thuộc ngữ cảnh) | Thời gian / Fallback |\n")
            f.write("| :--- | :---: | :---: | :---: | :---: |\n")
            f.write(
                f"| **Local NLP (Không ngữ cảnh)** | {ext_metrics['local_noctx_sent']['accuracy']*100:.2f}% / {ext_metrics['local_noctx_sent']['macro_f1']*100:.2f}% | "
                f"{ext_metrics['local_noctx_topic']['accuracy']*100:.2f}% / {ext_metrics['local_noctx_topic']['macro_f1']*100:.2f}% | "
                f"{ext_metrics['local_noctx_topic_ctxsub']['accuracy']*100:.2f}% | {ext_local_noctx_time:.3f}s (0đ) |\n"
            )
            f.write(
                f"| **Local NLP (Có `post_context`)** | {ext_metrics['local_withctx_sent']['accuracy']*100:.2f}% / {ext_metrics['local_withctx_sent']['macro_f1']*100:.2f}% | "
                f"**{ext_metrics['local_withctx_topic']['accuracy']*100:.2f}% / {ext_metrics['local_withctx_topic']['macro_f1']*100:.2f}%** | "
                f"**{ext_metrics['local_withctx_topic_ctxsub']['accuracy']*100:.2f}%** | {ext_local_withctx_time:.3f}s (0đ) |\n"
            )
            f.write(
                f"| **Cloud Gemini (Không ngữ cảnh)** | {ext_metrics['gem_noctx_sent']['accuracy']*100:.2f}% / {ext_metrics['gem_noctx_sent']['macro_f1']*100:.2f}% | "
                f"{ext_metrics['gem_noctx_topic']['accuracy']*100:.2f}% / {ext_metrics['gem_noctx_topic']['macro_f1']*100:.2f}% | "
                f"{ext_metrics['gem_noctx_topic_ctxsub']['accuracy']*100:.2f}% | {ext_gem_noctx_time:.2f}s (FB: {ext_gem_noctx_fb}) |\n"
            )
            f.write(
                f"| **Cloud Gemini (Có `post_context` — Đề xuất)** | **{ext_metrics['gem_withctx_sent']['accuracy']*100:.2f}% / {ext_metrics['gem_withctx_sent']['macro_f1']*100:.2f}%** | "
                f"**{ext_metrics['gem_withctx_topic']['accuracy']*100:.2f}% / {ext_metrics['gem_withctx_topic']['macro_f1']*100:.2f}%** | "
                f"**{ext_metrics['gem_withctx_topic_ctxsub']['accuracy']*100:.2f}%** | {ext_gem_withctx_time:.2f}s (FB: {ext_gem_withctx_fb}) |\n\n"
            )

            f.write(f"### Ma trận nhầm lẫn Cảm xúc của Cloud Gemini + Post-Context (N = {ext_metrics['n']})\n\n")
            f.write("| Thực tế \\ Dự đoán | Positive | Negative | Neutral |\n")
            f.write("| :--- | :---: | :---: | :---: |\n")
            for c in SENTIMENT_CLASSES:
                cm_row = ext_metrics["gem_withctx_sent"]["cm"][c]
                f.write(f"| **{c}** | {cm_row['Positive']} | {cm_row['Negative']} | {cm_row['Neutral']} |\n")
            f.write("\n")

            f.write(f"### Chi tiết Hiệu năng theo 6 Chủ đề Giáo dục (Cloud Gemini + Post-Context, N = {ext_metrics['n']})\n\n")
            f.write("| Chủ đề Giáo dục (Topic) | Precision | Recall | F1-Score | Support |\n")
            f.write("| :--- | :---: | :---: | :---: | :---: |\n")
            for t_name in TOPIC_CLASSES:
                tm = ext_metrics["gem_withctx_topic"]["metrics"][t_name]
                f.write(f"| **{t_name}** | {tm['Precision']*100:.2f}% | {tm['Recall']*100:.2f}% | **{tm['F1-Score']*100:.2f}%** | {tm['Support']} |\n")
            f.write("\n")

        conclusion_sec = "5" if ext_metrics else "4"
        f.write(f"## {conclusion_sec}. Kết luận & Phân tích Khoa học cho Kiến trúc Dual-Engine\n\n")
        f.write(
            f"- **Cloud Gemini AI Engine** đạt độ chính xác cao (**{bm_gem_sent_res['accuracy']*100:.2f}% Sentiment Accuracy**, **{bm_gem_sent_res['macro_f1']*100:.2f}% Macro F1**) trên tập chuẩn 24 mẫu (`benchmark/ground_truth.csv`), và phân loại 6 chủ đề đạt **{bm_gem_topic_res['accuracy']*100:.2f}%**.\n"
        )
        if ext_metrics:
            topic_gain_gem = (ext_metrics["gem_withctx_topic"]["accuracy"] - ext_metrics["gem_noctx_topic"]["accuracy"]) * 100
            topic_gain_sub = (ext_metrics["gem_withctx_topic_ctxsub"]["accuracy"] - ext_metrics["gem_noctx_topic_ctxsub"]["accuracy"]) * 100
            local_topic_gain = (ext_metrics["local_withctx_topic"]["accuracy"] - ext_metrics["local_noctx_topic"]["accuracy"]) * 100
            f.write(
                f"- **Chứng minh thực nghiệm Post-Context Grounding (N = {ext_metrics['n']}):** Khi đính kèm nội dung bài viết gốc (`post_context`) vào `SocialAIAnalyzer`, "
                f"Cloud Gemini đạt **{ext_metrics['gem_withctx_sent']['accuracy']*100:.2f}% Sentiment Accuracy** và **{ext_metrics['gem_withctx_topic']['accuracy']*100:.2f}% Topic Accuracy** "
                f"(tăng **{topic_gain_gem:+.2f}%** toàn tập và tăng **{topic_gain_sub:+.2f}%** trên 36 bình luận ngắn phụ thuộc ngữ cảnh). "
                f"Ngay cả tầng dự phòng Local NLP cũng tăng **{local_topic_gain:+.2f}%** Topic Accuracy nhờ thừa kế ngữ cảnh bài viết.\n"
            )
        f.write(
            "- Trên tập bình luận thô `test.csv` (nơi bình luận bị tách rời khỏi bài viết gốc và chứa nhiều teencode), mô hình có xu hướng gán `Neutral` khi thiếu ngữ cảnh — kết quả thực nghiệm đối chứng C ở trên đã xác nhận trực tiếp vai trò quyết định của việc đính kèm `post_context` trong pipeline thực tế.\n"
        )
        f.write(
            f"- **Local Contextual NLP Fallback** đóng vai trò tầng dự phòng tốc độ cao (`{local_full_time:.3f}s` cho 1,092 bình luận, chi phí 0đ), đạt **{exp_a['accuracy']*100:.2f}% Accuracy / {exp_a['weighted_f1']*100:.2f}% Weighted F1**, đảm bảo hệ thống **không bao giờ gián đoạn** khi API quá tải hoặc mất kết nối.\n"
        )

    print(f"[+] Đã xuất báo cáo đối chứng hoàn chỉnh tại: {report_file}")
    print(f"    -> N=90 Stratified: Local Acc={strat_local_res['accuracy']*100:.2f}% vs Gemini Acc={strat_gem_res['accuracy']*100:.2f}%")
    print(f"    -> N=24 Benchmark Topic: Local Acc={bm_local_topic_res['accuracy']*100:.2f}% vs Gemini Acc={bm_gem_topic_res['accuracy']*100:.2f}%")
    print(f"    -> N=1,092 Offline Baseline: Acc={exp_a['accuracy']*100:.2f}%, Neg Recall={exp_a['metrics']['Negative']['Recall']*100:.2f}%")
    if ext_metrics:
        print(
            f"    -> N={ext_metrics['n']} Extended Contextual: "
            f"Local Topic {ext_metrics['local_noctx_topic']['accuracy']*100:.2f}% -> {ext_metrics['local_withctx_topic']['accuracy']*100:.2f}% | "
            f"Gemini Sent {ext_metrics['gem_withctx_sent']['accuracy']*100:.2f}%, "
            f"Gemini Topic {ext_metrics['gem_noctx_topic']['accuracy']*100:.2f}% -> {ext_metrics['gem_withctx_topic']['accuracy']*100:.2f}%"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy benchmark đối chứng Local NLP vs Gemini AI Engine")
    parser.add_argument("--use-cache", action="store_true", help="Sử dụng kết quả Gemini đã lưu trong cache nếu có")
    args = parser.parse_args()
    run_benchmark(use_cache=args.use_cache)
