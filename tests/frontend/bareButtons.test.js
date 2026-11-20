import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { describe, expect, it } from "vitest";

// 测试文件在前端包之外，从前端包的依赖里取 Vite 导出的 oxc 解析器
const frontendRequire = createRequire(path.resolve(process.cwd(), "package.json"));
const { parseSync, Visitor } = await import(pathToFileURL(frontendRequire.resolve("vite")).href);

// 没有 className 的原生 <button> 记录值按每次改动后的实际数量递减（DS5 于 2026-11-14 实测）
const BARE_BUTTON_LIMIT = 476;

const SOURCE_ROOT = path.resolve(process.cwd(), "src");
const SOURCE_EXTENSIONS = new Set([".js", ".jsx"]);

function sourceFiles(directory) {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
    const target = path.join(directory, entry.name);
    if (entry.isDirectory()) return sourceFiles(target);
    return SOURCE_EXTENSIONS.has(path.extname(entry.name)) ? [target] : [];
  });
}

// 按语法树看 JSX 开标签本身的属性：跨行开标签、属性里的箭头函数和字符串里的 <button 都不会误判
function bareButtonCount(filename, sourceText) {
  const result = parseSync(filename, sourceText, { lang: "jsx" });
  if (result.errors.length) throw new Error(`Cannot parse ${filename}: ${result.errors[0].message}`);
  let count = 0;
  new Visitor({
    JSXOpeningElement(node) {
      if (node.name.type !== "JSXIdentifier" || node.name.name !== "button") return;
      const styled = node.attributes.some(attribute => attribute.type === "JSXAttribute" && attribute.name.type === "JSXIdentifier" && attribute.name.name === "className");
      if (!styled) count += 1;
    },
  }).visit(result.program);
  return count;
}

function repositoryBareButtons() {
  return sourceFiles(SOURCE_ROOT).reduce((total, file) => total + bareButtonCount(file, fs.readFileSync(file, "utf8")), 0);
}

describe("bare native buttons", () => {
  it("judges multi-line opening tags by their own attributes", () => {
    const fixture = `
export function Sample({ open, a, b }) {
  const note = "<button>";
  return <div>
    <button
      type="button"
      onClick={() => open(a > b)}
      className="styled">甲</button>
    <button
      type="button"
      onClick={() => open(value => value > 1)}
      aria-label="乙">乙</button>
    <button {...{ className: "spread" }}>丙</button>
    <Button variant="primary">丁</Button>
    <button className={open ? "a" : "b"}>戊</button>
    <span title="<button">{note}</span>
  </div>;
}`;
    expect(bareButtonCount("fixture.jsx", fixture)).toBe(2);
  });

  it("keeps the source count at or below the recorded limit", () => {
    expect(repositoryBareButtons()).toBeLessThanOrEqual(BARE_BUTTON_LIMIT);
  });
});
