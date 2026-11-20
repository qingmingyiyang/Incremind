// 静止画面预算清点。同一个函数同时服务 jsdom 测试和真实浏览器（S9），口径与
// design/simplify-2026-11/prototype.html 的清点脚本一致。
//
// 可见性只依赖不需要布局的条件（jsdom 没有布局）：
//   - 自身或祖先带 hidden、inert、aria-hidden="true"
//   - 未展开的 <details> 里除 <summary> 以外的内容
//   - 计算样式 display:none（祖先链上任一层），visibility:hidden / collapse（元素自身的计算值，可被子级改回）
// 传入的根节点本身不参与判断，只判断根节点以内的元素。
//
// 可操作元素：可见的 a[href]、button、input（不含 type=hidden）、textarea、select、
// [role=button]、[role=switch]、[role=menuitem]。
// 界面自带文字：可见文本节点与 placeholder 里的汉字、字母、数字个数。
// 带 data-user-content 的元素及其子树是用户自己的内容：不计文字，其中的可操作元素
// 不计入 actionable，而是按最外层 data-user-content 持有者归并为一个用户条目（userItems）。
// 持有者自身不是可操作元素、内部也没有可操作元素时（例如项目名文字），不算用户条目。
// total = actionable + userItems，等于原型清点脚本的"可操作元素"总数。

const ACTIONABLE = 'a[href], button, input, textarea, select, [role=button], [role=switch], [role=menuitem]';
const USER_CONTENT = '[data-user-content]';
const SKIPPED_TEXT_PARENTS = new Set(['SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT', 'TEXTAREA']);
const COUNTED_CHARACTER = /[一-鿿A-Za-z0-9]/g;

function view(root) {
  const view = root.ownerDocument.defaultView;
  if (!view) throw new Error('restBudget 需要挂在带 window 的文档里');
  return view;
}

function hiddenByAttributes(element) {
  return element.hasAttribute('hidden') || element.hasAttribute('inert') || element.getAttribute('aria-hidden') === 'true';
}

// 未展开 details 的直接子节点里，只有 summary 可见
function hiddenByClosedDetails(node) {
  const parent = node.parentElement;
  return parent?.localName === 'details' && !parent.open && node.localName !== 'summary';
}

// element 是否可见：从自身向上检查到 root（不含 root）
function isVisible(element, root, window) {
  if (window.getComputedStyle(element).visibility !== 'visible') return false;
  for (let node = element; node && node !== root; node = node.parentElement) {
    if (hiddenByAttributes(node) || hiddenByClosedDetails(node)) return false;
    if (window.getComputedStyle(node).display === 'none') return false;
  }
  return true;
}

function countCharacters(text) {
  return (text.match(COUNTED_CHARACTER) || []).length;
}

export function countRestBudget(root) {
  if (!root || root.nodeType !== 1) throw new Error('countRestBudget 需要一个元素节点');
  const window = view(root);
  const visible = new Map();
  const check = element => {
    if (!visible.has(element)) visible.set(element, isVisible(element, root, window));
    return visible.get(element);
  };

  let actionable = 0;
  const owners = new Set();
  for (const element of root.querySelectorAll(ACTIONABLE)) {
    if (element.localName === 'input' && element.type === 'hidden') continue;
    if (!check(element)) continue;
    const owner = element.closest(USER_CONTENT);
    if (owner && root.contains(owner)) {
      // 取最外层持有者，使一个条目里的多个控件只算一个用户条目
      let outer = owner;
      for (let next = outer.parentElement?.closest(USER_CONTENT); next && root.contains(next); next = outer.parentElement?.closest(USER_CONTENT)) outer = next;
      owners.add(outer);
    } else actionable += 1;
  }
  const userItems = owners.size;

  let chars = 0;
  const walker = root.ownerDocument.createTreeWalker(root, window.NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const parent = walker.currentNode.parentElement;
    if (!parent || SKIPPED_TEXT_PARENTS.has(parent.tagName)) continue;
    if (parent.closest(USER_CONTENT) || !check(parent)) continue;
    if (parent.localName === 'details' && !parent.open) continue;
    chars += countCharacters(walker.currentNode.textContent);
  }
  for (const field of root.querySelectorAll('[placeholder]')) {
    if (field.closest(USER_CONTENT) || !check(field)) continue;
    chars += countCharacters(field.getAttribute('placeholder'));
  }
  return { actionable, userItems, total: actionable + userItems, chars };
}
