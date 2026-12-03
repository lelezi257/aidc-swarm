# 复验报告 · InferenceRequestFailed（OPS-cac29f1dffe04775b2cbe9f28b2c02f5）

## 1. 复验结论

**成功返回。** 在 restore 动作（seq 126）执行后，通过本案授权的 `customer-inference/live-completion` 绑定实际发起了一次新的推理补全请求，观测到 HTTP 200 与 `success: true`，模型返回了非空生成文本。

## 2. 执行溯源

| 项 | 值 |
| --- | --- |
| 案件 ID | OPS-cac29f1dffe04775b2cbe9f28b2c02f5 |
| 本次任务 request_id | req_b947d369d1af41a1ba6621b1d9a127fd |
| execution_id | exe_bc4c28cab85d41d69fae858bba86ef8c |
| 告警 | InferenceRequestFailed，首次触发 2026-12-03T07:57:20.630000+00:00 |
| 告警对象 | inference-probe:8080 / job=customer-inference / ns=aidc-inference / service=inference / P2 |
| 前置动作 | action id `e57963bc6f717c030976c51355855f6b68fd8d13a63064d2983a38cfa87d9f1e`，binding=restore，seq 126，范围 `aidc-inference/inference`，执行者 admin，state=executed |
| 复验绑定 | `customer-inference` / `live-completion`，method=`verify_completion`，scope=`aidc-inference/inference` |
| 证据读取序号 | `read_started_after_seq` = 142（> restore 的 seq 126，即本次读取发生在该恢复动作之后） |
| 证据 sha256 | `e7c1a8680d5e5cf5e864bdb19471e6606654bee0ac7027d2fece84ab927ebed4` |

## 3. 本次实测观测值

以下为本次调用返回的原始字段，未做改写：

| 观测项 | 实测值 |
| --- | --- |
| HTTP 状态码 | **200** |
| 是否成功 | **true** |
| 生成文本 | `" a canvas of colors,"`（按原样记录，含首部空格与尾部逗号） |
| 请求 ID（completion_id） | `chatcmpl-WyPWQKeBMySPUYkTfEWnB81IkScly6IX` |
| 采样时间（原始值） | `1796284719.0073104`（epoch 秒） |
| 采样时间（换算 UTC） | **2026-12-03T07:58:39.007Z** |
| 接口错误标记 | `isError: false` |

## 4. 时间线对照

- 2026-12-03T07:57:20.630Z — 告警首次触发
- 2026-12-03T07:58:24.977Z — 本次任务接收
- seq 126 — admin 执行 restore（0 → 1 副本）
- **2026-12-03T07:58:39.007Z — 本次实测补全请求完成（HTTP 200）**

## 5. 观测边界与说明

1. 本报告仅包含本次调用真实返回的数据，未复用或推断任何历史复验结果；本次共发起 1 次补全请求。
2. `sampled_at` 以 epoch 秒形式返回，UTC 时间为换算所得；换算基于 2026-12-03T00:00:00Z 的纪元基准。
3. 生成文本 `" a canvas of colors,"` 为单调用的字面输出，本报告不对其语义质量或是否为完整句子作评价；单次成功样本也不能排除偶发失败，若需稳定性结论应另行做多次连续采样。
4. 证据中未提供模型权重版本、副本实际就绪数（replicas ready）、Pod 事件或探针侧指标，因此本报告不对 Deployment 就绪状态或告警是否彻底根除作断言。
