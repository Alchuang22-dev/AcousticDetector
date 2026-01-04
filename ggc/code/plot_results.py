import matplotlib.pyplot as plt
import os
import numpy as np

# ================= 配置区 =================
# 格式: (真实距离(float), 原始数据文件路径(str), 横轴显示的名称(str))
# 注意：请确保文件路径指向的是包含测试数据的原始文件，而不是 statistic 文件
'''
FILES_TO_PLOT = [
    (0.5, "results/test_results_20251230_203942.txt", "0.5m"),
    (1.0, "results/test_results_20251230_204038.txt", "1.0m"),
    (2.0, "results/test_results_20251230_204114.txt", "2.0m"),
    (4.0, "results/test_results_20260103_173726.txt", "4.0m"),
    (7.0, "results/test_results_20251230_204343.txt", "7.0m"),
]
'''

'''
FILES_TO_PLOT = [
    (3.0, "results/test_results_20251230_214903.txt", "silence"),
    (3.0, "results/test_results_20251230_215018.txt", "human voice"),
    (3.0, "results/test_results_20251230_215141.txt", "noisy music"),
]
'''


FILES_TO_PLOT = [
    (3.0, "results/test_results_20251230_214903.txt", "without barrier"),
    (3.0, "results/test_results_20260103_174316.txt", "human body"),
    (3.0, "results/test_results_20260103_174228.txt", "book"),
]

# =========================================

def process_raw_data(real_distance, filepath):
    """
    读取原始数据，剔除误差超过 20% 的点，计算绝对误差的均值和方差
    """
    raw_measurements = []
    
    # 1. 读取文件
    if not os.path.exists(filepath):
        print(f"[Error] 文件不存在: {filepath}")
        return 0.0, 0.0, 0, 0

    try:
        with open(filepath, 'r') as f:
            lines = f.readlines()
            for line in lines:
                line = line.strip()
                if line:
                    try:
                        val = float(line)
                        raw_measurements.append(val)
                    except ValueError:
                        continue
    except Exception as e:
        print(f"[Error] 读取文件出错 {filepath}: {e}")
        return 0.0, 0.0, 0, 0

    total_count = len(raw_measurements)
    if total_count == 0:
        return 0.0, 0.0, 0, 0

    # 2. 筛选数据 (Filter)
    # 规则：误差 > 真实距离的 20% 则剔除
    threshold = real_distance * 0.20
    valid_absolute_errors = []

    for meas in raw_measurements:
        abs_err = abs(meas - real_distance)
        if abs_err <= threshold:
            valid_absolute_errors.append(abs_err)
    
    valid_count = len(valid_absolute_errors)

    # 3. 计算统计量
    if valid_count == 0:
        print(f"[{filepath}] 所有数据均被剔除 (误差全部 > 10%)")
        return 0.0, 0.0, 0, total_count

    # 计算绝对误差的均值
    mean_val = np.mean(valid_absolute_errors)
    # 计算绝对误差的方差
    var_val = np.var(valid_absolute_errors)

    return mean_val, var_val, valid_count, total_count

def main():
    if not FILES_TO_PLOT:
        print("请在 FILES_TO_PLOT 中配置需要分析的文件。")
        return

    labels = []
    means = []
    vars = []

    print(f"{'Label':<10} | {'Real(m)':<8} | {'Mean Err':<10} | {'Var Err':<10} | {'Valid/Total'}")
    print("-" * 65)

    for real_dist, filepath, label in FILES_TO_PLOT:
        m, v, valid_n, total_n = process_raw_data(real_dist, filepath)
        
        labels.append(label)
        means.append(m)
        vars.append(v)
        
        print(f"{label:<10} | {real_dist:<8.2f} | {m:<10.4f} | {v:<10.6f} | {valid_n}/{total_n}")

    # ================= 绘图逻辑 =================
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))

    # 1. 均值图 (Mean Absolute Error)
    bars1 = ax1.bar(labels, means, color='skyblue', edgecolor='black', alpha=0.8)
    ax1.set_title("Mean Absolute Error")
    ax1.set_xlabel("Test Case")
    ax1.set_ylabel("Error (m)")
    ax1.grid(axis='y', linestyle='--', alpha=0.5)
    
    # 在柱状图上方显示数值
    for bar in bars1:
        height = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2., height,
                 f'{height:.3f}', ha='center', va='bottom', fontsize=9)

    # 2. 方差图 (Variance of Absolute Error)
    bars2 = ax2.bar(labels, vars, color='salmon', edgecolor='black', alpha=0.8)
    ax2.set_title("Variance of Absolute Error")
    ax2.set_xlabel("Test Case")
    ax2.set_ylabel("Variance (m^2)")
    ax2.grid(axis='y', linestyle='--', alpha=0.5)

    # 在柱状图上方显示数值
    for bar in bars2:
        height = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2., height,
                 f'{height:.5f}', ha='center', va='bottom', fontsize=9)

    plt.tight_layout()
    plt.show()

if __name__ == "__main__":
    main()