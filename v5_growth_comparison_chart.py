# V5:现在要准备把结果放进网页：选择一个指标后，网页显示增荷前后两条曲线和变化量曲线
# 这样就能通过鼠标查看每个时刻，而不用一直读终端数字
from pathlib import Path
import math

import pandas as pd
import streamlit as st


def prepare_values(data, column, valid_mask): # 把表格中的一列变为曲线数据
    """准备一条曲线的数据，无法使用的位置保留为空。"""

    numeric = pd.to_numeric(
        data[column],
        errors="coerce"
    )

    result = []

    for value, valid in zip(numeric, valid_mask):

        if not valid or pd.isna(value):
            result.append(None)

        elif not math.isfinite(float(value)):
            result.append(None)

        else:
            result.append(float(value))

    return result


def make_line(name, values, color, dashed=False):
    """生成一条 ECharts 折线的配置。"""

    return {
        "name": name,
        "type": "line",
        "data": values,

        "showSymbol": False,
        "connectNulls": False,

        "itemStyle": {
            "color": color
        },

        "lineStyle": {
            "width": 2,
            "color": color,
            "type": "dashed" if dashed else "solid",
        },
    }


def make_chart(time_axis, y_name, series, include_zero):
    """生成一张折线图的配置。"""

    return {
        "tooltip": {
            "trigger": "axis",
            "valueFormatter": "%.6f",
        },

        "legend": {
            "top": 0
        },

        "grid": {
            "top": 60,
            "left": 75,
            "right": 35,
            "bottom": 110,
            "containLabel": True,
        },

        "xAxis": {
            "type": "category",
            "data": time_axis,

            "axisLine": {
                "onZero": False
            },

            "axisLabel": {
                "rotate": 30,
                "hideOverlap": True
            },
        },

        "yAxis": {
            "type": "value",
            "name": y_name,
            "scale": not include_zero,
        },

        "series": series,
    }

# 下一步：读取案例并显示曲线
def show_growth_comparison(
    data_dir,
    selected_date,
    scenario_id
):
    """在网页中显示已保存的全天增荷对比。"""

    st.divider()
    st.subheader("增荷前后全天对比")

    st.caption(
        "当前案例：母线 23 的负荷 P/Q 同时增加 10%，"
        "观察线路 9；其他设备按网络初始设定。"
        "上方拓扑仍展示基准工况；本区域读取已保存结果。"
    )

    # 1. 根据网页选择的日期，寻找增荷结果文件
    growth_path = Path(data_dir) / (
        f"v5_growth_day_{selected_date}_"
        "bus23_line9_10pct.csv"
    )

    if not growth_path.is_file():
        st.info(
            f"{selected_date} 没有这个增荷案例的结果；"
            "请在上方选择已生成结果的日期。"
        )
        return

    growth_data = pd.read_csv(growth_path)

    # 2. 可供网页选择的三个指标
    metrics = {
        "母线 23 电压": (
            "bus_vm_pu",
            "p.u.",
            "p.u."
        ),

        "线路 9 负载率": (
            "line_loading_percent",
            "%",
            "百分点"
        ),

        "变压器 0 负载率": (
            "trafo0_loading_percent",
            "%",
            "百分点"
        ),
    }

    # 3. 检查结果表是否包含必要信息
    required = [
        "scenario_id",
        "date",
        "step",
        "time",
        "target_bus",
        "watch_line",
        "growth_percent",
        "base_converged",
        "growth_converged",
    ]

    for metric_key, _, _ in metrics.values():

        for prefix in ["base", "growth"]:
            required.append(
                f"{prefix}_{metric_key}"
            )

    missing = [
        col
        for col in required
        if col not in growth_data.columns
    ]

    if growth_data.empty or missing:
        st.error(
            f"增荷结果为空或缺少必要字段：{missing}"
        )
        return

    # 4. 检查 step 和案例信息
    steps = pd.to_numeric(
        growth_data["step"],
        errors="coerce"
    )

    invalid_steps = (
        steps.isna().any()
        or (steps % 1 != 0).any()
        or steps.duplicated().any()
        or not steps.is_monotonic_increasing
        or growth_data["time"].isna().any()
    )

    metadata_ok = (
        growth_data["scenario_id"].eq(scenario_id).all()
        and growth_data["date"].eq(selected_date).all()
        and growth_data["target_bus"].eq(23).all()
        and growth_data["watch_line"].eq(9).all()
        and growth_data["growth_percent"].eq(10).all()
    )

    if invalid_steps or not metadata_ok:
        st.error(
            "增荷结果的时间位置或案例信息不一致，请检查 CSV。"
        )
        return

    # 5. 记录两个工况的收敛状态
    base_ok = (
        growth_data["base_converged"].eq(True)
    )

    growth_ok = (
        growth_data["growth_converged"].eq(True)
    )

    both_ok = base_ok & growth_ok

    st.caption(
        f"时间位置：{len(growth_data)}；"
        f"两个工况均收敛：{int(both_ok.sum())}。"
        "无效或未收敛的位置在对应曲线上留空。"
    )

    # 6. 让用户在网页上选择观察指标
    metric_label = st.selectbox(
        "选择要比较的指标",
        list(metrics.keys()),
        key="growth_metric",
    )

    metric_key, unit, delta_unit = metrics[metric_label]

    # 7. 准备横轴：保留原始时间标签和 step
    time_axis = [
        f"{label}（step {int(step)}）"
        for label, step in zip(
            growth_data["time"],
            steps
        )
    ]

    # 8. 准备基准和增荷两条曲线
    base_values = prepare_values(
        growth_data,
        f"base_{metric_key}",
        base_ok
    )

    growth_values = prepare_values(
        growth_data,
        f"growth_{metric_key}",
        growth_ok
    )

    # 9. 根据两条有效曲线计算变化量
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
            "部分位置未收敛或数值缺失，曲线在这些位置断开。"
        )

    # 10. 画基准工况和增荷工况
    st.markdown("**基准与增荷工况**")

    st.caption(
        "上图纵轴自动缩放，便于看清两条曲线，"
        "不代表差异很大。"
    )

    comparison = make_chart(
        time_axis,
        f"{metric_label} / {unit}",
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
        comparison,
        key="growth_case_comparison",
        height=380,
    )

    # 11. 画变化量
    st.markdown(
        "**变化量：增荷工况 − 基准工况**"
    )

    st.caption(
        "负值表示增荷后数值降低；"
        "曲线只比较两个工况都有效的时刻。"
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
        key="growth_case_delta",
        height=340,
    )