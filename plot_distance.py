import argparse
import re
import matplotlib.pyplot as plt
import os

def parse_log_file(file_path, skip_n):
    rounds = []
    raw_distances = []
    filtered_distances = []

    with open(file_path, 'r') as f:
        lines = f.readlines()

    round_counter = 0

    for line in lines:
        if "[Anchor] Round" in line and "done, distance=" in line:
            round_counter += 1
            continue

        if "[Solver] Raw=" in line:
            if round_counter <= skip_n:
                continue  # 忽略前 n 轮

            match = re.search(r"Raw=([0-9.]+)m -> Filtered=([0-9.]+)m", line)
            if match:
                raw_val = float(match.group(1))
                filtered_val = float(match.group(2))
                rounds.append(round_counter)
                raw_distances.append(raw_val)
                filtered_distances.append(filtered_val)

    return rounds, raw_distances, filtered_distances

def plot_and_save(rounds, raw_distances, filtered_distances, output_dir):
    # Plot Raw Distance
    plt.figure(figsize=(10, 5))
    plt.plot(rounds, raw_distances, label='Raw Distance', marker='o', markersize=3, linewidth=1)
    plt.title("Raw Distance per Round")
    plt.xlabel("Round")
    plt.ylabel("Distance (m)")
    plt.grid(True)
    plt.tight_layout()
    raw_path = os.path.join(output_dir, "pics/raw_distance.png")
    plt.savefig(raw_path)
    plt.close()

    # Plot Filtered Distance
    plt.figure(figsize=(10, 5))
    plt.plot(rounds, filtered_distances, label='Filtered Distance', color='orange', marker='o', markersize=3, linewidth=1)
    plt.title("Filtered Distance per Round")
    plt.xlabel("Round")
    plt.ylabel("Distance (m)")
    plt.grid(True)
    plt.tight_layout()
    filtered_path = os.path.join(output_dir, "pics/filtered_distance.png")
    plt.savefig(filtered_path)
    plt.close()

    print(f"Plots saved to {output_dir}")

def main():
    parser = argparse.ArgumentParser(description="Parse log file and plot distance data.")
    parser.add_argument("--file", type=str, required=True, help="Path to the log file.")
    parser.add_argument("--skip", type=int, default=0, help="Number of initial rounds to skip.")

    args = parser.parse_args()

    if not os.path.isfile(args.file):
        raise FileNotFoundError(f"File not found: {args.file}")

    output_dir = os.path.dirname(os.path.abspath(__file__))

    rounds, raw_distances, filtered_distances = parse_log_file(args.file, args.skip)
    plot_and_save(rounds, raw_distances, filtered_distances, output_dir)

if __name__ == "__main__":
    main()