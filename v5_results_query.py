# V5 下一步：给定某一天、某个时间位置、某条线路或某条母线，如何找到它的结果
from pathlib import Path
import pandas as pd


# 查询文件所在的文件夹
DATA_DIR = Path(__file__).resolve().parent


def read_daily_results(target_date):
    # 取资料的函数，给一个日期，读取改日期的三个参数
    """读取某一天的汇总、母线和线路结果。"""

    summary = pd.read_csv(
        DATA_DIR / f"v5_summary_details_{target_date}.csv",
        encoding="utf-8-sig"
    )

    buses = pd.read_csv(
        DATA_DIR / f"v5_bus_results_{target_date}.csv",
        encoding="utf-8-sig"
    )

    lines = pd.read_csv(
        DATA_DIR / f"v5_line_results_{target_date}.csv",
        encoding="utf-8-sig"
    )

    return summary, buses, lines


def select_bus_history(bus_results, bus_id):
    """取出指定母线的全部明细行。"""

    return bus_results.loc[
        bus_results["bus_id"] == bus_id
    ].copy()


def select_line_history(line_results, line_id):
    """取出指定线路的全部明细行。"""

    return line_results.loc[
        line_results["line_id"] == line_id
    ].copy()

if __name__ == "__main__":
    # 本次练习使用的查询条件
    target_date = "2016-10-30"
    bus_id = 46
    line_id = 9

    # 用于演示：文字时间可能对应多条记录
    time_label = "30.10.2016 02:00"

    # 用于精确选择其中一条记录
    selected_step = 29092

    # 读取这一天的三张结果表
    summary, bus_results, line_results = read_daily_results(target_date)

    # 分别取出这一天的指定母线、指定线路明细
    bus_history = select_bus_history(bus_results, bus_id)
    line_history = select_line_history(line_results, line_id)

    print(f"母线 {bus_id} 的明细条数：{len(bus_history)}")
    print(f"线路 {line_id} 的明细条数：{len(line_history)}")

    print("\n【按文字时间查询母线】")

    same_time = bus_history.loc[
        bus_history["time"] == time_label,
        ["step", "time", "bus_id", "vm_pu", "v_kv"]
    ]

    print(same_time.to_string(index=False))

    print("\n【指定 step 的潮流状态】")

    status = summary.loc[
        summary["step"] == selected_step,
        ["step", "time", "converged"]
    ]

    if status.empty:
        print("该日期没有这个 step，请检查输入。")

    else:
        print(status.to_string(index=False))

        if not status.iloc[0]["converged"]:
            print("该时刻潮流未收敛，因此没有设备明细。")

        else:
            bus_now = bus_history.loc[
                bus_history["step"] == selected_step
            ]

            line_now = line_history.loc[
                line_history["step"] == selected_step
            ]

            print("\n【指定 step 的母线明细】")

            if bus_now.empty:
                print("没有找到母线明细，请检查母线编号。")
            else:
                print(bus_now[[
                    "step", "time", "bus_id",
                    "bus_in_service", "vm_pu", "v_kv"
                ]].to_string(index=False))

            print("\n【指定 step 的线路明细】")

            if line_now.empty:
                print("没有找到线路明细，请检查线路编号。")
            else:
                print(line_now[[
                    "step", "time", "line_id",
                    "from_bus", "to_bus",
                    "line_in_service",
                    "from_switch_open", "to_switch_open",
                    "p_from_mw", "p_to_mw",
                    "q_from_mvar", "q_to_mvar",
                    "pl_mw", "loading_percent"
                ]].iloc[0])
