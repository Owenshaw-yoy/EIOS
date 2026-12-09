# V5；现在我们已经做到了能够在网页中查看任意一个增荷躲避并分析
# 这一步是直接让程序告诉我们此时刻哪一个线路和母线的变化最大

import math
import pandas as pd
import streamlit as st

# 第一步：
# 选中同一个 step
#        ↓
# 按设备编号配对增荷前后数据
#        ↓
# 计算变化量并按变化幅度排序
def prepare_impact_table(
    case_dir, case_id, step, time_label,
    file_name, id_column, value_column, service_column
):
    """
    读取同一时间位置的设备明细，
    按设备编号配对基准工况和增荷工况。
    """

    # 读取该案例的母线或线路明细
    data = pd.read_csv(case_dir / file_name)

    # 这次分析需要用到的字段
    required = {
        "case_id",
        "step",
        "time",
        "state",
        "converged",
        id_column,
        value_column,
        service_column
    }

    # 线路还要检查线路端是否有断开的开关
    if file_name == "lines.csv":
        required.add("line_has_open_switch")

    missing = required - set(data.columns)

    if missing:
        raise ValueError(
            f"{file_name} 缺少字段：{sorted(missing)}"
        )

    # 只取选中 step 的全部设备记录
    current = data.loc[
        data["step"] == step
    ].copy()

    if current.empty:
        raise ValueError(
            f"{file_name} 没有 step {step} 的记录"
        )

    # 检查案例、时间和工况标记
    if (
        not current["case_id"].eq(case_id).all()
        or not current["time"].eq(time_label).all()
        or not current["state"].isin(
            ["base", "growth"]
        ).all()
    ):
        raise ValueError(
            f"{file_name} 的案例、时间或工况不一致"
        )

    # 设备编号转换为数字，并检查是否为整数
    ids = pd.to_numeric(
        current[id_column],
        errors="coerce"
    )

    if ids.isna().any() or (ids % 1 != 0).any():
        raise ValueError(
            f"{file_name} 存在无效的设备编号"
        )

    current[id_column] = ids.astype(int)

    # 同一个工况下，同一个设备只能出现一次
    if current.duplicated(
        ["state", id_column]
    ).any():
        raise ValueError(
            f"{file_name} 存在重复的设备记录"
        )

    # 当前明细中一共记录了多少个不同的设备编号
    recorded_count = current[id_column].nunique()

    # 把需要比较的指标转换为数字
    current[value_column] = pd.to_numeric(
        current[value_column],
        errors="coerce"
    )

    # 只保留收敛、在运且数值有效的记录
    valid = (
        current["converged"].eq(True)
        & current[service_column].eq(True)
        & current[value_column].map(math.isfinite)
    )

    # 线路端有断开开关时，不加入线路对比
    if file_name == "lines.csv":
        valid &= current["line_has_open_switch"].eq(False)

    # 取出基准工况
    base = current.loc[
        valid & current["state"].eq("base"),
        [id_column, value_column]
    ].rename(
        columns={value_column: "基准"}
    )

    # 取出增荷工况
    growth = current.loc[
        valid & current["state"].eq("growth"),
        [id_column, value_column]
    ].rename(
        columns={value_column: "增荷后"}
    )

    # 根据设备编号配对两个工况
    result = base.merge(
        growth,
        on=id_column,
        how="inner",
        validate="one_to_one"
    )

    # 变化量有正负，变化幅度用于排序
    result["变化量"] = (
        result["增荷后"] - result["基准"]
    )

    result["变化幅度"] = (
        result["变化量"].abs()
    )

    # 变化幅度从大到小排列；相同时按设备编号排列
    result = result.sort_values(
        ["变化幅度", id_column],
        ascending=[False, True]
    )

    return result, recorded_count

# 加入网页显示函数
def show_growth_impact(
    case_dir, case_id, step, time_label, both_converged
):
    """在网页上显示当前时刻的全网变化排名。"""

    st.subheader("全网变化定位")

    st.caption(
        f"时间：{time_label}（step {step}）。"
        "按变化量的绝对值排序；"
        "变化量 = 增荷后 − 基准。"
    )

    # 只有两个工况都收敛，才进行前后对比
    if not both_converged:
        st.warning(
            "该时刻至少一个工况未收敛，"
            "不能进行前后对比。"
        )
        return

    # 定义要分析的两类设备
    configurations = [
        (
            "母线电压",
            "buses.csv",
            "bus_id",
            "vm_pu",
            "bus_in_service",
            "母线",
            "p.u.",
            "%.9f"
        ),

        (
            "线路负载率",
            "lines.csv",
            "line_id",
            "loading_percent",
            "line_in_service",
            "线路",
            "%",
            "%.6f"
        )
    ]

    for (
        title,
        file_name,
        id_col,
        value_col,
        active_col,
        name,
        unit,
        fmt
    ) in configurations:

        st.write(f"**{title}变化幅度前 5 名**")

        try:
            ranking, recorded_count = prepare_impact_table(
                case_dir,
                case_id,
                step,
                time_label,
                file_name,
                id_col,
                value_col,
                active_col
            )

        except (
            OSError,
            ValueError,
            pd.errors.ParserError
        ) as error:
            st.error(
                f"无法生成{title}对比：{error}"
            )
            continue

        st.caption(
            f"该时刻明细中记录 {recorded_count} 个设备编号；"
            f"其中 {len(ranking)} 个具有可比较的两工况结果。"
        )

        if ranking.empty:
            st.info("没有可比较的设备结果。")
            continue

        # 负载率前后相减的单位是百分点
        difference_unit = (
            "百分点" if name == "线路" else "p.u."
        )

        # 取排序后的前 5 个设备
        table = ranking.head(5)[
            [id_col, "基准", "增荷后", "变化量"]
        ].rename(
            columns={
                id_col: name,
                "基准": f"基准 / {unit}",
                "增荷后": f"增荷后 / {unit}",
                "变化量": f"变化量 / {difference_unit}"
            }
        )

        number_format = st.column_config.NumberColumn(
            format=fmt
        )

        st.dataframe(
            table,
            column_config={
                f"基准 / {unit}": number_format,
                f"增荷后 / {unit}": number_format,
                f"变化量 / {difference_unit}": number_format
            },
            hide_index=True,
            width="stretch"
        )

    st.caption(
        "变化大不等于越限或风险最高；"
        "本表仅比较选中时刻，且未列入变压器。"
    )