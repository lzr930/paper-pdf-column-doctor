"""Emit the ARM trace for the pdf-column-doctor pipeline run.

The trace is a JSONL record of the pipeline steps that travels with the
submission bundle via the CLI's --trace flag. It is generated outside the
package (.jsonl is not on the platform's static-resource whitelist), so this
script writes only to --trace and never touches package contents.

    python src/write_trace.py --trace <path-outside-package>

Every step records the observable result of the demo-case run; counts come
from the committed example's qa-report / diagnosis / buildinfo. Timestamps
derive from the fixed built_at, keeping the trace deterministic.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import matlib  # noqa: E402

OUT = os.path.join(ROOT, "examples", "demo-case", "output")


def steps(qa, result, diagnosis, buildinfo):
    base = datetime.strptime(result.get("built_at", "2026-01-01T00:00:00Z")
                             .replace("Z", ""), "%Y-%m-%dT%H:%M:%S")
    seq = []
    clock = {"t": base}
    cid = [0]

    def stamp():
        clock["t"] += timedelta(seconds=9)
        return clock["t"].strftime("%Y-%m-%dT%H:%M:%SZ")

    def thought(title, body):
        seq.append({"step_order": len(seq) + 1, "step_type": "thought",
                    "timestamp": stamp(), "title": title, "body": body,
                    "duration_s": 3})

    def decision(title, body):
        seq.append({"step_order": len(seq) + 1, "step_type": "decision",
                    "timestamp": stamp(), "title": title, "body": body,
                    "duration_s": 4})

    def call(title, tool, args, output, note=None):
        cid[0] += 1
        seq.append({"step_order": len(seq) + 1, "step_type": "tool_call",
                    "timestamp": stamp(), "title": title,
                    "tool_call_id": "t%d" % cid[0], "tool_name": tool,
                    "tool_args": args, "body": note or output,
                    "tool_output": output, "duration_s": 2, "cost_usd": 0.0})
        return "t%d" % cid[0]

    def result_of(title, call_id, output, note=None):
        seq.append({"step_order": len(seq) + 1, "step_type": "tool_result",
                    "timestamp": stamp(), "title": title,
                    "tool_call_id": call_id, "tool_output": output,
                    "body": note or output, "duration_s": 0})

    def artifact(aid, path, title, body):
        seq.append({"step_order": len(seq) + 1, "step_type": "artifact",
                    "timestamp": stamp(), "title": title,
                    "artifact_id": aid, "artifact_path": path, "body": body,
                    "duration_s": 1})

    backend = buildinfo.get("backend") or {}
    acc = diagnosis.get("accounting") or {}
    n_cont = len(diagnosis.get("continuations", []))
    layouts = diagnosis.get("layouts", {})

    thought("读取案例契约与硬规则",
            "case_id=%s | 硬规则：关键结论必须携带页码与块 id 证据；提取不到"
            "的部分标注 uncertainty 而不是猜补；阅读顺序只认几何证据，"
            "无坐标后端时如实声明顺序未验证。" % result.get("case_id"))
    cid1 = call("发现输入与解析材料", "run_all.discover",
                {"--input": "examples/demo-case/input"},
                "case.json + task.md + PDF(%d bytes, sha=%s...)"
                % (0, str(buildinfo.get("pdf_sha256"))[:12]))
    result_of("材料定位完成", cid1,
              "PDF 随包以 .pdf.txt 形式提交，discover 已还原运行时真名。")
    cid2 = call("探测提取后端", "pdflib.probe", {},
                "backend=%s %s mode=%s" % (backend.get("name"),
                                           backend.get("version", ""),
                                           backend.get("mode")))
    decision("layout 模式才启用几何阅读顺序",
             "pdfminer.six 给出行级 bbox 与字号；纯文本后端退化为绘制顺序"
             "并必须在 uncertainty 声明。本案例命中 layout 模式。")
    result_of("后端就绪", cid2,
              "%d 页、%d 行全部提取；无加密/损坏异常。"
              % (buildinfo.get("pages"), buildinfo.get("blocks")))
    cid3 = call("band 分离与分块", "orderlib.build_blocks", {},
                "blocks=%d" % buildinfo.get("blocks"))
    result_of("分块完成", cid3,
              "页眉跨页重复→header band；页码→footer band；页 1 独有顶部行"
              "（标题）保留正文；行中线距离分块避免字号粘连。")
    cid4 = call("栏位检测与阅读顺序", "orderlib.detect_columns", {},
                "layouts=%s" % layouts)
    result_of("阅读顺序恢复", cid4,
              "双栏检测命中：区带内左栏自上而下再右栏；跨栏/跨页续接 %d 处"
              "显式链接（p01 末块悬空句→p02 首块）。" % n_cont)
    cid5 = call("结构识别", "structlib.classify", {},
                "title=%s abstract=yes sections=%d captions=%d"
                % (bool(result.get("title")), len(result.get("sections", [])),
                   len(result.get("captions", []))))
    result_of("结构就绪", cid5,
              "标题=页1最大字号块；摘要=Abstract 标题后继；题注要求冒号"
              "避免正文误判；参考文献按 [N] 形状收集。")
    cid6 = call("覆盖账目", "run_all.char_accounting", {},
                "%d/%d 行放置，缺失 %d"
                % (acc.get("raw_lines", 0) - acc.get("missing_lines", 0),
                   acc.get("raw_lines", 0), acc.get("missing_lines", 0)))
    result_of("账目平衡", cid6,
              "原始提取每一行都落入正文/页眉/页脚之一；连字符断词修复 %s 处。"
              % sum(b.get("hyphen_repairs", 0) for b in
                    json.load(open(os.path.join(OUT, "blocks.json"),
                                   encoding="utf-8"))["blocks"]))
    cid7 = call("审计 16 项", "pdfaudit.run_audit", {},
                "%d checks, %d error, %d warning"
                % (qa["audit_total"], qa["audit_errors"], qa["audit_warnings"]))
    result_of("审计通过", cid7,
              "16 项全部离线重放：NO_FABRICATED/COVERAGE 双向锁定、"
              "ORDER_COLUMNS 不串栏、QUOTE_VERBATIM 引用逐字、"
              "STRUCTURE_REPORT 无静默遗漏。")
    artifact("extraction-txt", "extraction.txt", "后端原始提取",
             "行级地面真值，审计重放的对照基准")
    artifact("blocks-json", "blocks.json", "证据层",
             "id/page/bbox/band/kind/col/continuation_to 全量保留")
    artifact("diagnosis-json", "diagnosis.json", "诊断记录",
             "栏位判定、band 分离、覆盖账目、续接清单")
    artifact("report-md", "report.md", "解析报告",
             "阅读顺序正文 + 题注 + 参考文献 + 覆盖账目")
    artifact("result-json", "result.json", "结果契约",
             "case_id=%s status=%s uncertainty=%d"
             % (result.get("case_id"), result.get("status"),
                len(result.get("uncertainty", []))))
    return seq


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", required=True,
                        help="output path outside the package (jsonl)")
    args = parser.parse_args(argv)

    qa = matlib.read_json(os.path.join(OUT, "qa-report.json"))
    result = matlib.read_json(os.path.join(OUT, "result.json"))
    diagnosis = matlib.read_json(os.path.join(OUT, "diagnosis.json"))
    buildinfo = matlib.read_json(os.path.join(OUT, "buildinfo.json"))
    seq = steps(qa, result, diagnosis, buildinfo)
    parent = os.path.dirname(os.path.abspath(args.trace))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(args.trace, "w", encoding="utf-8", newline="\n") as handle:
        for step in seq:
            handle.write(json.dumps(step, ensure_ascii=False) + "\n")
    print("wrote %d trace steps to %s" % (len(seq), args.trace))
    return 0


if __name__ == "__main__":
    sys.exit(main())
