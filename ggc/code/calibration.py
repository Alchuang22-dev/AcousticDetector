# calibration.py
import numpy as np
import json
import os
import config
import matplotlib.pyplot as plt

def run_calibration():
    print("=== 自动距离校准工具 (二次拟合) ===")
    
    if not os.path.exists(config.CALIBRATION_RAW_FILE):
        print(f"错误: 找不到 {config.CALIBRATION_RAW_FILE}")
        return

    try:
        with open(config.CALIBRATION_RAW_FILE, 'r') as f:
            raw_data = json.load(f)
    except Exception as e:
        print(f"读取失败: {e}")
        return

    if len(raw_data) < 3:
        print(f"数据点不足 ({len(raw_data)} 组)，二次拟合至少需要 3 组不同距离的数据。")
        return

    real_dists = []
    measured_dists = []
    
    for entry in raw_data:
        real_dists.append(entry['real'])
        measured_dists.append(entry['measured'])

    # 1. 准备数据
    x = np.array(measured_dists) # 测量值
    y = np.array(real_dists)     # 真实值

    # 2. 二次多项式拟合: y = Ax^2 + Bx + C
    coeffs = np.polyfit(x, y, 2)
    A, B, C = coeffs
    
    print("\n=== 校准结果 ===")
    print(f"拟合公式: Real = {A:.6f} * Meas^2 + {B:.6f} * Meas + {C:.6f}")
    
    # 3. 保存参数
    data = {
        "A": A,
        "B": B,
        "C": C,
        "updated_at": str(np.datetime64('now'))
    }
    
    with open(config.CALIBRATION_FILE, 'w') as f:
        json.dump(data, f, indent=4)
    print(f"参数已保存至 {config.CALIBRATION_FILE}")

    # 4. 绘图
    plt.figure(figsize=(8, 5))
    plt.scatter(x, y, color='blue', label='Raw Data')
    
    x_range = np.linspace(min(x)*0.9, max(x)*1.1, 100)
    y_pred = A * x_range**2 + B * x_range + C
    
    plt.plot(x_range, y_pred, color='red', linestyle='--', label='Quadratic Fit')
    plt.xlabel('Measured Distance (m)')
    plt.ylabel('Real Distance (m)')
    plt.title('Quadratic Calibration Curve')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.show()

if __name__ == "__main__":
    run_calibration()