# V5:建立能够查看任意时间、任意母线、线路的全网明细增荷前后对比程序
from pathlib import Path
from datetime import datetime

import math
import sys

import pandas as pd
import pandapower as pp
import simbench as sb


# 当前使用的 SimBench 网络
scenario_id = "1-MV-comm--0-sw"

# 输入参数和基本函数

# 命令中需要输入三个参数：
# 日期、增荷母线、增荷百分比
if len(sys.argv) != 4:
    raise SystemExit(
        "用法：python v5_growth_all_devices.py "
        "YYYY-MM-DD 母线编号 增荷百分比"
    )


target_date = sys.argv[1]

try:
    target_bus = int(sys.argv[2])
    growth_percent = float(sys.argv[3])

    parsed_date = datetime.strptime(
        target_date,
        "%Y-%m-%d"
    )

except ValueError:
    raise SystemExit(
        "请输入有效的日期、整数母线编号和数字增荷百分比。"
    )


if parsed_date.strftime("%Y-%m-%d") != target_date:
    raise SystemExit(
        "日期格式应为 YYYY-MM-DD。"
    )


if not math.isfinite(growth_percent) or growth_percent < 0:
    raise SystemExit(
        "增荷百分比必须是大于等于 0 的有限数字。"
    )


growth_ratio = growth_percent / 100


# 案例编号由网络、日期、增荷位置和比例组成
case_id = (
    f"{scenario_id}_{target_date}_"
    f"bus{target_bus}_{growth_percent}pct"
)

output_dir = (
    Path(__file__).resolve().parent
    / "v5_growth_cases"
    / case_id
)


if output_dir.exists():
    raise SystemExit(
        f"结果目录已存在，不会覆盖：{output_dir}"
    )


def run_case(net):
    """运行一个工况，返回是否收敛。"""

    try:
        pp.runpp(net, numba=False)

    except pp.LoadflowNotConverged:
        return False

    return bool(net.converged)


def result_table(result, index, columns, converged):
    """收敛时提取结果；未收敛时生成空结果。"""

    if converged:
        return result.reindex(index)[columns].copy()

    return pd.DataFrame(
        index=index,
        columns=columns,
        dtype=float
    )


def add_info(
    frame,
    id_column,
    state,
    step,
    time_label,
    converged
):
    """给一张设备结果表增加案例和时间信息。"""

    frame.insert(0, id_column, frame.index)
    frame.insert(0, "converged", converged)
    frame.insert(0, "state", state)
    frame.insert(0, "time", time_label)
    frame.insert(0, "step", step)
    frame.insert(0, "case_id", case_id)

    return frame

def snapshot_buses(
    net,
    state,
    step,
    time_label,
    converged
):
    """保存某时刻、某工况的全部母线结果。"""

    frame = result_table(
        net.res_bus,
        net.bus.index,
        ["vm_pu"],
        converged
    )

    frame["vn_kv"] = net.bus["vn_kv"]

    frame["v_kv"] = (
        frame["vm_pu"] * frame["vn_kv"]
    )

    frame["bus_in_service"] = (
        net.bus["in_service"]
    )

    return add_info(
        frame,
        "bus_id",
        state,
        step,
        time_label,
        converged
    )


def snapshot_lines(
    net,
    state,
    step,
    time_label,
    converged
):
    """保存某时刻、某工况的全部线路结果。"""

    columns = [
        "p_from_mw",
        "p_to_mw",
        "q_from_mvar",
        "q_to_mvar",
        "pl_mw",
        "ql_mvar",
        "i_ka",
        "loading_percent"
    ]

    frame = result_table(
        net.res_line,
        net.line.index,
        columns,
        converged
    )

    frame["from_bus"] = net.line["from_bus"]
    frame["to_bus"] = net.line["to_bus"]

    frame["line_in_service"] = (
        net.line["in_service"]
    )

    # 找到存在线路端断开开关的线路
    open_switches = net.switch.loc[
        (net.switch["et"] == "l")
        & (~net.switch["closed"]),
        "element"
    ]

    frame["line_has_open_switch"] = (
        net.line.index.isin(open_switches)
    )

    return add_info(
        frame,
        "line_id",
        state,
        step,
        time_label,
        converged
    )


def snapshot_trafos(
    net,
    state,
    step,
    time_label,
    converged
):
    """保存某时刻、某工况的全部变压器结果。"""

    columns = [
        "p_hv_mw",
        "p_lv_mw",
        "q_hv_mvar",
        "q_lv_mvar",
        "loading_percent"
    ]

    frame = result_table(
        net.res_trafo,
        net.trafo.index,
        columns,
        converged
    )

    frame["hv_bus"] = net.trafo["hv_bus"]
    frame["lv_bus"] = net.trafo["lv_bus"]

    frame["trafo_in_service"] = (
        net.trafo["in_service"]
    )

    open_switches = net.switch.loc[
        (net.switch["et"] == "t")
        & (~net.switch["closed"]),
        "element"
    ]

    frame["trafo_has_open_switch"] = (
        net.trafo.index.isin(open_switches)
    )

    return add_info(
        frame,
        "trafo_id",
        state,
        step,
        time_label,
        converged
    )


def summarize(net, converged):
    """提取当前工况的全网极值。"""

    values = {
        "min_bus_id": None,
        "min_vm_pu": None,

        "max_bus_id": None,
        "max_vm_pu": None,

        "max_line_id": None,
        "max_line_loading_percent": None
    }

    if not converged:
        return values

    voltages = (
        net.res_bus["vm_pu"].dropna()
    )

    loadings = (
        net.res_line["loading_percent"].dropna()
    )

    if not voltages.empty:
        values["min_bus_id"] = int(
            voltages.idxmin()
        )

        values["min_vm_pu"] = float(
            voltages.min()
        )

        values["max_bus_id"] = int(
            voltages.idxmax()
        )

        values["max_vm_pu"] = float(
            voltages.max()
        )

    if not loadings.empty:
        values["max_line_id"] = int(
            loadings.idxmax()
        )

        values["max_line_loading_percent"] = float(
            loadings.max()
        )

    return values

# 读取网络和目标日期
# 读取网络和负荷时序
net = sb.get_simbench_net(scenario_id)

load_p = sb.get_absolute_profiles_from_relative_profiles(
    net,
    "load",
    "p_mw"
)

load_q = sb.get_absolute_profiles_from_relative_profiles(
    net,
    "load",
    "q_mvar"
)

time_labels = net.profiles["load"]["time"]


# 检查时间和负荷编号是否对应
if (
    not time_labels.index.equals(load_p.index)
    or not time_labels.index.equals(load_q.index)
    or not load_p.columns.equals(load_q.columns)
    or not load_p.columns.equals(net.load.index)
):
    raise SystemExit(
        "时间索引或负荷编号不一致。"
    )


# 找到目标日期的原始时间位置
parsed_times = pd.to_datetime(
    time_labels,
    format="%d.%m.%Y %H:%M"
)

date_mask = (
    parsed_times.dt.strftime("%Y-%m-%d")
    == target_date
)

time_steps = [
    i
    for i, matched in enumerate(date_mask)
    if matched
]


if not time_steps:
    raise SystemExit(
        f"没有找到日期 {target_date} 的数据。"
    )


if (
    load_p.iloc[time_steps].isna().any().any()
    or load_q.iloc[time_steps].isna().any().any()
):
    raise SystemExit(
        "所选日期的负荷 P/Q 存在缺失。"
    )


# 先检查母线是否存在、是否在运行
if (
    target_bus not in net.bus.index
    or not net.bus.loc[target_bus, "in_service"]
):
    raise SystemExit(
        f"母线 {target_bus} 不存在或不在运行。"
    )


# 找到目标母线上所有在运负荷
target_ids = net.load.index[
    (net.load["bus"] == target_bus)
    & net.load["in_service"]
]


if target_ids.empty:
    raise SystemExit(
        f"母线 {target_bus} 没有在运负荷，"
        "不能按比例增荷。"
    )

# 逐时计算并保存四张表
# 哪四张表？：
# | 文件 | 每行代表什么 | 主要内容 |
# |---|---|---|
# | `summary.csv` | 一个时间位置 | 案例参数、收敛情况、全网极值 |
# | `buses.csv` | 某时刻、某工况、某根母线 | 电压、标称电压、运行状态 |
# | `lines.csv` | 某时刻、某工况、某条线路 | 两端 P/Q、损耗、电流、负载率、开关信息 |
# | `trafos.csv` | 某时刻、某工况、某台变压器 | 两侧 P/Q、负载率、运行状态 |

# 分别保存每日汇总和设备快照
summaries = []

bus_frames = []
line_frames = []
trafo_frames = []


for step in time_steps:

    time_label = time_labels.iloc[step]

    # 每进入一个新时刻，先恢复该时刻原始负荷
    net.load["p_mw"] = load_p.iloc[step]
    net.load["q_mvar"] = load_q.iloc[step]

    before_load = net.load.loc[
        target_ids,
        ["p_mw", "q_mvar"]
    ].copy()

    # 记录该时刻的案例输入
    record = {
        "case_id": case_id,
        "scenario_id": scenario_id,
        "date": target_date,
        "step": step,
        "time": time_label,

        "target_bus": target_bus,
        "growth_percent": growth_percent,

        "target_load_ids": ",".join(
            str(i) for i in target_ids
        ),

        "base_input_p_mw": float(
            before_load["p_mw"].sum()
        ),

        "base_input_q_mvar": float(
            before_load["q_mvar"].sum()
        ),

        "growth_input_p_mw": float(
            before_load["p_mw"].sum()
            * (1 + growth_ratio)
        ),

        "growth_input_q_mvar": float(
            before_load["q_mvar"].sum()
            * (1 + growth_ratio)
        ),
    }

    # 同一时刻分别计算基准和增荷两个工况
    for state in ["base", "growth"]:

        if state == "growth":
            net.load.loc[
                target_ids,
                ["p_mw", "q_mvar"]
            ] = before_load * (1 + growth_ratio)

        converged = run_case(net)

        record[f"{state}_converged"] = converged

        # 保存这个工况的全网极值
        for field, value in summarize(
            net,
            converged
        ).items():

            record[f"{state}_{field}"] = value

        # 立即保存这个工况的全部设备结果
        bus_frames.append(
            snapshot_buses(
                net,
                state,
                step,
                time_label,
                converged
            )
        )

        line_frames.append(
            snapshot_lines(
                net,
                state,
                step,
                time_label,
                converged
            )
        )

        trafo_frames.append(
            snapshot_trafos(
                net,
                state,
                step,
                time_label,
                converged
            )
        )

    summaries.append(record)


# 将各时刻结果合并成四张表
summary = pd.DataFrame(summaries)

buses = pd.concat(
    bus_frames,
    ignore_index=True
)

lines = pd.concat(
    line_frames,
    ignore_index=True
)

trafos = pd.concat(
    trafo_frames,
    ignore_index=True
)


# 新建案例文件夹；不覆盖已有案例
output_dir.mkdir(
    parents=True,
    exist_ok=False
)


summary.to_csv(
    output_dir / "summary.csv",
    index=False,
    encoding="utf-8-sig"
)

buses.to_csv(
    output_dir / "buses.csv",
    index=False,
    encoding="utf-8-sig"
)

lines.to_csv(
    output_dir / "lines.csv",
    index=False,
    encoding="utf-8-sig"
)

trafos.to_csv(
    output_dir / "trafos.csv",
    index=False,
    encoding="utf-8-sig"
)


print(f"案例：{case_id}")

print(
    f"目标母线：{target_bus}；"
    f"负荷编号：{target_ids.tolist()}"
)

print(
    f"时间位置：{len(summary)}；"
    f"重复时间标签："
    f"{parsed_times.iloc[time_steps].duplicated().sum()}"
)

print(
    f"基准收敛：{summary['base_converged'].sum()}；"
    f"增荷收敛：{summary['growth_converged'].sum()}"
)

print(
    f"母线明细：{len(buses)}；"
    f"线路明细：{len(lines)}；"
    f"变压器明细：{len(trafos)}"
)

print(f"结果目录：{output_dir}")