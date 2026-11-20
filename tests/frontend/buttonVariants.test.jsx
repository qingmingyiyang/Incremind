import fs from "node:fs";
import path from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Button } from "@src/shared/ui";
import { expectNoSevereA11yViolations } from "./a11y/axeTestUtils";

const css = fs.readFileSync(path.resolve(process.cwd(), "src/shared/ui/atoms.css"), "utf8");
const VARIANTS = ["primary", "outline", "row", "link"];

describe("Button looks", () => {
  it.each(VARIANTS)("renders the %s look as a native button with its own class", variant => {
    render(<Button variant={variant}>确认</Button>);
    const button = screen.getByRole("button", { name: "确认" });
    expect(button.tagName).toBe("BUTTON");
    expect(button).toHaveClass("ui-button", `ui-button-${variant}`);
    expect(button).toHaveAttribute("type", "button");
  });

  it("keeps the row arrow out of the accessible name", () => {
    const { container } = render(<Button variant="row">数据</Button>);
    expect(screen.getByRole("button", { name: "数据" })).toBeInTheDocument();
    const arrow = container.querySelector(".ui-button-arrow");
    expect(arrow).toHaveAttribute("data-icon", "chevron-right");
    expect(arrow).toHaveAttribute("aria-hidden", "true");
  });

  it("passes native attributes through and keeps the caller class", () => {
    const clicks = [];
    render(<Button variant="outline" type="submit" className="caller" title="修订 3" aria-label="保存设置" aria-describedby="hint" data-user-content="" onClick={() => clicks.push("saved")}>保存</Button>);
    const button = screen.getByRole("button", { name: "保存设置" });
    expect(button).toHaveClass("ui-button", "ui-button-outline", "caller");
    expect(button).toHaveAttribute("type", "submit");
    expect(button).toHaveAttribute("title", "修订 3");
    expect(button).toHaveAttribute("aria-describedby", "hint");
    expect(button).toHaveAttribute("data-user-content", "");
    fireEvent.click(button);
    expect(clicks).toEqual(["saved"]);
  });

  it.each(VARIANTS)("disables the %s look without running its action", variant => {
    const clicks = [];
    render(<Button variant={variant} disabled onClick={() => clicks.push(variant)}>丢弃</Button>);
    const button = screen.getByRole("button", { name: "丢弃" });
    expect(button).toBeDisabled();
    fireEvent.click(button);
    expect(clicks).toEqual([]);
  });

  it("rejects a look outside the four", () => {
    expect(() => Button({ variant: "ghost", children: "确认" })).toThrow(/primary, outline, row, link/);
    expect(() => Button({ children: "确认" })).toThrow(/received undefined/);
  });

  it.each(VARIANTS)("styles hover, press, keyboard focus and disabled states for the %s look", variant => {
    for (const state of ["hover", "active", "focus-visible", "disabled"]) expect(css).toContain(`.ui-button-${variant}:${state}`);
  });

  it("presses with a short scale, springs back over 120ms and drops the scale for reduced motion", () => {
    expect(css).toMatch(/\.ui-button \{[^}]*transition: transform 120ms ease-out/);
    expect(css).toMatch(/\.ui-button-primary:active:not\(:disabled\)[^{]*\{ transform: scale\(\.97\); \}/);
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{[^@]*\.ui-button-link:active:not\(:disabled\) \{ transform: none; \}/);
    expect(css).toContain("color-mix(in srgb, var(--red) 86%, var(--ink))");
    expect(css).toMatch(/\.ui-button-row:hover:not\(:disabled\) \{ background: var\(--sunk\); \}/);
    expect(css).toMatch(/\.ui-button-link:hover:not\(:disabled\) \{ color: var\(--ink\); text-decoration-color: var\(--ink\); \}/);
    expect(css).toMatch(/\.ui-button \{[^}]*min-height: 40px/);
    expect(css).toMatch(/@media\(max-width:759px\)\{[^\n]*\.ui-button\{min-height:44px\}/);
  });

  it("has no serious accessibility violations across the four looks", async () => {
    const { container } = render(<main><h1>设置</h1><Button variant="primary">确认</Button><Button variant="outline">编辑</Button><Button variant="row">数据</Button><p>手边没有资料，<Button variant="link">放一篇示例</Button></p><Button variant="outline" disabled>暂缓</Button></main>);
    await expectNoSevereA11yViolations(container);
  });
});
