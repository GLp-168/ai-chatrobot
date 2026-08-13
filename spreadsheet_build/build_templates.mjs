import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const outputDir = "E:/Items/ai-chatrobot/outputs/019ff51e-f5ef-7191-93f2-58394a136579";
await fs.mkdir(outputDir, { recursive: true });

const wb = Workbook.create();

const colors = {
  navy: "#1F4E78",
  teal: "#0F766E",
  tealLight: "#E7F3F2",
  blueLight: "#EAF3F8",
  yellow: "#FFF7D6",
  gray: "#F3F5F7",
  grayText: "#5B6573",
  border: "#C9D3DD",
  white: "#FFFFFF",
  orange: "#F59E0B",
};

const listValues = {
  status: ["草稿", "评审中", "已批准", "暂不执行", "已关闭"],
  priority: ["高", "中", "低"],
  yesNo: ["是", "否", "不适用"],
  decision: ["同意执行", "修改后执行", "暂不执行", "驳回"],
  approvalHandling: ["保留", "合并审批", "按金额分级审批", "改为系统自动校验", "改为事后抽查", "取消"],
  changeReason: ["法规要求", "客户要求", "财务政策", "管理制度调整", "业务效率", "临时特殊情况", "其他"],
  changeHandling: ["立即实施", "纳入下一版本", "临时人工处理", "暂不实施"],
};

function setBase(sheet, lastRow = 60) {
  sheet.showGridLines = false;
  sheet.getRange(`A1:H${lastRow}`).format.font = { name: "Microsoft YaHei", size: 10, color: "#1F2937" };
  const widths = { A: 18, B: 18, C: 18, D: 18, E: 18, F: 18, G: 18, H: 18 };
  for (const [col, width] of Object.entries(widths)) sheet.getRange(`${col}:${col}`).format.columnWidth = width;
  sheet.getRange(`A1:H${lastRow}`).format.verticalAlignment = "center";
}

function title(sheet, text, note) {
  sheet.mergeCells("A1:H1");
  sheet.getRange("A1").values = [[text]];
  sheet.getRange("A1:H1").format = {
    fill: colors.navy,
    font: { bold: true, color: colors.white, size: 16, name: "Microsoft YaHei" },
    horizontalAlignment: "center",
    verticalAlignment: "center",
  };
  sheet.getRange("A1:H1").format.rowHeight = 30;
  sheet.mergeCells("A2:H2");
  sheet.getRange("A2").values = [[note]];
  sheet.getRange("A2:H2").format = {
    fill: colors.blueLight,
    font: { color: colors.grayText, italic: true, size: 10, name: "Microsoft YaHei" },
    wrapText: true,
    verticalAlignment: "center",
  };
  sheet.getRange("A2:H2").format.rowHeight = 28;
}

function section(sheet, row, text) {
  sheet.mergeCells(`A${row}:H${row}`);
  sheet.getRange(`A${row}`).values = [[text]];
  sheet.getRange(`A${row}:H${row}`).format = {
    fill: colors.tealLight,
    font: { bold: true, color: colors.teal, size: 11, name: "Microsoft YaHei" },
    borders: { preset: "outside", style: "thin", color: colors.border },
    verticalAlignment: "center",
  };
  sheet.getRange(`A${row}:H${row}`).format.rowHeight = 22;
}

function label(sheet, cell, text) {
  sheet.getRange(cell).values = [[text]];
  sheet.getRange(cell).format = {
    fill: colors.gray,
    font: { bold: true, color: "#334155", name: "Microsoft YaHei" },
    borders: { preset: "all", style: "thin", color: colors.border },
    wrapText: true,
  };
}

function input(sheet, range, value = null, options = {}) {
  const r = sheet.getRange(range);
  r.values = [[value]];
  r.format = {
    fill: options.fill || colors.yellow,
    font: { color: options.color || "#111827", name: "Microsoft YaHei" },
    borders: { preset: "all", style: "thin", color: colors.border },
    wrapText: true,
    verticalAlignment: "center",
  };
  if (options.numberFormat) r.format.numberFormat = options.numberFormat;
  if (options.validation) r.dataValidation = { rule: { type: "list", values: options.validation } };
}

function mergeInput(sheet, range, value = null, options = {}) {
  sheet.mergeCells(range);
  input(sheet, range, value, options);
}

function infoRow(sheet, row, leftLabel, leftRange, rightLabel, rightRange, leftOpts = {}, rightOpts = {}) {
  label(sheet, `A${row}`, leftLabel);
  sheet.mergeCells(leftRange);
  input(sheet, leftRange, null, leftOpts);
  label(sheet, `D${row}`, rightLabel);
  sheet.mergeCells(rightRange);
  input(sheet, rightRange, null, rightOpts);
}

function noteRows(sheet, startRow, count, text = "") {
  for (let i = 0; i < count; i++) {
    mergeInput(sheet, `A${startRow + i}:H${startRow + i}`, text);
    sheet.getRange(`A${startRow + i}:H${startRow + i}`).format.rowHeight = 24;
  }
}

function tableHeader(sheet, range, values) {
  sheet.getRange(range).values = [values];
  sheet.getRange(range).format = {
    fill: colors.navy,
    font: { bold: true, color: colors.white, name: "Microsoft YaHei" },
    borders: { preset: "all", style: "thin", color: colors.border },
    horizontalAlignment: "center",
    wrapText: true,
  };
}

function tableBody(sheet, range, rows, validations = {}) {
  sheet.getRange(range).values = rows;
  sheet.getRange(range).format = {
    fill: colors.white,
    borders: { preset: "all", style: "thin", color: colors.border },
    wrapText: true,
    verticalAlignment: "center",
  };
  for (const [cellRange, values] of Object.entries(validations)) {
    sheet.getRange(cellRange).dataValidation = { rule: { type: "list", values } };
  }
}

function footer(sheet, row) {
  sheet.mergeCells(`A${row}:H${row}`);
  sheet.getRange(`A${row}`).values = [["填写提示：黄色区域为可填写内容；规则一旦确认，后续变更请使用《流程/系统需求变更申请》。"]];
  sheet.getRange(`A${row}:H${row}`).format = {
    fill: colors.blueLight,
    font: { color: colors.grayText, italic: true, size: 9, name: "Microsoft YaHei" },
    wrapText: true,
    verticalAlignment: "center",
  };
  sheet.getRange(`A${row}:H${row}`).format.rowHeight = 24;
}

// 使用说明
{
  const s = wb.worksheets.add("使用说明");
  setBase(s, 28);
  title(s, "物流行业工作台｜流程治理书面模板", "用于 TMS、财务、人事行政等一体化项目的流程确认、责任留痕和管理决策。");
  section(s, 4, "建议使用顺序");
  tableHeader(s, "A5:D5", ["步骤", "使用场景", "对应模板", "输出结果"]);
  tableBody(s, "A6:D10", [
    ["1", "记录现状并提出优化", "流程优化提案", "明确问题、收益、风险与待决策项"],
    ["2", "明确谁对结果负责", "流程责任确认单", "形成一流程一负责人"],
    ["3", "判断审批是否必要", "审批节点评估", "保留、合并、自动校验或取消"],
    ["4", "冻结开发口径", "需求确认与决策记录", "形成可验收的业务规则"],
    ["5", "记录后续变化", "变更申请 / 争议提报 / 会议纪要", "控制范围、责任与决策留痕"],
  ]);
  section(s, 12, "模板索引");
  tableHeader(s, "A13:D13", ["工作表", "主要用途", "建议负责人", "建议时点"]);
  tableBody(s, "A14:D20", [
    ["01流程优化提案", "描述现状、问题和优化方案", "流程负责人", "进入设计前"],
    ["02责任确认单", "明确业务、数据、系统责任", "业务负责人", "流程确认时"],
    ["03审批节点评估", "识别无效审批并提出替代方案", "管理层/风控", "流程评审时"],
    ["04需求确认记录", "冻结系统需求与验收标准", "业务负责人/产品", "开发前"],
    ["05变更申请", "控制规则、需求和上线范围变化", "变更申请人", "发生变化时"],
    ["06争议提报", "将跨部门分歧提交管理层决策", "争议事项提报人", "无法协商时"],
    ["07会议纪要", "记录结论、未决事项和行动项", "会议记录人", "每次会议后"],
  ]);
  section(s, 22, "填写规范");
  noteRows(s, 23, 4, "");
  s.getRange("A23").values = [["1. 先写事实，再写判断：尽量使用数量、时长、成本和责任人描述问题。"]];
  s.getRange("A24").values = [["2. 每个流程只指定一个最终负责人；跨部门争议必须明确决策人和截止日期。"]];
  s.getRange("A25").values = [["3. 未经确认的口头要求不直接进入开发；需求变化使用变更申请单。"]];
  s.getRange("A26").values = [["4. 黄色单元格是可编辑区域，带下拉箭头的单元格请从列表中选择。"]];
  s.getRange("A23:H26").format.font = { color: colors.grayText, size: 10, name: "Microsoft YaHei" };
  s.freezePanes.freezeRows(4);
}

// 01 流程优化提案
{
  const s = wb.worksheets.add("01流程优化提案");
  setBase(s, 52);
  title(s, "01｜流程现状与优化提案", "用于把流程事实、问题、方案、收益和管理层决策集中记录，避免“只提需求、不谈成本”。");
  section(s, 4, "基本信息");
  infoRow(s, 5, "提案编号", "B5:C5", "流程名称", "E5:F5");
  label(s, "G5", "状态"); input(s, "H5", null, { validation: listValues.status });
  infoRow(s, 6, "提交人", "B6:C6", "提交部门", "E6:F6");
  label(s, "G6", "提交日期"); input(s, "H6", null, { numberFormat: "yyyy-mm-dd" });
  infoRow(s, 7, "期望完成日期", "B7:C7", "流程负责人", "E7:F7");
  label(s, "G7", "优先级"); input(s, "H7", null, { validation: listValues.priority });
  section(s, 9, "一、流程范围");
  label(s, "A10", "流程起点"); mergeInput(s, "B10:H10");
  label(s, "A11", "流程终点"); mergeInput(s, "B11:H11");
  label(s, "A12", "适用业务"); mergeInput(s, "B12:H12");
  label(s, "A13", "不包含事项"); mergeInput(s, "B13:H13");
  section(s, 15, "二、现状与问题");
  label(s, "A16", "当前主要步骤"); mergeInput(s, "B16:H18");
  label(s, "A19", "参与角色"); mergeInput(s, "B19:H20");
  label(s, "A21", "主要问题"); mergeInput(s, "B21:H23");
  label(s, "A24", "影响类型"); mergeInput(s, "B24:H24");
  section(s, 26, "三、优化方案");
  label(s, "A27", "建议调整为"); mergeInput(s, "B27:H30");
  section(s, 32, "四、收益与风险");
  label(s, "A33", "预计减少操作步骤"); mergeInput(s, "B33:C33");
  label(s, "D33", "预计缩短处理时间"); mergeInput(s, "E33:F33");
  label(s, "G33", "预计减少重复工作"); input(s, "H33");
  label(s, "A34", "预期收益"); mergeInput(s, "B34:H35");
  label(s, "A36", "实施成本"); mergeInput(s, "B36:H36");
  label(s, "A37", "实施风险"); mergeInput(s, "B37:H38");
  section(s, 40, "五、需要管理层确认");
  noteRows(s, 41, 3);
  section(s, 44, "六、最终决定");
  label(s, "A45", "决策结果"); mergeInput(s, "B45:C45", null, { validation: listValues.decision });
  label(s, "D45", "决策负责人"); mergeInput(s, "E45:F45");
  label(s, "G45", "确认日期"); input(s, "H45", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "A46", "决策意见"); mergeInput(s, "B46:H47");
  footer(s, 49);
  s.freezePanes.freezeRows(4);
}

// 02 责任确认单
{
  const s = wb.worksheets.add("02责任确认单");
  setBase(s, 44);
  title(s, "02｜核心流程责任确认单", "用于落实“一流程一负责人”，明确业务、数据、系统和异常升级责任。");
  section(s, 4, "基本信息");
  infoRow(s, 5, "流程编号", "B5:C5", "流程名称", "E5:F5");
  label(s, "G5", "状态"); input(s, "H5", null, { validation: listValues.status });
  infoRow(s, 6, "适用范围", "B6:C6", "生效日期", "E6:F6", {}, { numberFormat: "yyyy-mm-dd" });
  label(s, "G6", "流程负责人"); input(s, "H6");
  infoRow(s, 7, "业务决策人", "B7:C7", "系统负责人", "E7:F7");
  label(s, "G7", "数据负责人"); input(s, "H7");
  section(s, 9, "一、角色责任");
  const roles = [["流程负责人", "对流程最终结果负责，负责规则解释和跨部门协调。"], ["业务决策人", "负责重大例外、争议事项和规则变更决策。"], ["执行部门", "负责具体业务操作和时效达成。"], ["数据负责人", "负责基础数据、业务数据的准确性和及时性。"], ["系统负责人", "负责系统功能、权限和技术支持。"]];
  roles.forEach((r, i) => { label(s, `A${10 + i}`, r[0]); mergeInput(s, `B${10 + i}:H${10 + i}`, r[1]); });
  section(s, 16, "二、关键责任分工");
  tableHeader(s, "A17:H17", ["工作事项", "责任部门/人员", "最终负责人", "完成时限", "验收标准", "协作部门", "状态", "备注"]);
  const rows = Array.from({ length: 5 }, () => ["", "", "", null, "", "", "", ""]);
  tableBody(s, "A18:H22", rows, { "G18:G22": listValues.status });
  s.getRange("D18:D22").format.numberFormat = "yyyy-mm-dd";
  section(s, 24, "三、异常处理规则");
  label(s, "A25", "正常情况"); mergeInput(s, "B25:H25");
  label(s, "A26", "异常情况"); mergeInput(s, "B26:H27");
  label(s, "A28", "紧急情况"); mergeInput(s, "B28:H29");
  section(s, 31, "四、争议升级与变更");
  label(s, "A32", "争议升级路径"); mergeInput(s, "B32:H32");
  label(s, "A33", "规则变更要求"); mergeInput(s, "B33:H34");
  section(s, 36, "五、确认");
  label(s, "A37", "业务负责人"); mergeInput(s, "B37:C37");
  label(s, "D37", "相关部门负责人"); mergeInput(s, "E37:F37");
  label(s, "G37", "确认日期"); input(s, "H37", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "A38", "管理层代表"); mergeInput(s, "B38:C38");
  label(s, "D38", "补充说明"); mergeInput(s, "E38:H39");
  footer(s, 41);
  s.freezePanes.freezeRows(4);
}

// 03 审批节点评估
{
  const s = wb.worksheets.add("03审批节点评估");
  setBase(s, 46);
  title(s, "03｜审批节点评估与优化申请", "用于区分风险控制与习惯性签字，评估审批是否可以合并、自动校验、事后抽查或取消。");
  section(s, 4, "基本信息");
  infoRow(s, 5, "流程名称", "B5:C5", "审批节点名称", "E5:F5");
  label(s, "G5", "状态"); input(s, "H5", null, { validation: listValues.status });
  infoRow(s, 6, "当前审批人", "B6:C6", "提出部门", "E6:F6");
  label(s, "G6", "提交日期"); input(s, "H6", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "A7", "审批触发条件"); mergeInput(s, "B7:H7");
  label(s, "A8", "审批依据"); mergeInput(s, "B8:H8");
  section(s, 10, "一、当前审批设置");
  label(s, "A11", "平均处理时长"); mergeInput(s, "B11:C11");
  label(s, "D11", "每月审批数量"); mergeInput(s, "E11:F11");
  label(s, "G11", "是否影响结算"); input(s, "H11", null, { validation: listValues.yesNo });
  label(s, "A12", "当前审批目的"); mergeInput(s, "B12:H13");
  section(s, 15, "二、风险评估");
  label(s, "A16", "取消审批的具体风险"); mergeInput(s, "B16:H18");
  label(s, "A19", "风险发生概率"); mergeInput(s, "B19:C19");
  label(s, "D19", "风险影响程度"); mergeInput(s, "E19:F19");
  label(s, "G19", "风险承担部门/负责人"); input(s, "H19");
  label(s, "A20", "可替代控制措施"); mergeInput(s, "B20:H21");
  section(s, 23, "三、审批价值");
  tableHeader(s, "A24:C24", ["评价项目", "是否产生价值", "说明"]);
  tableBody(s, "A25:C30", [
    ["金额控制", "", ""], ["合规控制", "", ""], ["业务质量控制", "", ""], ["责任确认", "", ""], ["信息同步", "", ""], ["实际价值不明确", "", ""],
  ], { "B25:B30": listValues.yesNo });
  s.getRange("A24:C30").format.borders = { preset: "all", style: "thin", color: colors.border };
  section(s, 32, "四、优化建议");
  label(s, "A33", "建议处理方式"); mergeInput(s, "B33:H33", null, { validation: listValues.approvalHandling });
  label(s, "A34", "建议方案及理由"); mergeInput(s, "B34:H36");
  section(s, 38, "五、确认");
  label(s, "A39", "业务负责人意见"); mergeInput(s, "B39:H39");
  label(s, "A40", "财务/风控意见"); mergeInput(s, "B40:H40");
  label(s, "A41", "管理层决定"); mergeInput(s, "B41:C41", null, { validation: listValues.decision });
  label(s, "D41", "决策人"); mergeInput(s, "E41:F41");
  label(s, "G41", "生效日期"); input(s, "H41", null, { numberFormat: "yyyy-mm-dd" });
  footer(s, 43);
  s.freezePanes.freezeRows(4);
}

// 04 需求确认与决策记录
{
  const s = wb.worksheets.add("04需求确认");
  setBase(s, 54);
  title(s, "04｜系统需求确认与决策记录", "用于冻结开发口径，明确业务规则、影响范围和可验收标准。");
  section(s, 4, "基本信息");
  infoRow(s, 5, "需求编号", "B5:C5", "需求名称", "E5:F5");
  label(s, "G5", "状态"); input(s, "H5", null, { validation: listValues.status });
  infoRow(s, 6, "提出部门", "B6:C6", "提出人", "E6:F6");
  label(s, "G6", "提出日期"); input(s, "H6", null, { numberFormat: "yyyy-mm-dd" });
  infoRow(s, 7, "业务负责人", "B7:C7", "系统负责人", "E7:F7");
  label(s, "G7", "期望上线日期"); input(s, "H7", null, { numberFormat: "yyyy-mm-dd" });
  section(s, 9, "一、需求背景");
  label(s, "A10", "当前业务问题"); mergeInput(s, "B10:H12");
  section(s, 14, "二、需求内容");
  label(s, "A15", "系统需要实现"); mergeInput(s, "B15:H18");
  section(s, 20, "三、业务规则");
  label(s, "A21", "适用条件"); mergeInput(s, "B21:H21");
  label(s, "A22", "计算规则"); mergeInput(s, "B22:H23");
  label(s, "A24", "审批规则"); mergeInput(s, "B24:H25");
  label(s, "A26", "权限规则"); mergeInput(s, "B26:H27");
  label(s, "A28", "异常处理规则"); mergeInput(s, "B28:H29");
  section(s, 31, "四、不包含内容");
  noteRows(s, 32, 3);
  section(s, 35, "五、验收标准");
  tableHeader(s, "A36:H36", ["验收项", "验收条件", "测试场景", "预期结果", "验收人", "验收日期", "状态", "备注"]);
  tableBody(s, "A37:H41", Array.from({ length: 5 }, () => ["", "", "", "", "", null, "", ""]), { "G37:G41": listValues.status });
  s.getRange("F37:F41").format.numberFormat = "yyyy-mm-dd";
  section(s, 43, "六、影响评估");
  label(s, "A44", "影响模块"); mergeInput(s, "B44:H44");
  label(s, "A45", "影响部门"); mergeInput(s, "B45:H45");
  label(s, "A46", "影响数据/财务口径"); mergeInput(s, "B46:H47");
  label(s, "A48", "上线风险"); mergeInput(s, "B48:H49");
  section(s, 51, "七、最终确认");
  label(s, "A52", "业务负责人"); mergeInput(s, "B52:C52");
  label(s, "D52", "相关部门负责人"); mergeInput(s, "E52:F52");
  label(s, "G52", "确认日期"); input(s, "H52", null, { numberFormat: "yyyy-mm-dd" });
  footer(s, 54);
  s.freezePanes.freezeRows(4);
}

// 05 变更申请
{
  const s = wb.worksheets.add("05变更申请");
  setBase(s, 44);
  title(s, "05｜流程/系统需求变更申请", "用于记录规则变化、评估影响并决定立即实施、纳入版本、临时处理或暂不实施。");
  section(s, 4, "基本信息");
  infoRow(s, 5, "变更编号", "B5:C5", "原流程/需求编号", "E5:F5");
  label(s, "G5", "状态"); input(s, "H5", null, { validation: listValues.status });
  infoRow(s, 6, "申请人", "B6:C6", "申请部门", "E6:F6");
  label(s, "G6", "申请日期"); input(s, "H6", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "A7", "期望生效日期"); mergeInput(s, "B7:C7", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "D7", "变更负责人"); mergeInput(s, "E7:F7");
  label(s, "G7", "优先级"); input(s, "H7", null, { validation: listValues.priority });
  section(s, 9, "一、变更内容");
  label(s, "A10", "原规则"); mergeInput(s, "B10:H11");
  label(s, "A12", "新规则"); mergeInput(s, "B12:H13");
  label(s, "A14", "变更原因"); mergeInput(s, "B14:H15");
  section(s, 17, "二、变更必要性");
  label(s, "A18", "原因类别"); mergeInput(s, "B18:C18", null, { validation: listValues.changeReason });
  label(s, "D18", "是否影响上线"); mergeInput(s, "E18:F18", null, { validation: listValues.yesNo });
  label(s, "G18", "是否影响结算"); input(s, "H18", null, { validation: listValues.yesNo });
  section(s, 20, "三、影响评估");
  label(s, "A21", "影响功能"); mergeInput(s, "B21:H21");
  label(s, "A22", "影响数据/报表"); mergeInput(s, "B22:H22");
  label(s, "A23", "影响财务结算"); mergeInput(s, "B23:H23");
  label(s, "A24", "预计开发与测试工作量"); mergeInput(s, "B24:H24");
  label(s, "A25", "预计上线风险"); mergeInput(s, "B25:H26");
  section(s, 28, "四、处理方案");
  label(s, "A29", "处理方式"); mergeInput(s, "B29:H29", null, { validation: listValues.changeHandling });
  label(s, "A30", "执行说明"); mergeInput(s, "B30:H31");
  section(s, 33, "五、确认");
  label(s, "A34", "批准人"); mergeInput(s, "B34:C34");
  label(s, "D34", "完成期限"); mergeInput(s, "E34:F34", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "G34", "确认日期"); input(s, "H34", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "A35", "相关部门通知方式"); mergeInput(s, "B35:H35");
  footer(s, 37);
  s.freezePanes.freezeRows(4);
}

// 06 争议提报
{
  const s = wb.worksheets.add("06争议提报");
  setBase(s, 42);
  title(s, "06｜跨部门业务争议事项提报单", "用于将无法协商的业务分歧转化为可比较的方案，提交管理层做最终决策。");
  section(s, 4, "基本信息");
  infoRow(s, 5, "事项名称", "B5:C5", "涉及部门", "E5:F5");
  label(s, "G5", "状态"); input(s, "H5", null, { validation: listValues.status });
  infoRow(s, 6, "提报人", "B6:C6", "提报日期", "E6:F6", {}, { numberFormat: "yyyy-mm-dd" });
  label(s, "G6", "要求决策日期"); input(s, "H6", null, { numberFormat: "yyyy-mm-dd" });
  section(s, 8, "一、争议内容");
  label(s, "A9", "争议描述"); mergeInput(s, "B9:H11");
  label(s, "A12", "部门A意见"); mergeInput(s, "B12:H12");
  label(s, "A13", "部门B意见"); mergeInput(s, "B13:H13");
  label(s, "A14", "部门C意见"); mergeInput(s, "B14:H14");
  section(s, 16, "二、方案比较");
  tableHeader(s, "A17:H17", ["比较项", "方案A", "方案A影响", "方案B", "方案B影响", "推荐方案", "决策依据", "备注"]);
  tableBody(s, "A18:H22", [
    ["人员影响", "", "", "", "", "", "", ""],
    ["时间影响", "", "", "", "", "", "", ""],
    ["成本影响", "", "", "", "", "", "", ""],
    ["系统影响", "", "", "", "", "", "", ""],
    ["风险影响", "", "", "", "", "", "", ""],
  ]);
  section(s, 24, "三、建议与决策");
  label(s, "A25", "推荐方案"); mergeInput(s, "B25:H25");
  label(s, "A26", "推荐理由"); mergeInput(s, "B26:H27");
  label(s, "A28", "需要承担的成本或风险"); mergeInput(s, "B28:H29");
  section(s, 31, "四、管理层确认");
  label(s, "A32", "最终采用方案"); mergeInput(s, "B32:H32");
  label(s, "A33", "最终责任部门"); mergeInput(s, "B33:C33");
  label(s, "D33", "最终负责人"); mergeInput(s, "E33:F33");
  label(s, "G33", "生效日期"); input(s, "H33", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "A34", "决策意见"); mergeInput(s, "B34:H35");
  footer(s, 37);
  s.freezePanes.freezeRows(4);
}

// 07 会议纪要
{
  const s = wb.worksheets.add("07会议纪要");
  setBase(s, 44);
  title(s, "07｜业务流程/系统项目会议纪要", "用于记录已确认事项、未决事项、行动项和会议结论，作为后续执行与验收依据。");
  section(s, 4, "基本信息");
  infoRow(s, 5, "会议主题", "B5:C5", "会议时间", "E5:F5");
  label(s, "G5", "会议状态"); input(s, "H5", null, { validation: listValues.status });
  infoRow(s, 6, "会议主持", "B6:C6", "记录人", "E6:F6");
  label(s, "G6", "会议日期"); input(s, "H6", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "A7", "参会人员"); mergeInput(s, "B7:H7");
  section(s, 9, "一、已确认事项");
  noteRows(s, 10, 5);
  section(s, 16, "二、未决事项");
  tableHeader(s, "A17:H17", ["事项", "争议点", "决策人", "截止日期", "状态", "责任部门", "升级路径", "备注"]);
  tableBody(s, "A18:H22", Array.from({ length: 5 }, () => ["", "", "", null, "", "", "", ""]), { "E18:E22": listValues.status });
  s.getRange("D18:D22").format.numberFormat = "yyyy-mm-dd";
  section(s, 24, "三、行动项");
  tableHeader(s, "A25:H25", ["工作内容", "负责人", "协作部门", "截止日期", "验收标准", "状态", "优先级", "备注"]);
  tableBody(s, "A26:H30", Array.from({ length: 5 }, () => ["", "", "", null, "", "", "", ""]), { "F26:F30": listValues.status, "G26:G30": listValues.priority });
  s.getRange("D26:D30").format.numberFormat = "yyyy-mm-dd";
  section(s, 32, "四、特别说明");
  noteRows(s, 33, 2);
  section(s, 36, "五、会议结论");
  label(s, "A37", "结论摘要"); mergeInput(s, "B37:H38");
  label(s, "A39", "下次会议时间"); mergeInput(s, "B39:C39", null, { numberFormat: "yyyy-mm-dd" });
  label(s, "D39", "会议确认人"); mergeInput(s, "E39:F39");
  label(s, "G39", "确认日期"); input(s, "H39", null, { numberFormat: "yyyy-mm-dd" });
  footer(s, 41);
  s.freezePanes.freezeRows(4);
}

// 下拉选项字典
{
  const s = wb.worksheets.add("下拉选项");
  setBase(s, 20);
  title(s, "下拉选项字典", "如需调整选项，请同步评估现有表单、统计口径和审批规则的影响。");
  tableHeader(s, "A4:G4", ["状态", "优先级", "是/否", "决策结果", "审批处理方式", "变更原因", "变更处理方式"]);
  const maxRows = Math.max(...Object.values(listValues).map(v => v.length));
  const rows = Array.from({ length: maxRows }, (_, i) => Object.values(listValues).map(v => v[i] || ""));
  tableBody(s, `A5:G${4 + maxRows}`, rows);
  s.getRange(`A5:G${4 + maxRows}`).format.fill = colors.yellow;
  s.freezePanes.freezeRows(4);
}

// Workbook-level styling and small visual cues
for (const sheet of wb.worksheets.items) {
  const used = sheet.getUsedRange();
  if (used) {
    used.format.wrapText = true;
    used.format.verticalAlignment = "center";
  }
}

// Compact verification artifacts for visual QA.
for (const name of ["使用说明", "01流程优化提案", "03审批节点评估", "07会议纪要"]) {
  const preview = await wb.render({ sheetName: name, autoCrop: "all", scale: 1, format: "png" });
  await fs.writeFile(`${outputDir}/${name}.png`, new Uint8Array(await preview.arrayBuffer()));
}

const check = await wb.inspect({ kind: "sheet,table", maxChars: 5000, tableMaxRows: 5, tableMaxCols: 8 });
console.log(check.ndjson);
const errors = await wb.inspect({ kind: "match", searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A", options: { useRegex: true, maxResults: 100 }, summary: "final formula error scan" });
console.log(errors.ndjson);

const xlsx = await SpreadsheetFile.exportXlsx(wb);
await xlsx.save(`${outputDir}/物流行业流程治理书面模板.xlsx`);
console.log(`saved ${outputDir}/物流行业流程治理书面模板.xlsx`);
