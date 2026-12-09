# V5:目前程序已经保存了同一天内所有母线、线路和变压器的基准与增荷结果
# 现在准备开始接入网页
# 网页输入日期、增荷母线、增荷比例
#                   │
#                   ▼
#       调用 v5_growth_all_devices.py
#                   │
#                   ▼
#        保存该案例的四张结果表
#                   │
#                   ▼
#        网页读取已保存的案例
#                   │
#                   ▼
#       选择母线 / 线路 / 变压器
#                   │
#                   ▼
#        查看单时刻数值和全天曲线
# 上述为网页流程

# 导入工具，读取可增荷母线和已有案例
from datetime import date
from pathlib import Path

import math
import subprocess
import sys

import pandas as pd
import simbench as sb
import streamlit as st


# 复用我们之前写好的曲线函数
from v5_growth_comparison_chart import (
    prepare_values,
    make_line,
    make_chart,
)
from v5_growth_impact import show_growth_impact

@st.cache_data(show_spinner=False)
def load_growth_buses(scenario_id):
    """找到接有在运负荷的在运母线。"""

    net = sb.get_simbench_net(scenario_id)

    active_buses = net.bus.index[
        net.bus["in_service"]
    ]

    mask = (
        net.load["in_service"]
        & net.load["bus"].isin(active_buses)
    )

    return sorted(
        int(bus)
        for bus in net.load.loc[mask, "bus"].unique()
    )


def find_growth_cases(cases_root, scenario_id):
    """查找四张结果表完整的增荷案例。"""

    cases = {}
    incomplete = 0

    names = [
        "summary.csv",
        "buses.csv",
        "lines.csv",
        "trafos.csv",
    ]

    if not cases_root.is_dir():
        return cases, incomplete

    for folder in sorted(cases_root.iterdir()):

        if not folder.is_dir():
            continue

        if not all(
            (folder / name).is_file()
            for name in names
        ):
            incomplete += 1
            continue

        try:
            first = pd.read_csv(
                folder / "summary.csv",
                nrows=1
            ).iloc[0]

            if first["case_id"] != folder.name:
                incomplete += 1
                continue

            if first["scenario_id"] != scenario_id:
                continue

            cases[folder.name] = (
                f"{first['date']} · "
                f"母线 {int(first['target_bus'])} · "
                f"增荷 {float(first['growth_percent']):g}%"
            )

        except (
            OSError,
            ValueError,
            IndexError,
            KeyError,
            pd.errors.ParserError
        ):
            incomplete += 1

    return cases, incomplete

# 下一步：从网页提交增荷计算
def show_growth_form(data_dir, scenario_id):
    """显示输入表单，并在提交时启动增荷计算。"""

    buses = load_growth_buses(scenario_id)

    if not buses:
        st.warning(
            "当前网络没有接有在运负荷的在运母线。"
        )
        return

    default_index = (
        buses.index(23)
        if 23 in buses
        else 0
    )

    # 把三个输入放入同一个表单
    with st.form("growth_input_form"):

        a, b, c = st.columns(3)

        with a:
            selected_date = st.date_input(
                "增荷日期",
                value=date(2016, 3, 10),
                min_value=date(2016, 1, 1),
                max_value=date(2016, 12, 31),
                key="growth_date",
            )

        with b:
            target_bus = st.selectbox(
                "增荷母线",
                buses,
                index=default_index,
                key="growth_target_bus",
            )

        with c:
            growth_pct = st.number_input(
                "P/Q 增加比例 / %",
                min_value=0.0,
                value=10.0,
                step=5.0,
                key="growth_percent",
            )

        submitted = st.form_submit_button(
            "计算增荷案例",
            type="primary"
        )

    # 未点击提交按钮时，不运行计算
    if not submitted:
        return

    if not math.isfinite(float(growth_pct)):
        st.error(
            "增荷百分比必须为有限数值。"
        )
        return

    growth_pct = float(growth_pct)

    if growth_pct == 0:
        growth_pct = 0.0

    date_text = selected_date.isoformat()

    # 与计算程序中的案例编号保持一致
    case_id = (
        f"{scenario_id}_{date_text}_"
        f"bus{target_bus}_{growth_pct}pct"
    )

    case_dir = (
        Path(data_dir)
        / "v5_growth_cases"
        / case_id
    )

    needed = [
        "summary.csv",
        "buses.csv",
        "lines.csv",
        "trafos.csv",
    ]

    # 同名案例存在时不覆盖
    if case_dir.exists():

        if all(
            (case_dir / name).is_file()
            for name in needed
        ):
            st.info(
                "该案例已有结果，已切换查看；"
                "本次没有覆盖。"
            )

            st.session_state[
                "growth_case_selection"
            ] = case_id

        else:
            st.warning(
                "该案例目录已存在，但结果文件不完整；"
                "请先检查。"
            )

        return

    script = (
        Path(data_dir)
        / "v5_growth_all_devices.py"
    )

    if not script.is_file():
        st.error(
            "没有找到 v5_growth_all_devices.py。"
        )
        return

    # 通过子进程启动你之前写好的计算程序
    with st.spinner(
        "正在计算全天增荷对比，请稍候……"
    ):
        completed = subprocess.run(
            [
                sys.executable,
                str(script),
                date_text,
                str(target_bus),
                str(growth_pct),
            ],
            cwd=str(data_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    if completed.returncode != 0:
        st.error(
            "增荷计算失败；如果已有部分结果，"
            "请先检查案例目录。"
        )

        st.code(
            completed.stderr or completed.stdout,
            language="text"
        )

        return

    if not all(
        (case_dir / name).is_file()
        for name in needed
    ):
        st.error(
            "程序结束，但没有找到完整的四张结果表，"
            "请检查。"
        )
        return

    st.success("增荷案例已计算并保存。")

    # 让下方案例选择框自动切换到新结果
    st.session_state[
        "growth_case_selection"
    ] = case_id

    with st.expander("查看计算输出"):
        st.code(
            completed.stdout,
            language="text"
        )

# 下一步：读取案例，选择任意设备并绘图
def show_growth_case(data_dir, case_id, scenario_id):
    """读取一个案例，并显示所选设备的前后对比。"""

    case_dir = (
        Path(data_dir)
        / "v5_growth_cases"
        / case_id
    )

    summary = pd.read_csv(
        case_dir / "summary.csv"
    )

    # 1. 检查案例汇总
    required_summary = [
        "case_id",
        "scenario_id",
        "date",
        "step",
        "time",
        "target_bus",
        "growth_percent",
        "base_converged",
        "growth_converged",
    ]

    missing = [
        col
        for col in required_summary
        if col not in summary.columns
    ]

    if summary.empty or missing:
        st.error(
            f"案例汇总为空或缺少字段：{missing}"
        )
        return

    steps = pd.to_numeric(
        summary["step"],
        errors="coerce"
    )

    invalid = (
        steps.isna().any()
        or (steps % 1 != 0).any()
        or steps.duplicated().any()
        or not steps.is_monotonic_increasing
        or summary["time"].isna().any()
        or not summary["case_id"].eq(case_id).all()
        or not summary["scenario_id"].eq(scenario_id).all()
        or any(
            summary[col].nunique(dropna=False) != 1
            for col in [
                "date",
                "target_bus",
                "growth_percent"
            ]
        )
        or not summary["base_converged"].isin(
            [True, False]
        ).all()
        or not summary["growth_converged"].isin(
            [True, False]
        ).all()
    )

    if invalid:
        st.error(
            "案例汇总的时间、状态或案例信息不一致。"
        )
        return

    summary["step"] = steps.astype(int)

    by_step = summary.set_index("step")

    both = (
        by_step["base_converged"]
        & by_step["growth_converged"]
    )

    st.caption(
        f"案例日期：{summary['date'].iloc[0]}；"
        f"增荷母线：{int(summary['target_bus'].iloc[0])}；"
        f"增荷比例："
        f"{float(summary['growth_percent'].iloc[0]):g}%；"
        f"时间位置：{len(summary)}；"
        f"两个工况均收敛：{int(both.sum())}。"
    )

    # 2. 定义不同设备可以查看的指标
    configs = {
        "母线": (
            "buses.csv",
            "bus_id",
            {
                "电压 / p.u.": (
                    "vm_pu", "p.u.", "p.u."
                ),
                "电压 / kV": (
                    "v_kv", "kV", "kV"
                ),
            },
        ),

        "线路": (
            "lines.csv",
            "line_id",
            {
                "负载率 / %": (
                    "loading_percent", "%", "百分点"
                ),
                "from 端有功 / MW": (
                    "p_from_mw", "MW", "MW"
                ),
                "to 端有功 / MW": (
                    "p_to_mw", "MW", "MW"
                ),
                "from 端无功 / Mvar": (
                    "q_from_mvar", "Mvar", "Mvar"
                ),
                "to 端无功 / Mvar": (
                    "q_to_mvar", "Mvar", "Mvar"
                ),
                "有功损耗 / MW": (
                    "pl_mw", "MW", "MW"
                ),
                "电流 / kA": (
                    "i_ka", "kA", "kA"
                ),
            },
        ),

        "变压器": (
            "trafos.csv",
            "trafo_id",
            {
                "负载率 / %": (
                    "loading_percent", "%", "百分点"
                ),
                "高压侧有功 / MW": (
                    "p_hv_mw", "MW", "MW"
                ),
                "低压侧有功 / MW": (
                    "p_lv_mw", "MW", "MW"
                ),
                "高压侧无功 / Mvar": (
                    "q_hv_mvar", "Mvar", "Mvar"
                ),
                "低压侧无功 / Mvar": (
                    "q_lv_mvar", "Mvar", "Mvar"
                ),
            },
        ),
    }

    # 3. 选择设备类型，读取相应明细表
    kind = st.radio(
        "选择观察设备类型",
        list(configs),
        horizontal=True,
        key="growth_device_type",
    )

    file_name, id_column, metrics = configs[kind]

    details = pd.read_csv(
        case_dir / file_name
    )

    required_detail = [
        "case_id",
        "step",
        "time",
        "state",
        "converged",
        id_column
    ]

    missing = [
        col
        for col in required_detail
        if col not in details.columns
    ]

    if details.empty or missing:
        st.error(
            f"设备明细为空或缺少字段：{missing}"
        )
        return

    if not details["case_id"].eq(case_id).all():
        st.error(
            "设备明细不属于当前案例。"
        )
        return

    # 4. 从明细中获得可以选择的设备编号
    device_numbers = pd.to_numeric(
        details[id_column],
        errors="coerce"
    )

    if (
        device_numbers.isna().any()
        or (device_numbers % 1 != 0).any()
    ):
        st.error("设备编号缺失或无效。")
        return

    details[id_column] = (
        device_numbers.astype(int)
    )

    device_ids = sorted(
        details[id_column].unique().tolist()
    )

    if kind == "母线":
        preferred = int(
            summary["target_bus"].iloc[0]
        )

    elif kind == "线路":
        preferred = 9

    else:
        preferred = 0

    default_index = (
        device_ids.index(preferred)
        if preferred in device_ids
        else 0
    )

    device_id = st.selectbox(
        f"选择观察的{kind}",
        device_ids,
        index=default_index,
        key=f"growth_device_{kind}",
    )

    metric_label = st.selectbox(
        "选择查看指标",
        list(metrics),
        key=f"growth_metric_{kind}",
    )

    field, unit, delta_unit = metrics[metric_label]

    if field not in details.columns:
        st.error(
            f"设备结果缺少字段：{field}"
        )
        return

    # 5. 只取当前选中设备的全部时间记录
    history = details.loc[
        details[id_column] == device_id
    ].copy()

    history["step"] = pd.to_numeric(
        history["step"],
        errors="coerce"
    )

    if (
        history["step"].isna().any()
        or history.duplicated(["step", "state"]).any()
        or not history["step"].isin(by_step.index).all()
        or not history["state"].isin(
            ["base", "growth"]
        ).all()
        or not history["time"].eq(
            history["step"].map(by_step["time"])
        ).all()
        or not history["converged"].isin(
            [True, False]
        ).all()
    ):
        st.error(
            "设备明细的时间、工况或收敛状态不一致。"
        )
        return

    # 线路两端 P/Q 的符号说明
    if kind == "线路":

        first = history.iloc[0]

        line_info = {
            "from_bus",
            "to_bus",
            "line_has_open_switch"
        }

        if line_info.issubset(history.columns):

            open_text = (
                "有"
                if first["line_has_open_switch"] == True
                else "无"
            )

            st.caption(
                f"线路 {device_id}："
                f"from 母线 {int(first['from_bus'])}，"
                f"to 母线 {int(first['to_bus'])}；"
                f"线路端断开开关：{open_text}。"
                "两端 P/Q 均以从该端母线流入线路为正。"
            )

    # 6. 按 step 对齐某个工况的数据
    def get_values(state):

        part = history.loc[
            history["state"] == state
        ].set_index("step")

        aligned = part.reindex(by_step.index)

        allowed = (
            by_step[f"{state}_converged"].eq(True)
            & aligned["converged"].eq(True)
        )

        return prepare_values(
            aligned,
            field,
            allowed
        )

    base_values = get_values("base")
    growth_values = get_values("growth")

    # 7. 计算变化量
    delta_values = []

    for base_value, growth_value in zip(
        base_values,
        growth_values
    ):
        if base_value is None or growth_value is None:
            delta_values.append(None)

        else:
            difference = growth_value - base_value

            delta_values.append(
                difference
                if math.isfinite(difference)
                else None
            )

    if any(
        value is None
        for value in (
            base_values
            + growth_values
            + delta_values
        )
    ):
        st.warning(
            "部分时间位置未收敛、无设备结果或数据缺失；"
            "曲线保留断点。"
        )

    # 8. 选择一个时间位置，显示三个数值
    step_list = by_step.index.tolist()

    time_axis = [
        f"{by_step.loc[step, 'time']}（step {step}）"
        for step in step_list
    ]

    selected_step = st.selectbox(
        "选择案例中的时间位置",
        step_list,
        format_func=lambda step: (
            f"{by_step.loc[step, 'time']}（step {step}）"
        ),
        key=f"growth_step_{case_id}",
    )

    show_growth_impact(
        case_dir=case_dir,
        case_id=case_id,
        step=selected_step,
        time_label=by_step.loc[selected_step, "time"],
        both_converged=bool(both.loc[selected_step])
    )

    # 展示当前时间位置的增荷输入
    input_columns = [
        "base_input_p_mw",
        "growth_input_p_mw",
        "base_input_q_mvar",
        "growth_input_q_mvar",
    ]

    with st.expander("查看该时刻的增荷输入 P/Q"):

        if not all(
            col in by_step.columns
            for col in input_columns
        ):
            st.info(
                "当前案例缺少完整的增荷输入数据。"
            )

        else:
            input_row = by_step.loc[selected_step]

            input_table = pd.DataFrame(
                {
                    "增荷前": [
                        input_row["base_input_p_mw"],
                        input_row["base_input_q_mvar"],
                    ],

                    "增荷后": [
                        input_row["growth_input_p_mw"],
                        input_row["growth_input_q_mvar"],
                    ],
                },
                index=[
                    "有功 P / MW",
                    "无功 Q / Mvar"
                ],
            )

            input_table["增加量"] = (
                input_table["增荷后"]
                - input_table["增荷前"]
            )

            number_format = (
                st.column_config.NumberColumn(
                    format="%.6f"
                )
            )

            st.dataframe(
                input_table,
                column_config={
                    "增荷前": number_format,
                    "增荷后": number_format,
                    "增加量": number_format,
                },
                width="stretch",
            )

            st.caption(
                "这是目标母线上所有在运负荷的输入 P/Q 总和；"
                "这里的增加量不是某条线路的潮流。"
            )

    position = step_list.index(selected_step)

    def display_value(value, suffix):

        if value is None:
            return "无结果"

        return f"{value:.6f} {suffix}"

    a, b, c = st.columns(3)

    a.metric(
        "基准工况",
        display_value(
            base_values[position],
            unit
        )
    )

    b.metric(
        "增荷工况",
        display_value(
            growth_values[position],
            unit
        )
    )

    c.metric(
        "变化量",
        display_value(
            delta_values[position],
            delta_unit
        )
    )

    # 9. 显示全天前后对比曲线
    st.caption(
        "基准和增荷曲线的纵轴自动缩放；"
        "请结合数值判断影响大小。"
    )

    chart = make_chart(
        time_axis,
        f"{kind} {device_id} · {metric_label}",
        [
            make_line(
                "基准工况",
                base_values,
                "#2563EB"
            ),

            make_line(
                "增荷工况",
                growth_values,
                "#D97706",
                dashed=True
            ),
        ],
        include_zero=False,
    )

    st.echarts_chart(
        chart,
        key="growth_any_device_compare",
        height=380
    )

    # 10. 显示变化量曲线
    st.caption(
        "变化量 = 增荷工况 − 基准工况；"
        "负值表示所选指标降低。"
    )

    delta_chart = make_chart(
        time_axis,
        f"变化量 / {delta_unit}",
        [
            make_line(
                "变化量",
                delta_values,
                "#0F766E"
            )
        ],
        include_zero=True,
    )

    st.echarts_chart(
        delta_chart,
        key="growth_any_device_delta",
        height=340
    )

# 下一步：把输入和查询组织成一个网页区域
def show_growth_workspace(data_dir, scenario_id):
    """显示增荷计算、案例选择和设备查询。"""

    st.divider()

    st.header("增荷案例计算与查询")

    st.caption(
        "增荷位置与观察设备可以不同。"
        "选择日期、接有在运负荷的母线和增荷比例；"
        "P/Q 按相同比例增加，其他设备使用网络初始设定。"
    )

    # 上半部分：输入参数并计算
    show_growth_form(
        data_dir,
        scenario_id
    )

    # 查找已保存案例
    cases_root = (
        Path(data_dir)
        / "v5_growth_cases"
    )

    cases, incomplete = find_growth_cases(
        cases_root,
        scenario_id
    )

    if incomplete:
        st.warning(
            f"有 {incomplete} 个案例结果不完整或无法读取，"
            "未加入列表。"
        )

    if not cases:
        st.info(
            "还没有完整增荷案例，请先计算。"
        )
        return

    # 如果之前选中的案例已不在列表中，清除旧选择
    if (
        "growth_case_selection" in st.session_state
        and st.session_state["growth_case_selection"] not in cases
    ):
        del st.session_state["growth_case_selection"]

    # 下半部分：选择已有案例并查询
    case_id = st.selectbox(
        "选择已有增荷案例",
        list(cases),
        format_func=lambda item: cases[item],
        key="growth_case_selection",
    )

    st.caption(
        "下方曲线来自所选增荷案例；"
        "原有拓扑图仍显示它自己选择的基准日期和时刻。"
    )

    show_growth_case(
        data_dir,
        case_id,
        scenario_id
    )