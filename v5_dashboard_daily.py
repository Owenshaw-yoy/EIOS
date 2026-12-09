# V5：搭建可交互的中文电网络界面
import simbench as sb
import pandas as pd
import math
from v5_results_query import DATA_DIR, read_daily_results
from v5_growth_comparison_chart import show_growth_comparison
import streamlit as st
# pandapower 的拓扑功能负责根据 net 生成节点和连接关系，并考虑开关状态。
# NetworkX 负责给这些节点安排一组显示坐标。
import networkx as nx
import pandapower.topology as ppt
import datetime # 处理网页选择的日期
from pathlib import Path # 处理文件路径
import shutil
import subprocess # 从网页启动另一个 Python 程序
import sys # 找到当前使用的 Python 解释器
import tempfile # 创建临时文件夹
from v5_growth_workspace import show_growth_workspace

# 设置浏览器页面
st.set_page_config(
    page_title="EIOS 配电网潮流分析",
    layout="wide"
)

# 根据线路两端结果，判断有功或无功的到达母线。
# 判断不明确时返回 None，不显示贯穿整条线路的箭头。
def flow_destination(from_value, to_value, from_bus, to_bus):
    # 用于显示判断的小数值门槛
    epsilon = 0.000001

    # 结果缺失时，不判断方向
    if pd.isna(from_value) or pd.isna(to_value):
        return None

    # 排除正无穷和负无穷等无效结果
    if not math.isfinite(from_value) or not math.isfinite(to_value):
        return None

    # from 端进入线路，to 端离开线路
    if from_value > epsilon and to_value < -epsilon:
        return int(to_bus)

    # to 端进入线路，from 端离开线路
    if from_value < -epsilon and to_value > epsilon:
        return int(from_bus)

    # 两端同号、数值过小等情况，不画单向箭头
    return None

# 根据网络连接生成示意图坐标
def make_metro_layout(graph, source_bus):
    # 这棵树只用于安排位置
    tree = nx.bfs_tree(
        graph,
        source=source_bus,
        sort_neighbors=sorted
    )

    # 计算每个母线在树中的层数
    depths = nx.single_source_shortest_path_length(
        tree,
        source_bus
    )

    y_positions = {}
    next_row = 0

    # 从支路末端开始，逐层安排纵坐标
    for bus in nx.dfs_postorder_nodes(tree, source=source_bus):
        children = list(tree.successors(bus))

        if not children:
            y_positions[bus] = next_row
            next_row += 1
        else:
            first_child = children[0]
            last_child = children[-1]

            y_positions[bus] = (
                y_positions[first_child] + y_positions[last_child]
            ) / 2

    positions = {}

    for bus in tree.nodes:
        positions[bus] = (
            depths[bus] * 100,
            y_positions[bus] * 80
        )

    return positions

# 给环外各个示意支路分配颜色
def make_branch_colors(graph):
    colors = [
        "#2D8B87", "#3867A2", "#8362A4",
        "#AA5D70", "#559776", "#4689A5",
        "#C26F8F", "#827D48", "#8B6882"
    ]

    # 创建用于分组的简单图
    simple_graph = nx.Graph(graph)

    # 找出环上的母线
    cycle_nodes = set()

    for cycle in nx.cycle_basis(simple_graph):
        cycle_nodes.update(cycle)

    # 在副本中临时去掉环上的母线
    branch_graph = simple_graph.copy()
    branch_graph.remove_nodes_from(cycle_nodes)

    # 找出环外互相连通的各组母线
    branches = sorted(
        nx.connected_components(branch_graph),
        key=min
    )

    branch_colors = {}

    for index, branch in enumerate(branches):
        color = colors[index % len(colors)]

        for bus in branch:
            branch_colors[bus] = color

    return branch_colors

# 准备基准网络的拓扑和显示坐标
@st.cache_data
def prepare_topology():
    scenario_id = "1-MV-comm--0-sw"
    net = sb.get_simbench_net(scenario_id)

    # 根据网络设备和开关状态生成拓扑图数据
    network_graph = ppt.create_nxgraph(
        net, respect_switches=True
    )

    # 找到外部电网所在母线
    source_bus = int(
        net.ext_grid.loc[net.ext_grid["in_service"], "bus"].iloc[0]
    )

    # 根据连接关系计算示意图坐标
    positions = make_metro_layout(network_graph, source_bus)

    return (
        network_graph,
        positions,
        net.line[["from_bus", "to_bus"]].copy()
    )



# 侧栏功能导航
st.sidebar.title("EIOS")
st.sidebar.caption("综合能源系统 · V5")

page = st.sidebar.radio(
    "功能导航",
    ["潮流分析", "增荷对比"],
    key="v5_page",
)


# 用户选择增荷对比时，显示增荷区域
if page == "增荷对比":

    st.title("增荷对比")

    show_growth_workspace(
        DATA_DIR,
        "1-MV-comm--0-sw"
    )

    st.stop()

# 页面标题
st.title("配电网潮流分析")

# 从网页启动指定日期的单日潮流计算
st.subheader("计算新的日期")


compute_date = st.date_input(
    "选择需要计算的日期",
    value=datetime.date(2016, 1, 3),
    min_value=datetime.date(2016, 1, 1),
    max_value=datetime.date(2016, 12, 31)
)


date_text = compute_date.isoformat()


st.caption(
    "当前计算使用 SimBench 2016 年数据；"
    "已有同名结果不会被覆盖。"
)
if st.button("开始计算", type="primary"): # 只有用户点击按钮后才会开始计算

    # 单日脚本正常运行后应生成的三个文件
    output_names = [
        f"v5_summary_details_{date_text}.csv",
        f"v5_bus_results_{date_text}.csv",
        f"v5_line_results_{date_text}.csv"
    ]

    # 只要存在任意一个同名文件，本次就不覆盖
    if any((DATA_DIR / name).exists() for name in output_names):
        st.warning(
            "该日期已有全部或部分同名结果，本次未计算。"
            "可在下方查看已有结果，或选择尚未计算的日期。"
        )

    else:
        with st.spinner("正在计算该日期的潮流，请稍候……"):

            # 先在临时文件夹中生成结果
            with tempfile.TemporaryDirectory(
                prefix="eios_v5_"
            ) as temp_name:

                temp_dir = Path(temp_name)

                # 启动现有的单日潮流计算脚本
                result = subprocess.run(
                    [
                        sys.executable,
                        str(DATA_DIR / "v5_daily_details.py"),
                        date_text
                    ],
                    cwd=temp_dir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8"
                )

                if result.returncode != 0:
                    st.error(
                        "计算脚本运行失败，未保存这次结果。"
                    )

                    st.code(
                        result.stderr or result.stdout,
                        language="text"
                    )

                elif not all(
                    (temp_dir / name).is_file()
                    for name in output_names
                ):
                    st.error(
                        "计算脚本未生成完整的三张结果表。"
                    )

                    st.code(result.stdout, language="text")

                else:
                    # 将临时结果保存到项目文件夹
                    try:
                        for name in output_names:
                            with (temp_dir / name).open("rb") as source_file:
                                with (DATA_DIR / name).open("xb") as destination_file:
                                    shutil.copyfileobj(
                                        source_file,
                                        destination_file
                                    )

                    except OSError as error:
                        st.error(
                            f"保存结果失败：{error}。"
                            "项目目录中可能留下本次生成的部分文件，请检查。"
                        )

                    else:
                        # 让下方结果日期自动切换到新计算的日期
                        st.session_state[
                            "selected_result_date"
                        ] = date_text

                        st.success(
                            f"{date_text} 的计算任务已完成，"
                            "页面已切换到该日期。"
                        )

                        with st.expander("查看本次计算输出"):
                            st.code(result.stdout, language="text")

                        if result.stderr.strip():
                            st.caption("运行时的诊断信息：")
                            st.code(result.stderr, language="text")



# 查找已经生成完整结果的日期
date_options = []

for summary_file in sorted(DATA_DIR.glob("v5_summary_details_*.csv")):
    date = summary_file.stem.replace("v5_summary_details_", "", 1)

    bus_file = DATA_DIR / f"v5_bus_results_{date}.csv"
    line_file = DATA_DIR / f"v5_line_results_{date}.csv"

    if bus_file.is_file() and line_file.is_file():
        date_options.append(date)


if not date_options:
    st.warning("没有找到完整的单日结果，请先生成汇总、母线和线路 CSV。")
    st.stop()


selected_date = st.selectbox(
    "选择已有结果的日期",
    date_options,
    key="selected_result_date"
)


# 读取这一天的三张表
summary, bus_results, line_results = read_daily_results(selected_date)


if (
    summary.empty
    or summary["step"].isna().any()
    or summary["step"].duplicated().any()
):
    st.error("汇总表为空，或 step 存在缺失、重复，请检查结果文件。")
    st.stop()

# 汇总本日所有时间位置的计算状态
converged_count = int(
    summary["converged"].eq(True).sum()
)

failed_count = int(
    summary["converged"].eq(False).sum()
)

unknown_count = (
    len(summary) - converged_count - failed_count
)


st.caption(
    f"当日时间位置：{len(summary)} 个；"
    f"收敛：{converged_count} 个；"
    f"未收敛：{failed_count} 个。"
)


if unknown_count:
    st.warning(
        f"另有 {unknown_count} 个时间位置的收敛状态缺失或无效。"
    )

# 用 step 作为索引，方便根据 step 查找该时刻
summary_by_step = summary.set_index("step")
# 把step列作为索引


selected_step = st.selectbox(
    "选择时间位置",
    summary_by_step.index.tolist(),
    format_func=lambda step: (
        f"{summary_by_step.loc[step, 'time']}（step {step}）"
    )
)


current = summary_by_step.loc[selected_step]

time_label = current["time"]
scenario_id = "1-MV-comm--0-sw"


if current["scenario_id"] != scenario_id:
    st.error("汇总结果的网络场景与当前拓扑不一致。")
    st.stop()


if (
    pd.isna(current["converged"])
    or current["converged"] not in (True, False)
):
    st.warning(
        "该时间位置的收敛状态缺失或无效，无法展示结果。"
    )
    st.stop()


if not current["converged"]:
    st.warning("该时间位置潮流未收敛，没有可用的设备明细。")
    st.stop()

# 找到选定时间位置的全部母线与线路
bus_now = bus_results.loc[
    bus_results["step"] == selected_step
]

line_now = line_results.loc[
    line_results["step"] == selected_step
]


if bus_now.empty or line_now.empty:
    st.error("该时间位置缺少母线或线路明细，请检查结果文件。")
    st.stop()


if (
    bus_now["bus_id"].duplicated().any()
    or line_now["line_id"].duplicated().any()
):
    st.error("该时间位置存在重复设备编号，请检查结果文件。")
    st.stop()


if (
    not bus_now["scenario_id"].eq(scenario_id).all()
    or not line_now["scenario_id"].eq(scenario_id).all()
):
    st.error("设备明细的网络场景与当前拓扑不一致。")
    st.stop()


# 设备编号作为索引，供后面的拓扑图查询
bus_now = bus_now.set_index("bus_id")
line_now = line_now.set_index("line_id")


# 保持与原网页相同的变量名
bus_voltages = bus_now["vm_pu"]

line_loadings = line_now["loading_percent"]

line_flows = line_now[[
    "p_from_mw", "p_to_mw",
    "q_from_mvar", "q_to_mvar",
    "pl_mw", "ql_mvar"
]]


# 读取网络连接关系和拓扑显示坐标
network_graph, positions, line_connections = prepare_topology()


if (
    not set(network_graph.nodes).issubset(bus_now.index)
    or not set(line_connections.index).issubset(line_now.index)
):
    st.error("该时间位置的设备明细不完整，请检查结果文件。")
    st.stop()


if not line_now.loc[
    line_connections.index,
    ["from_bus", "to_bus"]
].equals(line_connections):
    st.error("线路连接关系与当前拓扑不一致，请检查结果文件。")
    st.stop()


if (
    bus_voltages.dropna().empty
    or line_loadings.dropna().empty
):
    st.warning("该时间位置没有可用于统计的母线电压或线路负载率。")
    st.stop()


if (
    bus_voltages.isna().any()
    or line_loadings.isna().any()
    or line_flows.isna().any().any()
):
    st.warning(
        "部分设备没有有效结果。"
        "nan 表示缺失，不代表数值为 0；"
        "极值仅统计有效值。"
    )


st.caption(f"时间：{time_label} · step：{selected_step}")

st.caption(
    "负荷 P/Q 使用时序；其他设备使用网络初始设定。"
    "拓扑基于网络初始开关。"
)

st.caption(
    "当前读取已保存的单日结果，"
    "切换日期或时刻不会重新计算潮流。"
)

# 找出极值对应的编号
min_bus_id = bus_voltages.idxmin()
max_bus_id = bus_voltages.idxmax()
max_line_id = line_loadings.idxmax()

# 创建三列，展示计算结果
column_1, column_2, column_3 = st.columns(3)

column_1.metric(
    f"最低电压 · 母线 {min_bus_id}",
    f"{bus_voltages.loc[min_bus_id]:.4f} p.u."
)

column_2.metric(
    f"最高电压 · 母线 {max_bus_id}",
    f"{bus_voltages.loc[max_bus_id]:.4f} p.u."
)

column_3.metric(
    f"最高负载率 · 线路 {max_line_id}",
    f"{line_loadings.loc[max_line_id]:.4f}%"
)

# 通过下拉框选择一个母线
selected_bus = st.selectbox(
    "选择要查看的母线编号",
    bus_voltages.index.tolist()
)

st.write(
    f"母线 {selected_bus} 的电压："
    f"{bus_voltages.loc[selected_bus]:.4f} p.u."
)
# 目前我们已经做了一个可以下拉选择目前并查看其电压和整体最高/最低电压
# 最高负载率的界面
# 下一步加入可交互拓扑图，能够点击看到电压、线路负载率
# 准备图上的母线
nodes = []

for bus_id in network_graph.nodes:
    x, y = positions[bus_id]

    # 普通母线的颜色和大小
    node_color = "#FFFFFF"
    node_size = 9

    # 突出显示最低、最高电压母线
    if bus_id == min_bus_id:
        node_color = "#218C82"
        node_size = 16
    elif bus_id == max_bus_id:
        node_color = "#D99032"
        node_size = 16

    nodes.append({
        "id": str(bus_id),
        "name": f"母线 {bus_id}",
        "value": f"{bus_voltages.loc[bus_id]:.4f} p.u.",
        "x": float(x) * 1000,
        "y": float(y) * 1000,
        "symbolSize": node_size,
        "itemStyle": {
            "color": node_color,
            "borderColor": "#315B72",
            "borderWidth": 2
        },
        "label": {
            "show": bus_id in (min_bus_id, max_bus_id),
            "position": "top",
            "color": "#315B72",
            "fontSize": 12
        }
    })

st.subheader("配电网拓扑图")

st.caption(
    "支路颜色用于区分示意分组；"
    "橙色标记最高电压母线和最高负载率线路；"
    "蓝绿色标记最低电压母线；"
    "虚线表示闭合的母线间开关。"
    "断开线路暂未显示。"
)

flow_mode = st.radio(
    "选择线路潮流方向",
    ["不显示箭头", "有功 P", "无功 Q"],
    horizontal=True,
    key="flow_direction_mode"
)

st.caption(
    "箭头仅表示当前时刻线路的 P 或 Q 方向；"
    "两端方向不明确、数值过小或数据缺失时不显示箭头。"
    "变压器和母线间开关暂不显示箭头。"
)

# 准备图上的连接
links = []
branch_colors = make_branch_colors(network_graph)
element_names = {
    "line": "线路",
    "trafo": "变压器",
    "switch": "开关"
}

for start_bus, end_bus, edge_key in network_graph.edges(keys=True):
    element_type, element_id = edge_key

    # 根据两端母线查找支路颜色
    line_color = branch_colors.get(start_bus)

    if line_color is None:
        line_color = branch_colors.get(end_bus, "#7B8C98")

    line_style = {
    "color": line_color,
    "width": 2.5,
    "opacity": 0.9
    }

    # 母线之间的开关用虚线表示
    if element_type == "switch":
        line_style["type"] = "dashed"

    # 突出显示负载率最高的线路
    if element_type == "line" and element_id == max_line_id:
        line_style["color"] = "#D99032"
        line_style["width"] = 3

        # 默认在线路两端都不显示箭头
    edge_symbol = ["none", "none"]

    # 只对线路判断 P/Q 方向
    if element_type == "line" and flow_mode != "不显示箭头":
        line_result = line_now.loc[element_id]

        # 只对在运且线路端开关没有断开的线路画箭头
        if (
            line_result["line_in_service"] == True
            and line_result["has_open_line_switch"] == False
        ):
            if flow_mode == "有功 P":
                from_value = line_result["p_from_mw"]
                to_value = line_result["p_to_mw"]
            else:
                from_value = line_result["q_from_mvar"]
                to_value = line_result["q_to_mvar"]

            # 根据线路结果中的 from/to 端，判断到达母线
            destination = flow_destination(
                from_value,
                to_value,
                line_result["from_bus"],
                line_result["to_bus"]
            )

            # 箭头放在拓扑连接的到达端
            if destination == start_bus:
                edge_symbol = ["arrow", "none"]
            elif destination == end_bus:
                edge_symbol = ["none", "arrow"]

    element_name = element_names.get(element_type, "其他设备")

    links.append({
        "source": str(start_bus),
        "target": str(end_bus),
        "name": f"{element_name} {element_id}",
        "element_type": element_type,
        "element_id": int(element_id),
        "lineStyle": line_style,
        "symbol": edge_symbol
    })


# 网络图的显示配置
chart_options = {
    "tooltip": {},
    "animation": False,
    "series": [
        {
            "type": "graph",
            "layout": "none",
            "roam": True,
            "selectedMode": "single",
            "edgeSymbol": ["none", "none"],
            "edgeSymbolSize": [12, 12],
            "data": nodes,
            "links": links,
            "label": {
                "show": False
            },
            "emphasis": {
                "focus": "adjacency"
            }
        }
    ]
}



# 显示图，并接收用户的选择
chart_event = st.echarts_chart(
    chart_options,
    key="network_topology",
    height=600,
    on_select="rerun"
)


# 根据点击结果显示设备信息
for group in chart_event.selection.selected:
    selected_index = group["data_indices"][0]

    if group["data_type"] == "node":
        selected_node = nodes[selected_index]
        bus_id = int(selected_node["id"])

        st.write(
            f"选中母线 {bus_id}，"
            f"电压为 {bus_voltages.loc[bus_id]:.4f} p.u."
        )

    elif group["data_type"] == "edge":
        selected_edge = links[selected_index]

        st.write(f"选中：{selected_edge['name']}")

        if selected_edge["element_type"] == "line":
            line_id = selected_edge["element_id"]

            st.write(
                f"线路 {line_id} 的负载率为 "
                f"{line_loadings.loc[line_id]:.4f}%"
            )

            # 根据线路编号取原始两端和计算结果
            from_bus = int(
                line_connections.loc[line_id, "from_bus"]
            )
            to_bus = int(
                line_connections.loc[line_id, "to_bus"]
            )
            flow = line_flows.loc[line_id]

            st.write(
                f"线路两端：母线 {from_bus}（from）"
                f"— 母线 {to_bus}（to）"
            )

            st.write(
                f"from 端：P = {flow['p_from_mw']:+.6f} MW，"
                f"Q = {flow['q_from_mvar']:+.6f} Mvar"
            )

            st.write(
                f"to 端：P = {flow['p_to_mw']:+.6f} MW，"
                f"Q = {flow['q_to_mvar']:+.6f} Mvar"
            )

            st.write(
                f"有功损耗：{flow['pl_mw']:.6f} MW"
            )

            st.write(
                f"无功净吸收：{flow['ql_mvar']:+.6f} Mvar"
            )

            st.caption(
                "正值表示从该端母线流入线路；"
                "负值表示从线路流入该端母线。"
            )

# 下一步：给网页增加线路负载率的全天对比曲线
# 线路负载率的全天变化
st.subheader("线路负载率全天对比")


# 线路编号来自当前结果，不固定某一条线路
line_options = sorted(line_now.index.tolist())


selected_line_ids = st.multiselect(
    "选择需要对比的线路",
    line_options,
    format_func=lambda line_id: f"线路 {line_id}",
    key="line_history_selection"
)


if not selected_line_ids:
    st.info("请至少选择一条线路，例如线路 8 和线路 9。")

else:
    # 从整天的线路明细中选出这些线路
    history = line_results.loc[
        line_results["line_id"].isin(selected_line_ids),
        ["step", "line_id", "loading_percent"]
    ]

    # 只使用汇总表中标记为收敛的时刻
    successful_steps = summary_by_step.index[
        summary_by_step["converged"] == True
    ]

    history = history.loc[
        history["step"].isin(successful_steps)
    ]

    if history.duplicated(["step", "line_id"]).any():
        st.error("线路历史明细存在重复记录，无法绘制曲线。")

    else:
        # 每行是一个 step，每列是一条线路
        history_wide = history.pivot(
            index="step",
            columns="line_id",
            values="loading_percent"
        )

        # 补全汇总表里的所有 step，缺失数据保留为空
        history_wide = history_wide.reindex(
            index=summary_by_step.index,
            columns=selected_line_ids
        )

        # 时间标签同时保留 step，避免重名时间混淆
        time_axis = []

        for step in summary_by_step.index:
            label = summary_by_step.loc[step, "time"]
            time_axis.append(f"{label}（step {step}）")

        # 为每条选中的线路准备一条曲线
        curve_series = []

        for line_id in selected_line_ids:
            values = []

            for value in history_wide[line_id]:
                if pd.isna(value):
                    values.append(None)
                else:
                    values.append(float(value))

            curve_series.append({
                "name": f"线路 {line_id}",
                "type": "line",
                "data": values,
                "showSymbol": False,
                "connectNulls": False
            })

        # 配置曲线图的坐标轴、图例和提示
        curve_options = {
            "tooltip": {"trigger": "axis"},

            "legend": {
                "type": "scroll",
                "top": 0
            },

            "grid": {
                "top": 65,
                "left": 60,
                "right": 30,
                "bottom": 120,
                "containLabel": True
            },

            "xAxis": {
                "type": "category",
                "data": time_axis,
                "axisLabel": {
                    "rotate": 30,
                    "hideOverlap": True
                }
            },

            "yAxis": {
                "type": "value",
                "name": "负载率 / %",
                "scale": True
            },

            "series": curve_series
        }

        st.caption(
            "横轴保持原始 step 顺序；"
            "相同时间标签通过 step 区分。"
            "纵轴自动缩放，便于观察差异。"
        )

        st.echarts_chart(
            curve_options,
            key="line_loading_history",
            height=420
        )
# 至此，我们已经实现了能够从网页主动分析计算2016年任意一天的潮流并可视化线路负载曲线
#                       整体流程
# ┌──────────────────────────────────────────────────┐
# │                                                  │
# │  ① 浏览器网页                                    │
# │  选择日期、点击按钮、查看拓扑和曲线
# |    compute_date = st.date_input(...)             │
# │                │                                 │
# │                ▼                                 │
# │  ② Streamlit 网页程序                            │
# │  v5_dashboard_daily.py                           │
# │  接收你的操作，启动计算脚本                      │
# │                │                                 │
# │                ▼                                 │
# │  ③ 单日潮流计算程序                              │
# │  v5_daily_details.py                             │
# │  读取网络和负荷 → 逐时调用 pandapower
# | if st.button("开始计算", type="primary"):
# │                │                                 │
# │                ▼                                 │
# │  ④ 本机项目文件夹中的 CSV 结果                   │
# │  汇总表、母线明细表、线路明细表                  │
# │                │                                 │
# │                ▼                                 │
# │  ⑤ 网页再次读取 CSV                              │
# │  根据日期和 step 显示指标、拓扑和曲线            │
# │                                                  │
# └──────────────────────────────────────────────────┘
# 用户选择日期并点击计算后，网页程序通过子进程调用单日潮流脚本。
# 脚本读取 SimBench 网络和该日期的负荷 P/Q 时序，逐时调用 pandapower 计算，
# 并将汇总、母线和线路明细保存为 CSV。
# 网页再根据日期和原始 step 读取结果，展示设备指标、拓扑和线路全天变化曲线。


# 目前，在网页增加了增荷对比，可以在网页选择任意存在负荷的母线，任意时间进行增荷对比
