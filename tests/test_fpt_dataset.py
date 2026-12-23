
from pathlib import Path
import pandas as pd

DATASET_PATH = (
    Path(__file__).resolve().parents[1]
    / "test_data"
    / "fpt-comments-sentiment"
    / "test.csv"
)

def main():
    if not DATASET_PATH.exists():
        raise FileNotFoundError(
            f"Không tìm thấy dataset: {DATASET_PATH}"
        )

    df = pd.read_csv(DATASET_PATH)

    required_columns = {
        "Text",
        "Sentiment",
        "Classification",
    }

    missing = required_columns - set(df.columns)
    if missing:
        raise ValueError(
            f"Dataset thiếu cột: {sorted(missing)}"
        )

    print("=== KIỂM TRA DATASET ===")
    print(f"Số bản ghi: {len(df)}")
    print(f"Cột dữ liệu: {list(df.columns)}")
    print(f"Bình luận trống: {df['Text'].isna().sum()}")
    print("\nPhân bố nhãn cảm xúc:")
    print(df["Sentiment"].value_counts().sort_index())
    print("\nPhân bố chủ đề:")
    print(df["Classification"].value_counts().sort_index())

    print("\n=== 5 BÌNH LUẬN MẪU ===")
    print(df.head(5).to_string(index=False))

if __name__ == "__main__":
    main()
