import { describe, expect, it } from 'vitest';
import { selectedSkillPaths } from '../../src/frontend/src/features/library/skillImportSelection';

describe('技能目录的选择', () => {
  it('选择单个目录时保留实际目录名并排除其他文件', () => {
    expect(selectedSkillPaths(['original-folder/SKILL.md', 'original-folder/CLAUDE.md', 'original-folder/references/a.md']))
      .toEqual([{ index: 0, path: 'original-folder/SKILL.md' }]);
  });

  it('选择目录集合时保留嵌套路径和原始文件索引', () => {
    expect(selectedSkillPaths(['skills/AGENTS.md', 'skills/a/SKILL.md', 'skills/team/b/SKILL.md']))
      .toEqual([{ index: 1, path: 'a/SKILL.md' }, { index: 2, path: 'team/b/SKILL.md' }]);
  });

  it('空选择可取消，未选择技能时保留原有导入列表', () => {
    expect(selectedSkillPaths([])).toEqual([]);
    expect(selectedSkillPaths(['skills/a/README.md'])).toEqual([]);
  });

  it.each([['/skills/a/SKILL.md'], ['skills/../a/SKILL.md'], ['C:/skills/a/SKILL.md'],
    ['skills/a/SKILL.md', 'skills/a/SKILL.md'], ['A/p/SKILL.md', 'B/q/SKILL.md']])('拒绝歧义或越界路径', (...paths) => {
    expect(() => selectedSkillPaths(paths)).toThrow();
  });
});
