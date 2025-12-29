# plot_results.py
import matplotlib.pyplot as plt
import os
import re

# ================= 配置区 =================
# 在这里定义你要画的文件列表
# 格式: (文件路径, 横轴显示的名称)
FILES_TO_PLOT = [
    # 示例 (请替换为你实际生成的 statistic 文件路径)
    # ("results/test_results_20251229_100100_statistic.txt", "1.0m"),
    # ("results/test_results_20251229_100200_statistic.txt", "2.0m"),
    # ("results/test_results_20251229_100300_statistic.txt", "3.0m"),
]
# =========================================

def parse_statistic_file(filepath):
    """解析 statistic txt 文件，提取均值和方差"""
    mean_val = 0.0
    var_val = 0.0
    
    try:
        with open(filepath, 'r') as f:
            lines = f.readlines()
            for line in lines:
                if "Mean Absolute Error" in line:
                    # 提取冒号后面的数字
                    mean_val = float(line.split(":")[1].strip())
                elif "Variance of Absolute Error" in line:
                    var_val = float(line.split(":")[1].strip())
        return mean_val, var_val
    except Exception as e:
        print(f"Error reading {filepath}: {e}")
        return 0.0, 0.0

def main():
    # 如果列表为空，自动扫描 results 文件夹下的所有 statistic 文件
    file_list = FILES_TO_PLOT
    if not file_list:
        print("未在代码中指定文件，正在扫描 results 文件夹...")
        if os.path.exists("results"):
            for f in os.listdir("results"):
                if f.endswith("_statistic.txt"):
                    # 简单地用文件名作为标签
                    file_list.append((os.path.join("results", f), f[:15])) 
        else:
            print("找不到 results 文件夹。")
            return

    if not file_list:
        print("没有找到任何文件。")
        return

    labels = []
    means = []
    vars = []

    print(f"正在处理 {len(file_list)} 个文件...")

    for filepath, label in file_list:
        m, v = parse_statistic_file(filepath)
        labels.append(label)
        means.append(m)
        vars.append(v)
        print(f"{label}: Mean={m:.4f}, Var={v:.6f}")

    # 画图
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))

    # 均值图
    ax1.bar(labels, means, color='skyblue', edgecolor='black')
    ax1.set_title("Mean Absolute Error")
    ax1.set_xlabel("Test Case")
    ax1.set_ylabel("Error (m)")
    ax1.grid(axis='y', linestyle='--', alpha=0.7)

    # 方差图
    ax2.bar(labels, vars, color='salmon', edgecolor='black')
    ax2.set_title("Variance of Absolute Error")
    ax2.set_xlabel("Test Case")
    ax2.set_ylabel("Variance (m^2)")
    ax2.grid(axis='y', linestyle='--', alpha=0.7)

    plt.tight_layout()
    plt.show()

if __name__ == "__main__":
    main()