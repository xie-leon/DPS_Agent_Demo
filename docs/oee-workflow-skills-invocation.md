# 制造运营应用能力工作台说明

当前系统只通过网页使用，不提供 CLI 工作流入口。

## 1. 启动方式

双击项目根目录下的：

```text
启动OEE系统.command
```

系统会打开一个终端窗口并启动网页服务。

访问地址：

```text
http://127.0.0.1:8765
```

关闭这个终端窗口，系统服务就会关闭。

## 2. 执行流程

```text
启动OEE系统.command
-> langgraph_app/web_server.py
-> 浏览器页面
-> 左侧选择应用能力
-> 右侧上方填写该能力需要的输入
-> 用户点击“运行”
-> langgraph_app/oee_graph.py
-> read_excel_source 节点调用 excel_report_reader_tool.invoke(...)
   OEE 损失报告只读取 work_order 表，也就是 设备生产工单统计报表.xlsx
-> run_oee_reasoning 节点在内存中执行 OEE 推理
-> load_outputs 节点把内存报告返回给浏览器
-> 右侧下方展示报告
```

## 3. 当前应用能力

当前已注册能力：

```text
OEE 损失报告
```

它的输入区在页面右侧上方，包含：

```text
数据源
Excel 目录
source_json
设备
开始时间
结束时间
```

输出报告在页面右侧下方展示。

右侧上方还会展示 `LangGraph 调度流程图`：

```text
START
-> initialize
-> read_excel_source 或 use_existing_source
-> run_oee_reasoning
-> load_outputs
-> END
```

运行后，页面会根据本次执行事件高亮实际走过的节点。

后续新增应用能力时，页面左侧会继续增加能力入口；每个能力可以拥有自己的输入表单和输出报告。

## 4. 数据与输出

本地会保留：

```text
outputs/oee_langgraph/tool_data/excel_reports.json
```

这是 Excel tool 读取后的标准数据包。

对于当前的 `OEE 损失报告` 能力，该数据包只包含：

```text
tables.work_order
```

对应源文件：

```text
素材文件/设备生产工单统计报表.xlsx
```

不会再本地生成：

```text
oee_reasoning_result.json
oee_reasoning_report.md
```

OEE 结构化结果和报告只在浏览器请求过程中以内存形式返回，并直接展示在页面上。

## 5. Tool 调用边界

Excel 读取能力封装在：

```text
tools.excel_report_reader.tool_impl.excel_report_reader_tool
```

生产工作流只能通过 LangGraph 节点调用：

```python
excel_report_reader_tool.invoke({
    "data_dir": "素材文件",
    "output_json": "outputs/oee_langgraph/tool_data/excel_reports.json",
    "requested_tables": ["work_order"]
})
```

OEE 推理能力封装在：

```text
skills.oee_reasoning_engine.scripts.oee_reasoning_engine.run_oee_reasoning_analysis
```

LangGraph 节点直接调用该函数，并把结果留在内存中返回给网页。

## 6. LangGraph 节点

```text
START
-> initialize
-> read_excel_source 或 use_existing_source
-> run_oee_reasoning
-> load_outputs
-> END
```

核心文件：

```text
langgraph_app/oee_graph.py
langgraph_app/web_server.py
tools/excel_report_reader/tool_impl.py
skills/oee_reasoning_engine/scripts/oee_reasoning_engine.py
```

## 7. 未来 API Tool 接入

未来新增 `oee_query_api` tool 时，只要输出与 `excel_report_reader` 一致的 `source_json`：

```text
source_type
generated_at
profile
warnings
tables.equipment
tables.work_order
tables.state_log
tables.defect
tables.inspection
tables.maintenance
```

后续 OEE 推理流程不用改。
