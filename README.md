# PCB Review

供 AI 使用的 PCB 设计审查 Skill。收录 [196 条中文规则](references/rules.json)，覆盖制板、布局布线、电源、回流、采样、保护和散热等 9 类问题。每条规则列出检查方法和参考资料。

AI 根据电路和工况判断适用范围。Python 脚本计算线宽、间距和去耦电容距离，也能核对测量数据。审查结果按规则统计，具体问题按位置列出。

## 在 AI 中使用

将仓库克隆到支持 `SKILL.md` 的工具所使用的技能目录，保留文件夹名 `pcb-review`。

```sh
git clone https://github.com/Kingslayer-bot/pcb-review.git
```

在工程中调用技能，例如：

> 使用 $pcb-review 审查这块板。先核对板厂工艺和器件要求，再检查线宽、铜间距和供电脚去耦。按优先级列出问题、位置、实测值与建议。缺少依据的项目单列。

也可以直接将 [SKILL.md](SKILL.md) 和仓库文件提供给能读取本地文件、执行 Python 的 AI。

## 运行示例

在仓库根目录使用 Python 3.10 或更高版本。以下示例只用标准库。

查找与 U1 的供电脚和返回脚同网的电容，按焊盘中心距排序。

```sh
python -B scripts/decoupling.py examples/pads.csv --chip U1 --pin 8 --ground 4
```

最近的匹配电容为 C1，供电端中心距为 1.5 mm。未指定上限时，距离判定为待确认。焊盘中心距与实际布线长度需分别检查。

用示例走线和测量数据生成审查表。输出目录 `demo` 须为新目录。

```sh
python -B scripts/review.py examples/tracks.csv --width 6mil --gap 0.1524mm --source 示例 --data examples/measurements.json --out demo
```

示例自动检查 7 项，3 项通过、3 项不通过、1 项待确认。查看 `demo/审查表.csv` 和 `demo/问题明细.csv`。其余未检查规则单独计入总表的待确认项。

## 检查自己的设计

- 支持嘉立创 EDA 专业版的 `.epcb2` 板文件、含 `.eprj3` 的工程目录，以及按[输入说明](references/inputs.md)导出的 CSV。
- 用板厂与设计要求替换示例限值和来源。1 mil 等于 0.0254 mm。
- 基础几何检查覆盖有网络的直线和普通通孔。双层或四层原生板可选用 Shapely 2.x 和 `--extended` 筛查焊盘、填充及铺铜。
- 按通过、不通过、待确认、不适用、待取舍汇总。程序只判定有输入依据的项目。制板前仍需执行完整的设计规则检查。

## 许可

[MIT](LICENSE)
