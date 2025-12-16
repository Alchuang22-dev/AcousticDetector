# experiments/analysis.py
"""
读取 data/measurements.csv，按场景过滤绘制直方图/均值方差
python experiments/analysis.py --csv data/measurements.csv --tag distance_2m
"""
import argparse
import pandas as pd
import matplotlib.pyplot as plt


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, required=True)
    parser.add_argument("--tag", type=str, default=None)
    args = parser.parse_args()

    df = pd.read_csv(args.csv)
    if args.tag:
        df = df[df["notes"] == args.tag]
    if df.empty:
        print("无数据")
        return

    df["distance_m"] = df["distance_m"].astype(float)
    mean = df["distance_m"].mean()
    var = df["distance_m"].var()
    print(f"样本数={len(df)}, mean={mean:.3f}m, var={var:.4f}")

    plt.figure(figsize=(6, 4))
    plt.hist(df["distance_m"], bins=8, alpha=0.7, color="#2b8cbe")
    plt.title(f"Distribution (mean={mean:.2f}, var={var:.3f})")
    plt.xlabel("Measured distance (m)")
    plt.ylabel("Count")
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    main()