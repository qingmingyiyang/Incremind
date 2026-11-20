export function selectedSkillPaths(paths) {
  const selected = [];
  const seen = new Set();
  let root;
  for (const [index, path] of paths.entries()) {
    const parts = path.split('/');
    if (parts.at(-1) !== 'SKILL.md') continue;
    if (parts.length < 2 || parts.some(part => !part || part === '.' || part === '..' || /[:\\\\]/.test(part))
        || (root !== undefined && parts[0] !== root) || seen.has(path)) {
      throw new Error('目录路径无效 · 重新选择');
    }
    root = parts[0];
    seen.add(path);
    selected.push({ index, parts });
  }
  const singleDirectory = selected.some(({ parts }) => parts.length === 2);
  return selected.map(({ index, parts }) => ({ index, path: parts.slice(singleDirectory ? 0 : 1).join('/') }));
}
