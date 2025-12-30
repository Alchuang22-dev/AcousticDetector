# calibration.py
import numpy as np
import json
import os
import config
import matplotlib.pyplot as plt

def run_calibration():
    print("=== 自动距离校准工具 (二次拟合) ===")
    
    if not os.path.exists(config.CALIBRATION_RAW_FILE):
        print(f"错误: 找不到原始数据文件 {config.CALIBRATION_RAW_FILE}")
        return

    try:
        with open(config.CALIBRATION_RAW_FILE, 'r') as f:
            raw_data = json.load(f)
    except Exception as e:
        print(f"读取文件失败: {e}")
        return

    if len(raw_data) < 3:
        print(f"数据点不足 (当前 {len(raw_data)} 组)，二次拟合至少需要 3 组不同距离的数据。")
        return

    print(f"成功加载 {len(raw_data)} 组数据:")
    
    real_dists = []
    measured_dists = []
    
    for entry in raw_data:
        r = entry['real']
        m = entry['measured']
        real_dists.append(r)
        measured_dists.append(m)
        print(f"  - Real: {r:.3f}m, Measured: {m:.3f}m")

    # 2. 准备拟合数据
    x = np.array(measured_dists) # 测量值
    y = np.array(real_dists)     # 真实值

    # 3. 二次多项式拟合 (degree=2)
    # Returns coefficients [A, B, C] for Ax^2 + Bx + C
    coeffs = np.polyfit(x, y, 2)
    A, B, C = coeffs

    print("\n=== 校准结果 ===")
    print(f"拟合公式: Real = {A:.5f} * Measured^2 + {B:.5f} * Measured + {C:.5f}")
    
    # 4. 保存最终参数
    data = {
        "coeff_a": A,
        "coeff_b": B,
        "coeff_c": C,
        "updated_at": str(np.datetime64('now'))
    }
    
    with open(config.CALIBRATION_FILE, 'w') as f:
        json.dump(data, f, indent=4)
    
    print(f"校准参数已保存至 {config.CALIBRATION_FILE}")

    # 5. 画图验证
    plt.figure(figsize=(8, 5))
    plt.scatter(x, y, color='blue', label='Raw Data Points')
    
    # 画拟合曲线
    # 生成平滑的 x 轴点用于画线
    x_range = np.linspace(min(x)*0.9, max(x)*1.1, 100)
    # 计算对应的 y 值
    y_pred = A * (x_range**2) + B * x_range + C
    
    plt.plot(x_range, y_pred, color='red', linestyle='--', label=f'Fit: y={A:.2f}x²+{B:.2f}x+{C:.2f}')
    
    plt.xlabel('Measured Distance (m)')
    plt.ylabel('Real Distance (m)')
    plt.title('Quadratic Calibration Curve')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.show()

if __name__ == "__main__":
    run_calibration()