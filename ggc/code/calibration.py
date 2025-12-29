# calibration.py
import numpy as np
import json
import os
import config
from sklearn.linear_model import LinearRegression
import matplotlib.pyplot as plt

def run_calibration():
    print("=== 自动距离校准工具 ===")
    
    # 1. 读取原始数据文件
    if not os.path.exists(config.CALIBRATION_RAW_FILE):
        print(f"错误: 找不到原始数据文件 {config.CALIBRATION_RAW_FILE}")
        print("请先在 Target App 中运行 'Calibration' 模式收集数据。")
        return

    try:
        with open(config.CALIBRATION_RAW_FILE, 'r') as f:
            raw_data = json.load(f)
    except Exception as e:
        print(f"读取文件失败: {e}")
        return

    if len(raw_data) < 2:
        print(f"数据点不足 (当前 {len(raw_data)} 组)，至少需要 2 组不同距离的数据才能拟合。")
        return

    print(f"成功加载 {len(raw_data)} 组数据:")
    
    real_dists = []
    measured_dists = []
    
    for entry in raw_data:
        r = entry['real']
        m = entry['measured']
        real_dists.append(r)
        measured_dists.append(m)
        print(f"  - Real: {r:.3f}m, Measured: {m:.3f}m ({entry.get('timestamp', '')})")

    # 2. 准备拟合数据
    X = np.array(measured_dists).reshape(-1, 1) # 测量值
    y = np.array(real_dists)                    # 真实值

    # 3. 线性回归
    model = LinearRegression()
    model.fit(X, y)

    slope = model.coef_[0]
    intercept = model.intercept_

    print("\n=== 校准结果 ===")
    print(f"拟合公式: Real = {slope:.5f} * Measured + {intercept:.5f}")
    
    # 4. 保存最终参数
    data = {
        "slope": slope,
        "intercept": intercept,
        "updated_at": str(np.datetime64('now'))
    }
    
    with open(config.CALIBRATION_FILE, 'w') as f:
        json.dump(data, f, indent=4)
    
    print(f"校准参数已保存至 {config.CALIBRATION_FILE}")
    print("注意: 请确保 Anchor 端能读取到此文件 (如果 Anchor 在另一台电脑，请复制过去)。")

    # 5. 画图验证
    plt.figure(figsize=(8, 5))
    plt.scatter(measured_dists, real_dists, color='blue', label='Raw Data Points')
    
    # 画拟合线
    x_range = np.linspace(min(measured_dists)*0.9, max(measured_dists)*1.1, 100).reshape(-1, 1)
    y_pred = model.predict(x_range)
    plt.plot(x_range, y_pred, color='red', linestyle='--', label=f'Fit: y={slope:.3f}x+{intercept:.3f}')
    
    plt.xlabel('Measured Distance (m)')
    plt.ylabel('Real Distance (m)')
    plt.title('Calibration Curve')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.show()

if __name__ == "__main__":
    run_calibration()