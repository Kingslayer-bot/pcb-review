# 输入说明

KiCad .kicad_pcb 可直接检查直线和普通通孔。圆弧、铺铜及焊盘另查。去耦测距请提供焊盘表。

走线表见 [tracks.csv](../examples/tracks.csv)。同一行坐标和线宽使用同一单位，支持 mil 与 mm。1 mil 等于 0.0254 mm。几何脚本只比较同层异网的直线与普通通孔，单次执行使用同一组限值。CSV 只代表表内直线。

焊盘表见 [pads.csv](../examples/pads.csv)。使用统一原点和绝对中心坐标，每行一个引脚。原生文件中无法可靠还原的底面或重复焊盘要单独核实。

可选参数用于 scripts/review.py。

- `--extended` 用已安装的 Shapely 2.x 对嘉立创双层或四层原生板增加焊盘、填充及铺铜检查。特殊焊盘、镜像、近似圆弧和铺铜边界需复核。
- `--manual review.csv` 输入人工审查记录。首行是 `编号,检查项目,要求,检查记录,结果`。编号和名称须与规则库相同，结果为空时跳过。自动不通过保留原判。人工表和测量数据按单板输入。
- `--data examples/measurements.json` 输入数值或专项数据。以下命令仅用于运行示例。

~~~sh
python -B scripts/review.py examples/tracks.csv --width 6mil --gap 6mil --source 示例 --data examples/measurements.json --out demo
~~~

示例会识别 5 mil 窄线与 4 mil 间距。自动检查 7 项，通过 3 项，不通过 3 项，待确认 1 项。

## 测量与专项检查

复制“examples/measurements.json”。删去不用的条目，填写自己的数据，保存为 UTF-8 JSON。
“测量”与“专项”可单独提供。每个编号只出现一次。依据要能找到对应的测量记录。
测量范围填 [下界,上界]，包含测量误差和所要求工况的变化。确定值可填两个相同的数。
整个范围符合要求才通过，整个范围超限则不通过，其余待确认。
例如温升为 [29,31] K，上限为 30 K，结果为待确认。

~~~text
下限项目                     单位
PCB-024 成品导体宽度          mil 或 mm
PCB-093 频谱余量              dB
PCB-173 最低整板效率          %
PCB-186 设计结温余量          K
PCB-187 样机结温余量          K

上限项目                     单位
PCB-026 最大直流压降          mV
PCB-027 导体损耗              W
PCB-030 导体温升              K
PCB-059 自举走线长度          mil 或 mm
PCB-084 未解决的回流断点      处，限值为 0
PCB-110 差分线时差绝对值      ps
PCB-114 最长残桩              mil 或 mm
PCB-118 阻抗超出容差的幅度    Ω，限值为 0
PCB-141 并联测流误差绝对值    %
PCB-143 校准误差绝对值        %
PCB-178 最大电压偏差绝对值    mV
PCB-179 恢复时间              μs
~~~

“examples/measurements.json”还演示两项计算。
PCB-129 仅检查指定频点的二端口散射矩阵。复数用字符串，如 "0.2+0.1j"。误差指最大功率比的不确定度。
PCB-196 按手册先从公差算出每个器件允许的冷板高度区间，再填可选高度和余量，统一用 mm。

“examples/ports.json”演示三项检查。
PCB-020 terminals 列出全部端子，end_sides 标明两端，expected_pairs 给出计划配对。
observations 每行填两个端子、实测是否导通、记录号。两端离板，含空位，每两个端子测一次。
PCB-034 demand_A 为独立总电流。positive 和 return 分别表示供电和返回。
shared_derated_A 为共用段降额后的额定值。每条支路填写实测 current_A 和降额后 derated_A。
PCB-181 仅计算直流。输入各端相对同一参考点的 voltage_V，以及沿各自供电、返回方向的 current_A。
kcl_budget_A 为预先确定的电流守恒允许偏差。单位 A。各支路编号全局唯一。
identity 依次填写设计版本、夹具、工作条件和测量时间段。
proof 中 confirmed 只在确有依据时填 true，evidence 填对应记录号。缺少记录时请先补测。
依次确认线束两端离板、夹具、观察方向、通断判据及扫描完整性。
电流测量需确认全部供回路径、无旁路、方向、同时测量、误差范围和预定限值。
载流检查另确认降额条件一致，功率检查另确认电压参考相同。
专项通过只表示给定数据满足该项计算条件。
