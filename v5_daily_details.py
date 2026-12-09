# 查询某一天的任意母线、任意线路，最终形成三张表：
# | 表 | 保存的内容 |
# |---|---|
# | 每日汇总 | 每个时刻的收敛状态、全网极值，以及线路 9 的结果 |
# | 母线明细 | 每个成功时刻、每个母线的电压 |
# | 线路明细 | 每个成功时刻、每条线路的 P/Q、负载率、损耗及线路端开关信息 |

# V5 现在实现指定的一天做潮流分析：
# 先复制一波之前的内容：

# 下一步，比较两个时间点的潮流对比
# 2016-01-01 00:00 → 写入这一时刻的负荷 P、Q → 算一次潮流
# 2016-01-01 12:00 → 写入这一时刻的负荷 P、Q → 再算一次潮流
# V5：比较两个时间位置的潮流结果
import simbench as sb
import pandapower as pp
import pandas as pd
import sys


# 1. 读取网络
scenario_id = "1-MV-comm--0-sw"
net = sb.get_simbench_net(scenario_id)


# 2. 提前准备各时间位置的负荷 P、Q
load_p = sb.get_absolute_profiles_from_relative_profiles(
    net, "load", "p_mw"
)

load_q = sb.get_absolute_profiles_from_relative_profiles(
    net, "load", "q_mvar"
)

# 3. 根据输入选择要分析的日期
line_id = 9
time_labels = net.profiles["load"]["time"]


# 如果运行时输入了日期，就使用输入的日期
# 如果没有输入，默认是1月1日
if len(sys.argv) > 1:
    target_date = sys.argv[1]
else:
    target_date = "2016-01-01"


# 确认时间标记和负荷曲线的行索引一致
if (
    not time_labels.index.equals(load_p.index)
    or not time_labels.index.equals(load_q.index)
):
    raise ValueError("时间标记与负荷 P、Q 的行索引不一致")


# 将原始时间标记转换为日期时间
time_as_datetime = pd.to_datetime(
    time_labels,
    format="%d.%m.%Y %H:%M"
)


# 找出属于目标日期的记录
date_mask = (
    time_as_datetime.dt.strftime("%Y-%m-%d")
    == target_date
)


# 保存这些记录在原始时序表中的行位置
time_steps = []

for position, matched in enumerate(date_mask):
    if matched:
        time_steps.append(position)


if not time_steps:
    raise ValueError(
        f"没有找到日期 {target_date} 的负荷数据，"
        "请使用 YYYY-MM-DD 格式并确认日期在数据范围内"
    )


# 检查所选日期的负荷 P、Q 是否缺失
if (
    load_p.iloc[time_steps].isna().any().any()
    or load_q.iloc[time_steps].isna().any().any()
):
    raise ValueError(
        f"{target_date} 的负荷 P 或 Q 存在缺失值"
    )


# 检查时间标签，保持原始记录顺序
selected_times = time_as_datetime.iloc[time_steps]

repeated_count = int(
    selected_times.duplicated().sum()
)

unusual_intervals = int(
    (
        selected_times.diff().iloc[1:]
        != pd.Timedelta(minutes=15)
    ).sum()
)


print(f"目标日期：{target_date}")
print(f"选中记录数：{len(time_steps)}")

print(
    f"原始行位置："
    f"{time_steps[0]} 至 {time_steps[-1]}"
)

print(
    f"时间范围：{time_labels.iloc[time_steps[0]]} "
    f"至 {time_labels.iloc[time_steps[-1]]}"
)

print(f"重复时间标签的额外记录数：{repeated_count}")
print(f"非 15 分钟的相邻标签间隔数：{unusual_intervals}")

print("工况：负荷 P/Q 使用时序，其他设备使用网络初始设定。")

# 接着，在代码后面加入逐时计算和记录
# 4. 依次计算每个时间位置，并记录结果
records = []
bus_snapshots = [] # 保存每个成功时刻的母线结果表
line_snapshots = [] # 保存每个成功时刻的线路结果表
# 每计算一个时间位置，就创建一个字典

for step in time_steps:
    time_label = time_labels.iloc[step]

    # 写入当前时间位置的负荷
    net.load["p_mw"] = load_p.iloc[step]
    net.load["q_mvar"] = load_q.iloc[step]

    # 先记录当前时间和输入
    record = {
        "scenario_id": scenario_id,
        "step": step,
        "time": time_label,
        "converged": False,
        "load_p_sum_mw": net.load["p_mw"].sum(),
        "line_id": line_id
    }

    # 执行潮流计算
    try:
        pp.runpp(net, numba=False)

    except pp.LoadflowNotConverged:
        print(f"潮流未收敛：{time_label}")
        records.append(record)
        continue # 如果未收敛，就记录这个位置，然后进入下一次循环
    # 不把上一次成功计算的结果误当成当前未收敛时刻的结果。
    # 我们只捕获“潮流未收敛”这一类异常

    # 读取当前时刻全部母线和线路的结果
    bus_voltages = net.res_bus["vm_pu"]
    line_loadings = net.res_line["loading_percent"]

    min_bus_id = bus_voltages.idxmin()
    max_bus_id = bus_voltages.idxmax()
    max_line_id = line_loadings.idxmax()

    # 读取我们持续关注的线路 9
    line_result = net.res_line.loc[line_id]

    # 将成功计算得到的指标加入本时刻的记录
    record.update({
        "converged": bool(net.converged),

        "min_bus_id": int(min_bus_id),
        "min_vm_pu": bus_voltages.loc[min_bus_id],

        "max_bus_id": int(max_bus_id),
        "max_vm_pu": bus_voltages.loc[max_bus_id],

        "max_line_id": int(max_line_id),
        "max_line_loading_percent": line_loadings.loc[max_line_id],

        "bus_result_missing_count": int(
            bus_voltages.isna().sum()
        ),
        "line_result_missing_count": int(
            line_loadings.isna().sum()
        ),

        "line_p_from_mw": line_result["p_from_mw"],
        "line_p_to_mw": line_result["p_to_mw"],
        "line_q_from_mvar": line_result["q_from_mvar"],
        "line_q_to_mvar": line_result["q_to_mvar"],
        "line_loading_percent": line_result["loading_percent"],
        "line_pl_mw": line_result["pl_mw"],
        "line_ql_mvar": line_result["ql_mvar"]
    })

    records.append(record)
        # 保存当前时刻所有母线结果
    bus_snapshot = net.res_bus[["vm_pu"]].copy()

    bus_snapshot.insert(0, "bus_id", bus_snapshot.index)
    bus_snapshot.insert(0, "time", time_label)
    bus_snapshot.insert(0, "step", step)
    bus_snapshot.insert(0, "scenario_id", scenario_id)

    bus_snapshot["bus_in_service"] = net.bus["in_service"]
    bus_snapshot["vn_kv"] = net.bus["vn_kv"]

    bus_snapshot["v_kv"] = (
        bus_snapshot["vm_pu"] * bus_snapshot["vn_kv"]
    )

    bus_snapshots.append(bus_snapshot)
        # 找到当前断开了线路端开关的线路
    open_line_switches = net.switch.loc[
        (net.switch["et"] == "l") & (~net.switch["closed"]),
        # 找出类型为线路端开关，并且处于断开状态的开关
        # ~ 表示对布尔列表取反
        ["element", "bus"]
    ]

    # 保存当前时刻所有线路结果
    line_snapshot = net.res_line[[
        "p_from_mw", "p_to_mw",
        "q_from_mvar", "q_to_mvar",
        "pl_mw", "ql_mvar",
        "vm_from_pu", "vm_to_pu",
        "i_ka", "loading_percent"
    ]].copy()

    line_snapshot.insert(0, "line_id", line_snapshot.index)
    line_snapshot.insert(0, "time", time_label)
    line_snapshot.insert(0, "step", step)
    line_snapshot.insert(0, "scenario_id", scenario_id)

    line_snapshot["from_bus"] = net.line["from_bus"]
    line_snapshot["to_bus"] = net.line["to_bus"]
    line_snapshot["line_in_service"] = net.line["in_service"]

    # 先设定两端没有发现断开的线路端开关
    line_snapshot["from_switch_open"] = False
    line_snapshot["to_switch_open"] = False

    # 检查断开开关位于线路哪一端
    for _, switch_row in open_line_switches.iterrows():
        # 一行一行取出这些断开的开关
        switched_line = int(switch_row["element"]) # 开关所属线路符号
        switch_bus = int(switch_row["bus"]) # 开关位于那个母线端口

        if switch_bus == net.line.loc[switched_line, "from_bus"]:
            line_snapshot.loc[
                switched_line, "from_switch_open"
            ] = True

        elif switch_bus == net.line.loc[switched_line, "to_bus"]:
            line_snapshot.loc[
                switched_line, "to_switch_open"
            ] = True

        else:
            raise ValueError(
                f"线路 {switched_line} 的开关不在两端母线上"
            )

    line_snapshot["has_open_line_switch"] = (
        line_snapshot["from_switch_open"]
        | line_snapshot["to_switch_open"]
    )

    line_snapshots.append(line_snapshot)

# 5. 整理并保存每日结果
results = pd.DataFrame(records)

output_file = f"v5_summary_details_{target_date}.csv"

results.to_csv(
    output_file,
    index=False,
    encoding="utf-8-sig"
)
# 明细表需要保存的列
bus_columns = [
    "scenario_id", "step", "time", "bus_id",
    "bus_in_service", "vn_kv", "vm_pu", "v_kv"
]

line_columns = [
    "scenario_id", "step", "time", "line_id",
    "from_bus", "to_bus",
    "line_in_service",
    "from_switch_open", "to_switch_open",
    "has_open_line_switch",
    "p_from_mw", "p_to_mw",
    "q_from_mvar", "q_to_mvar",
    "vm_from_pu", "vm_to_pu",
    "i_ka", "loading_percent",
    "pl_mw", "ql_mvar"
]


# 合并各时刻母线结果
if bus_snapshots:
    bus_details = pd.concat(
        bus_snapshots,
        ignore_index=True
    )[bus_columns]
else:
    bus_details = pd.DataFrame(columns=bus_columns)


# 合并各时刻线路结果
if line_snapshots:
    line_details = pd.concat(
        line_snapshots,
        ignore_index=True
    )[line_columns]
else:
    line_details = pd.DataFrame(columns=line_columns)


# 保存明细文件
bus_file = f"v5_bus_results_{target_date}.csv"
line_file = f"v5_line_results_{target_date}.csv"

bus_details.to_csv(
    bus_file,
    index=False,
    encoding="utf-8-sig"
)

line_details.to_csv(
    line_file,
    index=False,
    encoding="utf-8-sig"
)

print(f"母线明细：{bus_file}，{len(bus_details)} 条")
print(f"线路明细：{line_file}，{len(line_details)} 条")

# 只使用收敛的时刻做极值汇总
successful = results[results["converged"]]

print(f"\n结果已保存：{output_file}")
print(f"总时刻数：{len(results)}")
print(
    f"收敛：{len(successful)}，"
    f"未收敛：{len(results) - len(successful)}"
)

if not successful.empty:
    lowest = successful.loc[
        successful["min_vm_pu"].idxmin()
    ]

    highest = successful.loc[
        successful["max_vm_pu"].idxmax()
    ]

    busiest = successful.loc[
        successful["max_line_loading_percent"].idxmax()
    ]

    print(
        f"最低电压：{lowest['time']}，"
        f"母线 {int(lowest['min_bus_id'])}，"
        f"{lowest['min_vm_pu']:.4f} p.u."
    )

    print(
        f"最高电压：{highest['time']}，"
        f"母线 {int(highest['max_bus_id'])}，"
        f"{highest['max_vm_pu']:.4f} p.u."
    )

    print(
        f"最高线路负载率：{busiest['time']}，"
        f"线路 {int(busiest['max_line_id'])}，"
        f"{busiest['max_line_loading_percent']:.4f}%"
    )

else:
    print("没有成功收敛的时刻，请检查输入和网络模型。")