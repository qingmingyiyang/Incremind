import { afterEach, describe, expect, it } from 'vitest';
import { countRestBudget } from '../../src/frontend/src/shared/lib/restBudget.js';

// 原型 prototype.html 首页「现状」画框的结构（演示数据与原型一致），原型脚本数出 30 个、118 字，其中用户条目 8 个
const prototypeHome = `
<div class="screen">
  <div class="rail">
    <a class="bear" href="#"><img src="x.webp" alt="小熊"></a>
    <a class="nav on" href="#"><i>✦</i>工作台</a>
    <a class="nav" href="#"><i>▤</i>资料库</a>
    <a class="nav" href="#"><i>⚙</i>设置</a>
    <button class="theme" aria-label="明暗切换">☾</button>
  </div>
  <div class="main">
    <div class="top"><button class="proj"><span class="dot"></span>日常 ▾</button><button class="capsule">11·12 周四</button></div>
    <div class="body"><div class="col">
      <div class="daystat"><h3 class="title">今天要记住点什么？</h3><span><b>3</b> 待确认</span><span>认识 12</span><span>原件 8</span></div>
      <div class="composer">
        <textarea placeholder="丢进来，或者问我"></textarea>
        <div class="tools">
          <button class="ic" aria-label="添加文件"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>
          <button class="ic" aria-label="录音"><svg viewBox="0 0 24 24"><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg></button>
          <button class="tag">#项目</button>
          <button class="tag">/</button>
          <button class="tag">内置</button>
          <button class="send" aria-label="发送"><svg viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg></button>
        </div>
      </div>
      <div class="route"><span>默认项目 · 日常</span><span>自动判断</span></div>
      <div class="ladder">
        <div class="sec-h">记忆阶梯<a href="#">资料库 ↗</a></div>
        <div class="rungs">
          <div class="rung"><button><span>原件</span><span>8</span></button><div class="bar"></div><small>原文，一件不少</small></div>
          <div class="rung"><button><span>整理稿</span><span>8</span></button><div class="bar"></div><small>读完讲清</small></div>
          <div class="rung"><button><span>摘要</span><span>8</span></button><div class="bar"></div><small>一句话</small></div>
          <div class="rung"><button><span>认识</span><span>12</span></button><div class="bar"></div><small>你确认过的</small></div>
        </div>
      </div>
      <div class="grid3">
        <section><div class="sec-h"><span class="dot"></span>待确认 <span class="count">3</span><a href="#">逐条确认 ↗</a></div>
          <button class="row" data-user-content>间隔重复的间隔，应按难度调整。<small>#日常</small></button></section>
        <section><div class="sec-h">最近对话<a href="#">全部对话 ↗</a></div>
          <button class="row" data-user-content>间隔重复怎么安排</button><button class="row" data-user-content>主动回忆和重读的差别</button><button class="row" data-user-content>帮我写一份复习计划</button><button class="row" data-user-content>上周读了什么</button></section>
        <section><div class="sec-h">最近原件</div>
          <button class="row" data-user-content>主动回忆与自适应间隔</button><button class="row" data-user-content>间隔重复入门</button><button class="row" data-user-content>会议录音 11-10</button></section>
      </div>
    </div></div>
    <button class="tray" aria-label="进度托盘"><span><i class="dot"></i>0</span><span><i class="dot"></i>3</span><span><i class="dot ring"></i>0</span></button>
  </div>
</div>`;

let host;
function mount(html) {
  host = document.createElement('div');
  host.innerHTML = html;
  document.body.append(host);
  return host;
}
afterEach(() => host?.remove());

describe('countRestBudget', () => {
  it('对原型首页现状的结构数出与原型脚本一致的结果', () => {
    const result = countRestBudget(mount(prototypeHome));
    expect(result.total).toBe(30);
    expect(result.userItems).toBe(8);
    expect(result.actionable).toBe(22);
    expect(result.chars).toBe(118);
  });

  it('不计 hidden、aria-hidden、inert 子树里的元素和文字', () => {
    const result = countRestBudget(mount(`
      <button>可见</button>
      <div hidden><button>藏一</button>藏文字</div>
      <div aria-hidden="true"><a href="#">藏二</a></div>
      <div inert><input placeholder="藏三"></div>`));
    expect(result).toMatchObject({ actionable: 1, userItems: 0, chars: 2 });
  });

  it('不计 display:none 与 visibility:hidden，子级可改回可见', () => {
    const result = countRestBudget(mount(`
      <div style="display:none"><button>甲</button></div>
      <div style="visibility:hidden"><button>乙</button><button style="visibility:visible">丙丙</button></div>`));
    expect(result).toMatchObject({ actionable: 1, chars: 2 });
  });

  it('未展开的 details 只计 summary', () => {
    const closed = countRestBudget(mount('<details><summary>标题</summary><button>里面</button>正文</details>'));
    expect(closed).toMatchObject({ actionable: 0, chars: 2 });
    host.remove();
    const open = countRestBudget(mount('<details open><summary>标题</summary><button>里面</button></details>'));
    expect(open).toMatchObject({ actionable: 1, chars: 4 });
  });

  it('计入 placeholder，且只数汉字、字母和数字', () => {
    const result = countRestBudget(mount('<input placeholder="粘贴 API 密钥..."><textarea placeholder="abc 12"></textarea>'));
    expect(result).toMatchObject({ actionable: 2, chars: 4 + 3 + 5 });
  });

  it('不计没有 href 的链接和 type=hidden 的输入', () => {
    const result = countRestBudget(mount('<a>空链接</a><input type="hidden" value="x"><a href="#">有</a>'));
    expect(result.actionable).toBe(1);
  });

  it('data-user-content 的文字不计，持有者本身是条目时不计入可操作元素', () => {
    const result = countRestBudget(mount(`
      <button data-user-content>用户的标题<small>附注</small></button>
      <div data-user-content><button>开</button><button>删</button></div>
      <button><span data-user-content>项目名</span><i>界面</i></button>`));
    expect(result).toMatchObject({ actionable: 1, userItems: 2, total: 3, chars: 2 });
  });

  it('role 为 button、switch、menuitem 的元素计入可操作元素', () => {
    const result = countRestBudget(mount('<div role="button"></div><span role="switch" aria-checked="true"></span><div role="menuitem">项</div><select></select>'));
    expect(result.actionable).toBe(4);
    expect(result.chars).toBe(1);
  });

  it('根节点自身的 inert 不影响其内部清点', () => {
    const root = mount('<button>一</button>');
    root.setAttribute('inert', '');
    expect(countRestBudget(root)).toMatchObject({ actionable: 1, chars: 1 });
  });
});
