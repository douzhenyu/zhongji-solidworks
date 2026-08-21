import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium } from "playwright";

const root = resolve("..");
const sample = resolve(root, "CIMC20GP.pdf");
const baseUrl = "http://127.0.0.1:5174";
const server = spawn(process.execPath, [resolve("node_modules/vite/bin/vite.js"), "--host", "127.0.0.1", "--port", "5174", "--strictPort"], { stdio: "ignore" });
const waitForServer = async () => {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    try { if ((await fetch(baseUrl)).ok) return; } catch { /* server is starting */ }
    await new Promise((done) => setTimeout(done, 100));
  }
  throw new Error("Vite did not start");
};

let browser;
let submittedBody = "";
let jobPoll = 0;
try {
  await waitForServer();
  const pdf = await readFile(sample);
  const checks = Array.from({ length: 40 }, (_, index) => ({
    check_id: `C${String(index + 1).padStart(2, "0")}`,
    title: `检查项 ${index + 1}`,
    section: index < 8 ? "说明书" : index < 13 ? "总图" : "测试",
    status: index === 1 ? "finding" : index === 2 ? "unreviewable" : index === 3 ? "extraction_failed" : index === 4 ? "not_applicable" : index === 5 ? "review_required" : "pass",
    reason: "测试结果",
    extraction_failure: index === 3 ? { code: "incomplete_fact", label: "必要字段不完整", role_labels: ["说明书"], pages: [1], retryable: true, next_action: "人工核对相关页面中的缺失字段，或重新运行对应页面提取。" } : undefined,
    evidence: index === 1 ? [{ source: "drawing", page: 1, value: "证据", bbox: { x: .1, y: .1, width: .2, height: .1 } }] : [],
    user_disposition: "unreviewed",
  }));
  browser = await chromium.launch({ channel: "chrome", headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/pdf")) return route.fulfill({ contentType: "application/pdf", body: pdf });
    if (request.method() === "POST") {
      submittedBody = request.postDataBuffer()?.toString("utf8") || "";
      return route.fulfill({ json: { review_id: "review-1" } });
    }
    if (request.method() === "PATCH") {
      checks[1].user_disposition = JSON.parse(request.postData()).disposition;
      return route.fulfill({ json: checks[1] });
    }
    if (path.endsWith("/results")) return route.fulfill({ json: { run_mode: "fixture", metadata: { rule_version: "test", profile: { specification_pages: [1], drawings: [] } }, summary: { headline: "统一汇总测试", counts: { finding: 1, review_required: 1, extraction_failed: 1, unreviewable: 1, not_applicable: 1 } }, checks } });
    if (path === "/api/reviews/review-1") {
      jobPoll += 1;
      if (jobPoll === 1) return route.fulfill({ json: { status: "running", stage: "page_agents", stage_label: "逐页审图", detail: "已完成 3/7 个页面 Agent", progress: 41, step: 2, total_steps: 4, result_available: false } });
      return route.fulfill({ json: { status: "completed", stage: "completed", stage_label: "审图完成", progress: 100, step: 4, total_steps: 4, result_available: true } });
    }
    return route.fulfill({ json: { reviews: [] } });
  });
  await page.goto(baseUrl);
  await page.getByRole("button", { name: "检查范围" }).click();
  await page.locator(".rule-section").filter({ has: page.getByRole("heading", { name: "说明书", exact: true }) }).getByText("8 项", { exact: true }).waitFor();
  await page.locator(".rule-section").filter({ has: page.getByRole("heading", { name: "总图", exact: true }) }).getByText("5 项", { exact: true }).waitFor();
  await page.getByRole("heading", { name: "门端图", exact: true }).waitFor();
  await page.getByRole("heading", { name: "图纸整体", exact: true }).waitFor();
  await page.getByRole("button", { name: "审图任务" }).click();
  await page.setInputFiles('input[type="file"]', sample);
  await page.getByLabel("用户确定性要求 可选").fill("外漆颜色为 RAL 5010");
  await page.getByRole("button", { name: "上传并开始审图" }).click();
  await page.getByRole("status").getByText("逐页审图", { exact: true }).waitFor();
  await page.getByRole("status").getByText("第 2/4 步 · 41%", { exact: true }).waitFor();
  await page.getByRole("status").getByText("已完成 3/7 个页面 Agent", { exact: true }).waitFor();
  await page.getByRole("button", { name: "全部 40" }).waitFor();
  await page.getByText("统一汇总测试", { exact: true }).waitFor();
  await page.getByText("说明书", { exact: true }).waitFor();
  await page.getByText("8 项", { exact: true }).waitFor();
  await page.getByText("总图", { exact: true }).waitFor();
  await page.getByText("5 项", { exact: true }).waitFor();
  await page.getByRole("button", { name: "发现问题 1" }).click();
  await page.getByRole("button", { name: "不适用 1" }).waitFor();
  await page.getByRole("button", { name: /检查项 2/ }).click();
  await page.locator(".result-detail-pane h3").filter({ hasText: "详细说明" }).waitFor();
  await page.locator(".check-detail h3").filter({ hasText: "检查项 2" }).waitFor();
  await page.getByRole("button", { name: "确认问题" }).click();
  await page.getByText("处置：已确认").waitFor();
  await page.getByRole("button", { name: "提取失败 1" }).click();
  await page.getByRole("button", { name: /检查项 4/ }).click();
  await page.getByText("必要字段不完整", { exact: true }).waitFor();
  await page.getByText(/处理建议：人工核对相关页面/).waitFor();
  await page.getByRole("button", { name: "待人工复核 1" }).click();
  await page.getByRole("button", { name: /检查项 6/ }).click();
  await page.getByText("待人工复核", { exact: true }).waitFor();
  if (!submittedBody.includes("user_requirements") || !submittedBody.includes("RAL 5010")) throw new Error("user requirements were not submitted");
  if (errors.length) throw new Error(errors.join(" | "));
  console.log("e2e: grouped scope, checks, six states, PDF evidence and disposition passed");
} finally {
  await browser?.close();
  server.kill("SIGTERM");
}
