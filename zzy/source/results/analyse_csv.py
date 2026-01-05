import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import sys
import os

def plot_histogram(csv_file):
    # 1. 读取数据
    try:
        df = pd.read_csv(csv_file)
    except Exception as e:
        print(f"Error reading file: {e}")
        return

    # 检查列名是否符合预期
    required_cols = ['Raw(cm)', 'Filtered(cm)']
    if not all(col in df.columns for col in required_cols):
        print(f"CSV format error. Expected columns: {required_cols}")
        print(f"Found columns: {df.columns}")
        return

    # 2. 计算统计量
    raw_mean = df['Raw(cm)'].mean()
    raw_std = df['Raw(cm)'].std()
    filt_mean = df['Filtered(cm)'].mean()
    filt_std = df['Filtered(cm)'].std()

    print(f"--- Statistics ---")
    print(f"Raw      : Mean={raw_mean:.2f}cm, Std={raw_std:.2f}cm")
    print(f"Filtered : Mean={filt_mean:.2f}cm, Std={filt_std:.2f}cm")

    # 3. 绘制直方图
    plt.figure(figsize=(12, 6))

    # 使用 Freedman-Diaconis 规则或是简单的固定数量
    bins = 50

    # 绘制 Raw 数据的直方图 (灰色，透明)
    plt.hist(df['Raw(cm)'], bins=bins, alpha=0.5, color='gray', 
             label=f'Raw (Std={raw_std:.2f}cm)', edgecolor='black', linewidth=0.5)

    # 绘制 Filtered 数据的直方图 (绿色，透明)
    plt.hist(df['Filtered(cm)'], bins=bins, alpha=0.7, color='#69f0ae', 
             label=f'Filtered (Std={filt_std:.2f}cm)', edgecolor='black', linewidth=0.5)

    # 添加辅助线 (均值)
    plt.axvline(filt_mean, color='red', linestyle='dashed', linewidth=1.5, label=f'Mean ({filt_mean:.2f}cm)')

    # 图表装饰
    plt.title(f'Distance Distribution Analysis: {os.path.basename(csv_file)}', fontsize=14)
    plt.xlabel('Distance (cm)', fontsize=12)
    plt.ylabel('Frequency (Count)', fontsize=12)
    plt.legend()
    plt.grid(axis='y', alpha=0.3)
    
    # 显示统计文本框
    textstr = '\n'.join((
        f'Raw Std: {raw_std:.2f} cm',
        f'Filt Std: {filt_std:.2f} cm',
        f'Samples: {len(df)}'
    ))
    props = dict(boxstyle='round', facecolor='wheat', alpha=0.5)
    plt.gca().text(0.05, 0.95, textstr, transform=plt.gca().transAxes, fontsize=10,
                   verticalalignment='top', bbox=props)

    plt.tight_layout()
    plt.show()

if __name__ == "__main__":
    # 使用方法: python analyse_csv.py <文件名>
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
    else:
        files = [f for f in os.listdir('.') if f.startswith('ranging_data_') and f.endswith('.csv')]
        if files:
            file_path = max(files, key=os.path.getctime)
            print(f"Auto-selected latest file: {file_path}")
        else:
            print("No CSV file found. Please provide a file path.")
            print("Usage: python analyze_csv.py <filename.csv>")
            sys.exit(1)

    plot_histogram(file_path)